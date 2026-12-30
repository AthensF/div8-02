"""Compare entity attributes without replacing the original JSON values."""

from dataclasses import dataclass

from .inputs import identifier
from .normalization import DIMENSION_FIELDS, stable_json
from .schemas import FIELD_PATHS

OUTCOMES = (
    "correct", "incorrect", "missing_from_prediction", "unexpectedly_populated",
    "not_applicable", "ambiguous",
)


@dataclass(frozen=True)
class Value:
    state: str
    value: object = None

    @property
    def populated(self):
        return self.state == "value"

    @property
    def present(self):
        return self.state in {"value", "null"}


def read_field(entity, field):
    if entity is None:
        return Value("entity_absent")
    if field == "parent_hardware_set_ref":
        if entity.parent is None:
            return Value("parent_absent")
        return read_field(entity.parent, "hardware_set_ref")
    current = entity.raw
    for part in field.split("."):
        if current is None:
            return Value("parent_null")
        if not isinstance(current, dict):
            return Value("invalid_container")
        if part not in current:
            return Value("missing")
        current = current[part]
    return Value("null") if current is None else Value("value", current)


def _dimension_units(field, match):
    if field.startswith("dimensions."):
        return tuple(read_field(entity, "dimensions.unit").value for entity in (match.gold, match.predicted))
    return None, None


def _classify(gold, predicted, gold_norm, pred_norm, match, applicable_units, valid):
    if match.status == "unavailable":
        return "ambiguous", "input_unavailable"
    if match.status == "ambiguous" and (gold.populated or predicted.populated):
        return "ambiguous", "entity_match_unresolved"
    if match.status != "matched":
        if gold.populated:
            return "missing_from_prediction", "gold_entity_unmatched"
        if predicted.populated:
            return "unexpectedly_populated", "predicted_entity_unmatched"
        return "not_applicable", "unmatched_entity_field_unpopulated"
    if not valid or gold.state == "invalid_container" or predicted.state == "invalid_container":
        return "ambiguous", "schema_invalid_value"
    if gold.state == "missing":
        return "ambiguous", "gold_key_missing"
    if predicted.state == "missing":
        return "missing_from_prediction", "prediction_key_missing"
    if not gold.populated and not predicted.populated:
        return "not_applicable", "both_values_null"
    if not gold.populated:
        return "unexpectedly_populated", "gold_value_null"
    if not predicted.populated:
        return "missing_from_prediction", "predicted_value_null"
    if not applicable_units:
        return "ambiguous", "dimension_units_incompatible"
    if stable_json(gold_norm) == stable_json(pred_norm):
        return "correct", "equal_under_profile"
    return "incorrect", "different_values"


def _is_valid(catalog, entity, field):
    if entity is None:
        return True
    if field == "parent_hardware_set_ref" and entity.parent is not None:
        return not catalog.field_invalid(entity.parent, "hardware_set_ref")
    return not catalog.field_invalid(entity, field)


def entity_result(match, context, result_id):
    def label(entity):
        if entity is None:
            return None
        for field in ("component_description", "product_specification", "opening_tag", "item_ref", "hardware_set_label"):
            if value := identifier(entity.fields.get(field)):
                return value
        return entity.entity_id

    row = {
        **context,
        "entity_result_id": result_id,
        "entity_type": match.kind,
        "match_status": match.status,
        "matching_method": "ambiguous_candidates" if match.candidates else match.method,
        "candidate_paths": list(match.candidates),
    }
    for side, entity in (("gold", match.gold), ("predicted", match.predicted)):
        row.update({
            f"{side}_id": entity.entity_id if entity else None,
            f"{side}_path": entity.path if entity else None,
            f"{side}_parent_id": entity.parent_ref if entity else None,
            f"{side}_label": label(entity),
        })
        if match.status != "matched" and entity is not None:
            row[f"{side}_record"] = entity.raw
    return row


def compare_attributes(match, gold_catalog, pred_catalog, profile, context, result_id):
    for field in FIELD_PATHS[match.kind]:
        gold = read_field(match.gold, field)
        predicted = read_field(match.predicted, field)
        gold_unit, pred_unit = _dimension_units(field, match)
        gold_norm = profile.normalize(field, gold.value, gold_unit)
        pred_norm = profile.normalize(field, predicted.value, pred_unit)
        applicable_units = (
            field.removeprefix("dimensions.") not in DIMENSION_FIELDS
            or profile.unit(gold_unit) == profile.unit(pred_unit)
        )
        valid = _is_valid(gold_catalog, match.gold, field) and _is_valid(pred_catalog, match.predicted, field)
        outcome, reason = _classify(gold, predicted, gold_norm, pred_norm, match, applicable_units, valid)
        yield {
            **context,
            "entity_result_id": result_id,
            "entity_type": match.kind,
            "entity_id": (match.gold or match.predicted).entity_id,
            "match_status": match.status,
            "field": field,
            "gold_present": gold.present,
            "predicted_present": predicted.present,
            "gold_state": gold.state,
            "predicted_state": predicted.state,
            "gold_value": gold.value,
            "predicted_value": predicted.value,
            "gold_normalized": gold_norm,
            "predicted_normalized": pred_norm,
            "outcome": outcome,
            "reason": reason,
        }
