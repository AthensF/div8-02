"""Numerators and denominators for reconciliation and semantic evaluation."""

from collections import Counter, defaultdict
from decimal import Decimal

from .comparison import OUTCOMES
from .normalization import is_number, json_number
from .schemas import ENTITY_MODELS


def divide(numerator, denominator):
    return numerator / denominator if denominator else None


def _difference(gold, predicted):
    if gold is None or predicted is None:
        return {"signed_difference": None, "absolute_difference": None, "percentage_difference": None}
    signed = predicted - gold
    return {
        "signed_difference": signed,
        "absolute_difference": abs(signed),
        "percentage_difference": divide(abs(signed) * 100, abs(gold)),
    }


def _entity_counts(rows):
    return Counter({
        "tp": sum(row["match_status"] == "matched" for row in rows),
        "fp": sum(row["predicted_path"] is not None and row["match_status"] != "matched" for row in rows),
        "fn": sum(row["gold_path"] is not None and row["match_status"] != "matched" for row in rows),
        "ambiguous": sum(row["match_status"] == "ambiguous" for row in rows),
        "gold": sum(row["gold_path"] is not None for row in rows),
        "predicted": sum(row["predicted_path"] is not None for row in rows),
    })


def _field_counts(rows):
    counts = Counter()
    for row in rows:
        gold = row["gold_state"] == "value"
        pred = row["predicted_state"] == "value"
        matched = row["match_status"] == "matched"
        outcome = row["outcome"]
        counts["all_" + outcome] += 1
        counts["gold"] += gold
        counts["predicted"] += pred
        if matched:
            counts["matched_" + outcome] += 1
            counts["coverage_eligible"] += gold
            counts["covered"] += gold and pred
    return counts


def _entity_score(counts, available):
    n = counts
    tp, fp, fn = (n[key] if available else None for key in ("tp", "fp", "fn"))
    return {
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "ambiguous_entities": n["ambiguous"] if available else None,
        "precision": divide(tp, tp + fp) if available else None,
        "recall": divide(tp, tp + fn) if available else None,
        "f1": divide(2 * tp, 2 * tp + fp + fn) if available else None,
    }


def _field_score(counts, available):
    correct = counts["matched_correct"]
    denominator = sum(counts["matched_" + outcome] for outcome in OUTCOMES[:4])
    return {
        "field_accuracy": divide(correct, denominator) if available else None,
        "field_accuracy_numerator": correct if available else None,
        "field_accuracy_denominator": denominator if available else None,
        "field_coverage": divide(counts["covered"], counts["coverage_eligible"]) if available else None,
        "field_coverage_numerator": counts["covered"] if available else None,
        "field_coverage_denominator": counts["coverage_eligible"] if available else None,
        "end_to_end_field_recall": divide(correct, counts["gold"]) if available else None,
        "end_to_end_field_recall_numerator": correct if available else None,
        "end_to_end_field_recall_denominator": counts["gold"] if available else None,
        "outcomes": {outcome: counts["all_" + outcome] for outcome in OUTCOMES},
        "matched_outcomes": {outcome: counts["matched_" + outcome] for outcome in OUTCOMES},
    }


def _metric(rows, modes, context, entity_metric):
    gold_available, pred_available, status = modes
    available = gold_available and pred_available
    counts = _entity_counts(rows) if entity_metric else _field_counts(rows)
    gold = counts["gold"] if gold_available else None
    predicted = counts["predicted"] if pred_available else None
    scores = _entity_score(counts, available) if entity_metric else _field_score(counts, available)
    return {
        **context,
        "metric": "entities" if entity_metric else "fields",
        "status": status,
        "gold_count": gold,
        "predicted_count": predicted,
        **_difference(gold, predicted),
        **scores,
    }


def _scoped_metrics(entities, fields, availability, context):
    yield _metric(entities, availability, {**context, "entity_type": None}, True)
    yield _metric(fields, availability, {**context, "entity_type": None, "field": None}, False)
    by_entity = defaultdict(list)
    by_field = defaultdict(list)
    for row in entities:
        by_entity[row["entity_type"]].append(row)
    for row in fields:
        by_field[row["entity_type"]].append(row)
    for kind in ENTITY_MODELS:
        yield _metric(by_entity[kind], availability, {**context, "entity_type": kind}, True)
        context_for_kind = {**context, "entity_type": kind}
        yield _metric(by_field[kind], availability, {**context_for_kind, "field": None}, False)
        fields_by_name = defaultdict(list)
        for row in by_field[kind]:
            fields_by_name[row["field"]].append(row)
        for field, rows in sorted(fields_by_name.items()):
            yield _metric(rows, availability, {**context_for_kind, "field": field}, False)


