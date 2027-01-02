"""Independent reference projection for mart audits and offline tests."""

import hashlib
import json
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation, localcontext

IDENTITY_VERSION = "1.0.0"
QUANTITY_VERSION = "1.0.0"
MAX_QUANTITY = Decimal("9999999999999999999999999999.9999999999")
FIELDS = (
    "component_description",
    "manufacturer",
    "product_code",
    "product_specification",
    "size",
    "finish",
)
SET_PATH = re.compile(r"/hardware_sets/(0|[1-9][0-9]*)\Z")
LINE_PATH = re.compile(r"(/hardware_sets/(?:0|[1-9][0-9]*))/component_lines/(?:0|[1-9][0-9]*)\Z")
OPENING_PATH = re.compile(r"(/hardware_sets/(?:0|[1-9][0-9]*))/openings/(?:0|[1-9][0-9]*)\Z")


class MartError(ValueError):
    """Reject an unsafe interpretation rather than silently coalescing data."""


def encoded(*values):
    return "|".join("-1:" if value is None else f"{len(value)}:{value}" for value in values)


def identity(artifact_id, line):
    if line["product_code"] is None:
        payload = encoded(IDENTITY_VERSION, artifact_id, line["source_json_path"])
        return "U:" + hashlib.sha256(payload.encode()).hexdigest(), "UNRESOLVED"
    payload = encoded(IDENTITY_VERSION, artifact_id, *(line[field] for field in FIELDS))
    return "P:" + hashlib.sha256(payload.encode()).hexdigest(), "PROVISIONAL"


def unit_bucket(unit):
    return "N:" if unit is None else f"V:{len(unit)}:{unit}"


def _decimal(value):
    if value is None:
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise MartError("invalid_quantity") from exc
    if not result.is_finite() or abs(result) > MAX_QUANTITY or result.as_tuple().exponent < -10:
        raise MartError("quantity_out_of_range")
    return result


def _conflict(extracted, artifact_override, set_override):
    selected = set_override if set_override is not None else artifact_override
    return int(
        extracted is not None and selected is not None and selected != extracted
    ) + int(
        artifact_override is not None and set_override is not None
        and artifact_override != set_override
    )


