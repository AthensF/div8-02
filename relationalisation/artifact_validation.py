"""Strict V1 artifact validation: bytes in, verified document and counts out.

Reuses the evaluator's duplicate-key/non-finite rejection and the authoritative
Pydantic contract, and adds the physical numeric representability checks the
relational projection relies on. No normalization, no semantic interpretation.
"""

import json
import math
from dataclasses import dataclass
from decimal import Decimal

from pydantic import ValidationError

from eval_run.inputs import _object_without_duplicates, _reject_nonfinite
from semantic_extraction.context import digest
from semantic_extraction.schemas.v1 import HardwareSchedule

from .settings import RelationalisationError

NUMBER_PRECISION = 38
NUMBER_SCALE = 10


def load_strict_json(data):
    """Parse artifact bytes rejecting duplicate keys, non-finite numbers and bad UTF-8.

    Floats parse as Decimal so numeric fidelity checks see the exact JSON text.
    """
    try:
        return json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_object_without_duplicates,
            parse_constant=_reject_nonfinite,
            parse_float=Decimal,
        )
    except (UnicodeDecodeError, ValueError, ArithmeticError):
        raise RelationalisationError("invalid_or_incomplete_json") from None


def _float_view(value):
    """Parallel structure with Decimal replaced by float, for the Pydantic pass."""
    if isinstance(value, Decimal):
        number = float(value)
        if not math.isfinite(number):
            raise RelationalisationError("numeric_value_not_finite")
        return number
    if isinstance(value, list):
        return [_float_view(item) for item in value]
    if isinstance(value, dict):
        return {key: _float_view(item) for key, item in value.items()}
    return value


def _check_numeric(value, path):
    if type(value) in (int, Decimal):
        # Exact NUMBER(38,10) representability: at most 10 fractional digits
        # and an integral part strictly below 10^28. No silent rounding.
        value = Decimal(value)
        _, digits, exponent = value.as_tuple()
        excess = max(-exponent - NUMBER_SCALE, 0)
        if (excess and any(digits[-excess:])) or value.copy_abs() >= Decimal(10) ** (
            NUMBER_PRECISION - NUMBER_SCALE
        ):
            raise RelationalisationError(f"numeric_precision_overflow:{path}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _check_numeric(item, f"{path}/{index}")
    elif isinstance(value, dict):
        for key, item in value.items():
            _check_numeric(item, f"{path}/{key}")


@dataclass
class ValidatedArtifact:
    document: dict  # strict parse, floats as Decimal
    schedule: HardwareSchedule
    artifact_sha256: str
    counts: dict  # input cardinalities per entity kind
    set_child_counts: dict  # source_json_path -> per-kind child array lengths


def validate_artifact_bytes(data, expected_sha256=None):
    """Validate raw artifact bytes end to end; raise a sanitized code on any failure."""
    artifact_sha256 = digest(data)
    if expected_sha256 is not None and artifact_sha256 != expected_sha256:
        raise RelationalisationError("artifact_hash_mismatch")
    document = load_strict_json(data)
    try:
        schedule = HardwareSchedule.model_validate(_float_view(document))
    except ValidationError:
        raise RelationalisationError("pydantic_validation_failed") from None
    if not isinstance(document, dict) or not isinstance(document.get("hardware_sets"), list):
        raise RelationalisationError("pydantic_validation_failed")
    _check_numeric(document, "")

    counts = {
        "input_hw_set_count": 0,
        "input_opening_count": 0,
        "input_opening_group_count": 0,
        "input_component_line_count": 0,
    }
    child_counts = {}
    for set_index, hardware_set in enumerate(document["hardware_sets"]):
        path = f"/hardware_sets/{set_index}"
        per = {
            kind: len(hardware_set.get(kind) or [])
            for kind in ("openings", "opening_groups", "component_lines")
        }
        child_counts[path] = per
        counts["input_hw_set_count"] += 1
        counts["input_opening_count"] += per["openings"]
        counts["input_opening_group_count"] += per["opening_groups"]
        counts["input_component_line_count"] += per["component_lines"]
    return ValidatedArtifact(document, schedule, artifact_sha256, counts, child_counts)