def _macro(rows, context):
    scores = {}
    for name in ("precision", "recall", "f1", "field_accuracy", "field_coverage", "end_to_end_field_recall"):
        if not any(name in row for row in rows):
            continue
        values = [row[name] for row in rows if row.get(name) is not None]
        scores[name] = divide(sum(values), len(values))
        scores[name + "_eligible_members"] = len(values)
    return {**context, "members": len(rows), **scores}


def calculate_metrics(entity_rows, field_rows, project_states, run_id):
    for mode in ("strict", "normalized"):
        project_metrics = []
        for project, state in sorted(project_states.items()):
            entities = [row for row in entity_rows if row["project_id"] == project and row["mode"] == mode]
            fields = [row for row in field_rows if row["project_id"] == project and row["mode"] == mode]
            context = {"eval_run_id": run_id, "project_id": project, "mode": mode, "aggregation": "project_micro"}
            rows = list(_scoped_metrics(entities, fields, state, context))
            project_metrics.extend(rows)
            yield from rows

        eligible = {project for project, state in project_states.items() if state[0] and state[1]}
        entities = [row for row in entity_rows if row["project_id"] in eligible and row["mode"] == mode]
        fields = [row for row in field_rows if row["project_id"] in eligible and row["mode"] == mode]
        status = "unavailable"
        if eligible:
            status = "complete" if all(state[2] == "complete" for state in project_states.values()) else "partial"
        availability = (bool(eligible), bool(eligible), status)
        context = {"eval_run_id": run_id, "project_id": None, "mode": mode, "status": status}
        pooled = list(_scoped_metrics(entities, fields, availability, {**context, "aggregation": "overall_micro"}))
        yield from pooled

        groups = defaultdict(list)
        for row in project_metrics:
            groups[(row["metric"], row.get("entity_type"), row.get("field"))].append(row)
        for (metric, entity, field), rows in groups.items():
            yield _macro(rows, {
                **context, "aggregation": "project_macro", "metric": metric, "entity_type": entity, "field": field,
            })

        for metric in ("entities", "fields"):
            per_type = [
                row for row in pooled
                if row["metric"] == metric and row["entity_type"] is not None and row.get("field") is None
            ]
            yield _macro(per_type, {
                **context, "aggregation": "entity_macro", "metric": metric, "entity_type": None, "field": None,
            })


def quantity_metrics(gold, pred, context, status):
    buckets = [defaultdict(list), defaultdict(list)]
    unknown = [Counter(), Counter()]
    for position, catalog in enumerate((gold, pred)):
        for component in catalog.entities["component_line"]:
            parent = component.parent.fields if component.parent is not None else {}
            basis = parent.get("quantity_basis")
            unit = component.fields.get("quantity_unit")
            quantity = component.fields.get("quantity")
            if basis not in ("PER_OPENING", "PER_SET") or not isinstance(unit, str) or not unit.strip():
                unknown[position]["quantity_basis_or_unit_missing"] += 1
                continue
            buckets[position][(basis, unit)].append(quantity)

    for (basis, unit) in sorted(buckets[0].keys() | buckets[1].keys()):
        values = [groups.get((basis, unit), []) for groups in buckets]
        counts = [sum(is_number(value) for value in series) for series in values]
        totals = [
            json_number(sum((Decimal(str(value)) for value in series), Decimal(0)))
            if series and len(series) == count else None
            for series, count in zip(values, counts)
        ]
        comparable = status == "complete" and all(total is not None for total in totals)
        yield {
            **context,
            "metric": "component_quantity",
            "quantity_basis": basis,
            "quantity_unit": unit,
            "gold_quantity": totals[0],
            "predicted_quantity": totals[1],
            "gold_lines": len(values[0]),
            "predicted_lines": len(values[1]),
            "comparable": comparable,
            "reason": "shared_explicit_basis_and_unit" if comparable else "incomplete_or_unshared_quantity_bucket",
            **_difference(*(totals if comparable else (None, None))),
        }
    if any(unknown) or not any(buckets) or status != "complete":
        yield {
            **context,
            "metric": "component_quantity",
            "comparable": False,
            "reason": "quantity_basis_or_unit_missing" if any(unknown) else "no_comparable_quantity_total",
            "gold_lines": sum(unknown[0].values()),
            "predicted_lines": sum(unknown[1].values()),
            "gold_quantity": None,
            "predicted_quantity": None,
            **_difference(None, None),
        }
