"""Versioned, lossless-audited normalization of printed V1 group references."""

import hashlib
import json
import re
from dataclasses import dataclass

from pydantic import ValidationError

from semantic_extraction.schemas.v1 import HardwareSchedule

RULES_VERSION = "1.0.0"
LATEST_RULES_VERSION = "1.1.0"
SCHEMA_VERSION = "1.0.0"
RULE_ID = "opening_group.item_ref.printed_item"
# The first rule mirrors the existing evaluator's documented alias syntax.
GROUP_ALIAS = re.compile(r"(?:Item\s*#\s*)?([0-9]+)", re.IGNORECASE)
GROUP_ALIAS_WITH_BARE_HASH = re.compile(r"(?:(?:Item\s*)?#\s*)?([0-9]+)", re.IGNORECASE)
RULE_PATTERNS = {RULES_VERSION: GROUP_ALIAS, LATEST_RULES_VERSION: GROUP_ALIAS_WITH_BARE_HASH}


class NormalizationError(ValueError):
    """Invalid or unsupported V1 input, without embedding input content."""


class NormalizationCollision(NormalizationError):
    def __init__(self, collisions, candidates):
        self.collisions = collisions
        self.candidates = candidates
        super().__init__("group_identifier_collision")


@dataclass(frozen=True)
class NormalizedArtifact:
    canonical_bytes: bytes
    audit: dict


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode()


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise NormalizationError("duplicate_json_key")
        result[key] = value
    return result


def _validated(raw):
    if not isinstance(raw, bytes):
        raise NormalizationError("expected_utf8_json_bytes")
    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_keys)
        return HardwareSchedule.model_validate(document)
    except NormalizationError:
        raise
    except ValidationError as error:
        first = error.errors(include_input=False, include_context=False, include_url=False)[0]
        raise NormalizationError(f"invalid_v1_schema:{first['type']}") from None
    except (UnicodeDecodeError, ValueError):
        raise NormalizationError("invalid_json") from None


def canonical_group_ref(value, *, rules_version=RULES_VERSION):
    """Return the existing evaluator-compatible match key, preserving digit spelling."""
    if value is None:
        return None
    match = _pattern(rules_version).fullmatch(value.strip())
    return match[1] if match else value


def _pattern(rules_version):
    if rules_version not in RULE_PATTERNS:
        raise NormalizationError("unsupported_normalization_rules_version")
    return RULE_PATTERNS[rules_version]


def _classify(value, pattern):
    match = pattern.fullmatch(value.strip())
    if match and "#" in value:
        return match[1], "transformed"
    if match and value == match[1]:
        return value, "already_canonical"
    return value, "unrecognized"


def normalize_v1(raw, *, rules_version=RULES_VERSION):
    pattern = _pattern(rules_version)
    source = _validated(raw)
    document = source.model_dump(mode="json")
    candidates, changes, collisions = [], [], []
    for set_ordinal, hardware_set in enumerate(document["hardware_sets"]):
        seen = {}
        set_ref = hardware_set["hardware_set_ref"]
        for group_ordinal, group in enumerate(hardware_set["opening_groups"]):
            path = f"/hardware_sets/{set_ordinal}/opening_groups/{group_ordinal}/item_ref"
            original = group["item_ref"]
            canonical, status = _classify(original, pattern)
            candidate = {
                "json_path": path, "hardware_set_ref": set_ref, "status": status,
                "original": original, "canonical": canonical, "rule_id": RULE_ID,
            }
            candidates.append(candidate)
            if canonical in seen:
                other = seen[canonical]
                collisions.append({
                    "hardware_set_ref": set_ref, "canonical": canonical,
                    "json_paths": [other["json_path"], path],
                    "original_values": [other["original"], original],
                })
            else:
                seen[canonical] = candidate
            if canonical != original:
                changes.append({
                    "json_path": path, "hardware_set_ref": set_ref,
                    "before": original, "after": canonical, "rule_id": RULE_ID,
                })
                group["item_ref"] = canonical
    if collisions:
        raise NormalizationCollision(collisions, candidates)
    canonical_bytes = _json_bytes(_validated(_json_bytes(document)).model_dump(mode="json"))
    input_hash = _sha256(raw)
    output_hash = _sha256(canonical_bytes)
    audit = {
        "rules_version": rules_version, "schema_version": SCHEMA_VERSION,
        "input_sha256": input_hash, "canonical_sha256": output_hash,
        "derivation_id": _sha256(_json_bytes([rules_version, SCHEMA_VERSION, input_hash, output_hash])),
        "candidates": candidates, "transformations": changes, "collisions": [],
    }
    return NormalizedArtifact(canonical_bytes, audit)