def project(artifact_id, run_id, artifact_sha256, sets, openings, lines, revision=None):
    """Project current published raw rows; never join via a duplicable business ref."""
    entries = revision["entries"] if revision is not None else {}
    config_id = revision["config_revision_id"] if revision else "NO_CONFIG"
    config_hash = revision["revision_sha256"] if revision else None
    artifact_config = entries.get("ARTIFACT", {})
    by_set = {}
    for row in sets:
        if row["artifact_id"] != artifact_id or row["run_id"] != run_id:
            raise MartError("set_lineage_mismatch")
        path = row["source_json_path"]
        if not SET_PATH.fullmatch(path) or path in by_set:
            raise MartError("duplicate_or_invalid_set_path")
        by_set[path] = row
    if revision and (
        "ARTIFACT" not in entries or
        any(key != "ARTIFACT" and key not in by_set for key in entries)
    ):
        raise MartError("config_scope_mismatch")
    opening_paths = defaultdict(set)
    for row in openings:
        match = OPENING_PATH.fullmatch(row["source_json_path"])
        if (not match or match[1] not in by_set or row["artifact_id"] != artifact_id
                or row["run_id"] != run_id or row["artifact_sha256"] != artifact_sha256):
            raise MartError("opening_parent_mismatch")
        if row["source_json_path"] in opening_paths[match[1]]:
            raise MartError("duplicate_opening_path")
        opening_paths[match[1]].add(row["source_json_path"])
    dimensions, buckets, seen = {}, defaultdict(list), set()
    for line in lines:
        path = line["source_json_path"]
        match = LINE_PATH.fullmatch(path)
        if not match or path in seen or match[1] not in by_set:
            raise MartError("component_parent_mismatch")
        seen.add(path)
        parent = by_set[match[1]]
        if (
            line["artifact_id"] != artifact_id or line["run_id"] != run_id
            or line["artifact_sha256"] != artifact_sha256
            or parent["artifact_sha256"] != artifact_sha256
            or line["parent_hardware_set_ref"] != parent["hardware_set_ref"]
        ):
            raise MartError("component_lineage_mismatch")
        set_config = entries.get(match[1], {})
        basis = next((x for x in (set_config.get("quantity_basis_override"),
                                 artifact_config.get("quantity_basis_override"),
                                 parent["quantity_basis"]) if x is not None), None)
        unit = next((x for x in (set_config.get("quantity_unit_override"),
                                artifact_config.get("quantity_unit_override"),
                                line["quantity_unit"]) if x is not None), None)
        conflict_count = _conflict(
            parent["quantity_basis"],
            artifact_config.get("quantity_basis_override"),
            set_config.get("quantity_basis_override"),
        ) + _conflict(
            line["quantity_unit"],
            artifact_config.get("quantity_unit_override"),
            set_config.get("quantity_unit_override"),
        )
        component_id, status = identity(artifact_id, line)
        dimension = {
            "component_id": component_id,
            **{field: line[field] for field in FIELDS},
            "identity_status": status,
            "identity_scope_artifact_id": artifact_id,
            "identity_rule_version": IDENTITY_VERSION,
        }
        if component_id in dimensions and dimensions[component_id] != dimension:
            raise MartError("component_hash_collision")
        dimensions[component_id] = dimension
        quantity = _decimal(line["quantity"])
        if unit is None:
            reason, contribution = "missing_unit", None
        elif basis not in ("PER_SET", "PER_OPENING"):
            reason, contribution = "unknown_basis", None
        elif quantity is None:
            reason, contribution = "missing_quantity", None
        elif basis == "PER_OPENING" and not opening_paths[match[1]]:
            reason, contribution = "openings_not_enumerated", None
        else:
            reason = None
            with localcontext() as context:
                context.prec = 80
                contribution = quantity * (len(opening_paths[match[1]]) if basis == "PER_OPENING" else 1)
                if abs(contribution) > MAX_QUANTITY:
                    raise MartError("quantity_out_of_range")
        buckets[(component_id, unit_bucket(unit))].append(
            (match[1], unit, contribution, reason, conflict_count)
        )
    summaries = []
    has_unknown_unit = {key[0] for key in buckets if key[1] == "N:"}
    for (component_id, bucket), occurrences in sorted(buckets.items()):
        valid = [r[2] for r in occurrences if r[2] is not None]
        with localcontext() as context:
            context.prec = 80
            total = sum(valid, Decimal(0)) if valid else None
        if total is not None and abs(total) > MAX_QUANTITY:
            raise MartError("quantity_out_of_range")
        status = ("UNKNOWN" if not valid else "COMPLETE" if
                  len(valid) == len(occurrences) and component_id not in has_unknown_unit
                  else "PARTIAL")
        reason = min((r[3] for r in occurrences if r[3]), default=None)
        if status == "PARTIAL" and reason is None:
            reason = "unknown_unit_elsewhere"
        summaries.append({
            "artifact_id": artifact_id,
            "component_id": component_id,
            "unit_bucket": bucket,
            "quantity_unit": occurrences[0][1],
            "takeoff_quantity": total,
            "quantity_status": status,
            "hardware_set_count": len({r[0] for r in occurrences}),
            "component_line_count": len(occurrences),
            "valid_contribution_count": len(valid),
            "override_conflict_count": sum(r[4] for r in occurrences),
            "quantity_reason": reason,
            "source_relational_run_id": run_id,
            "artifact_sha256": artifact_sha256,
            "identity_rule_version": IDENTITY_VERSION,
            "quantity_rule_version": QUANTITY_VERSION,
            "config_revision_id": config_id,
            "config_revision_sha256": config_hash,
        })
    return sorted(dimensions.values(), key=lambda row: row["component_id"]), summaries


def digest(rows):
    def numeric(value):
        if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
            return format(Decimal(str(value)).normalize(), "f")
        if isinstance(value, dict):
            return {key: numeric(item) for key, item in value.items()}
        if isinstance(value, list):
            return [numeric(item) for item in value]
        return value

    return hashlib.sha256(json.dumps(
        numeric(rows), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()).hexdigest()
