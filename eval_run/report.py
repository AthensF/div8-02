"""Render the human-readable evaluation report from audit rows."""

from collections import Counter

from .normalization import stable_json
from .source_links import SourceLinks


def _percent(value):
    return f"{value:.2%}" if value is not None else "—"


def _cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ") if value is not None else "—"


def _table(lines, names, rows):
    lines.append("| " + " | ".join(names) + " |")
    lines.append("| " + " | ".join("---" for _ in names) + " |")
    for row in rows:
        lines.append("| " + " | ".join(_cell(value) for value in row) + " |")
    lines.append("")


def _excerpt(value, state):
    if state == "missing":
        return "missing key"
    if state == "entity_absent":
        return "missing entity"
    text = stable_json(value)
    return text if len(text) <= 110 else text[:109] + "…"


def _aggregate_rows(metrics):
    for row in metrics:
        if row.get("entity_type") is not None or row.get("field") is not None:
            continue
        if row["aggregation"] not in {"overall_micro", "project_macro", "entity_macro"}:
            continue
        if row["metric"] == "entities":
            yield (
                row["mode"], row["aggregation"], _percent(row.get("precision")),
                _percent(row.get("recall")), _percent(row.get("f1")),
            )


def _discrepancy_rows(rows, index, gold_links, predicted_links):
    for row in rows:
        pair = index[row["entity_result_id"]]
        yield (
            row["entity_type"],
            pair["gold_label"] or pair["predicted_label"],
            pair["gold_path"] or pair["predicted_path"],
            row["field"],
            _excerpt(row["gold_value"], row["gold_state"]),
            _excerpt(row["predicted_value"], row["predicted_state"]),
            gold_links.field_link(pair["gold_path"], row["field"]),
            predicted_links.field_link(pair["predicted_path"], row["field"]),
            row["outcome"],
        )


def generate_report(run, metrics, entities, fields, report_directory):
    lines = [
        "# Division 08 evaluation report", "",
        f"Run `{run['eval_run_id']}` · evaluator {run['evaluator_version']} · "
        f"contract {run['contract_schema_version']} · {run['timestamp_utc']}", "",
        "## Overall entity scores", "",
    ]
    if run.get("matching_mode"):
        lines[4:4] = [f"Entity matching view: **{run['matching_mode']}**. "
                       "Field values remain literal; strict and normalized field profiles are shown separately.", ""]
    _table(lines, ("Mode", "Aggregation", "Precision", "Recall", "F1"), _aggregate_rows(metrics))
    lines.extend([
        "Micro scores pool counts before scoring. Project macro scores give each eligible project equal weight. "
        "Entity macro scores give each eligible entity type equal weight after pooling across projects. "
        "A dash indicates an undefined score. Partial or unavailable inputs are identified below.", "",
        "## Overall field scores", "",
    ])
    _table(
        lines, ("Mode", "Aggregation", "Matched accuracy", "Matched coverage", "End-to-end recall"),
        (
            (row["mode"], row["aggregation"], _percent(row["field_accuracy"]),
             _percent(row["field_coverage"]), _percent(row["end_to_end_field_recall"]))
            for row in metrics
            if row["metric"] == "fields" and row["aggregation"] in {"overall_micro", "project_macro", "entity_macro"}
            and row["entity_type"] is None and row["field"] is None
        ),
    )
    lines.extend([
        "Matched accuracy divides correct field values by comparable matched outcomes, including populated values "
        "the gold leaves null. Matched coverage measures populated predictions over populated gold fields on matched "
        "entities. End-to-end recall divides correct values by all populated gold fields, including fields on missing "
        "and ambiguous entities.", "",
    ])
    entity_index = {row["entity_result_id"]: row for row in entities}

    for project in run["projects"]:
        project_id = project["project_id"]
        lines.extend([f"## {project_id}", "", f"Semantic comparison status **{project['semantic_status']}**", ""])
        if notes := project["metadata"].get("notes"):
            lines.extend([notes, ""])
        _table(
            lines, ("Input", "JSON valid", "Pydantic valid", "Contract valid", "Errors", "Warnings"),
            (
                (side, item["json_valid"], item["pydantic_valid"], item["contract_valid"],
                 item["error_count"], item["warning_count"])
                for side in ("gold", "predicted")
                for item in [project[side]]
            ),
        )
        for side in ("gold", "predicted"):
            issues = project[side]["issues"]
            if issues:
                lines.extend([f"### {side.capitalize()} validation findings", ""])
                _table(
                    lines, ("Severity", "Code", "JSON path", "Message"),
                    ((i["severity"], i["code"], i["json_path"], i["message"]) for i in issues[:15]),
                )
                lines.extend([f"The run dataset includes all {len(issues)} findings.", ""])

        project_metrics = [row for row in metrics if row.get("project_id") == project_id]
        lines.extend(["### Entity reconciliation and matching", ""])
        _table(
            lines,
            ("Mode", "Entity", "Gold", "Predicted", "Absolute difference", "% difference", "TP", "FP", "FN",
             "Ambiguous", "Precision", "Recall", "F1"),
            (
                (row["mode"], row["entity_type"] or "All", row["gold_count"], row["predicted_count"],
                 row["absolute_difference"], _percent(row["percentage_difference"] / 100)
                 if row["percentage_difference"] is not None else None,
                 row["true_positives"], row["false_positives"], row["false_negatives"], row["ambiguous_entities"],
                 _percent(row["precision"]), _percent(row["recall"]), _percent(row["f1"]))
                for row in project_metrics if row["metric"] == "entities"
            ),
        )
        lines.extend(["### Component quantities", ""])
        _table(
            lines, ("Basis", "Unit", "Gold total", "Predicted total", "Absolute difference", "% difference",
                    "Gold lines", "Predicted lines", "Comparable", "Reason"),
            (
                (row.get("quantity_basis"), row.get("quantity_unit"), row["gold_quantity"], row["predicted_quantity"],
                 row["absolute_difference"], _percent(row["percentage_difference"] / 100)
                 if row["percentage_difference"] is not None else None, row["gold_lines"], row["predicted_lines"],
                 row["comparable"], row["reason"])
                for row in project_metrics if row["metric"] == "component_quantity"
            ),
        )
        lines.extend(["### Field scores", ""])
        _table(
            lines, ("Mode", "Entity", "Field", "Gold populated", "Predicted populated", "Matched accuracy",
                    "Matched coverage", "End-to-end recall", "Ambiguous"),
            (
                (row["mode"], row["entity_type"] or "All", row["field"] or "All", row["gold_count"],
                 row["predicted_count"], _percent(row["field_accuracy"]), _percent(row["field_coverage"]),
                 _percent(row["end_to_end_field_recall"]), row["outcomes"]["ambiguous"])
                for row in project_metrics if row["metric"] == "fields"
            ),
        )
        discrepancies = [
            row for row in fields
            if row["project_id"] == project_id and row["mode"] == "normalized" and row["match_status"] == "matched"
            and row["outcome"] not in {"correct", "not_applicable"}
        ]
        relationship_fields = {"parent_hardware_set_ref", "hardware_set_refs", "hardware_set_ref"}
        relationship_rows = [row for row in discrepancies if row["field"] in relationship_fields]
        value_rows = [row for row in discrepancies if row["field"] not in relationship_fields]
        columns = ("Entity", "Record", "JSON path", "Field", "Gold", "Predicted", "Gold JSON", "Predicted JSON", "Outcome")
        gold_links = SourceLinks.from_summary(project["gold"], report_directory)
        predicted_links = SourceLinks.from_summary(project["predicted"], report_directory)
        audit_sources = (entity_index, gold_links, predicted_links)
        lines.extend(["### Field discrepancies", ""])
        if value_rows:
            lines.extend([
                f"Open the {gold_links.file_link('gold JSON')} or {predicted_links.file_link('predicted JSON')}. "
                "Each row shows the source line number for both files.", "",
            ])
            _table(lines, columns, _discrepancy_rows(value_rows, *audit_sources))
        else:
            lines.extend(["No comparable matched field discrepancies were recorded.", ""])

        lines.extend(["### Relationship discrepancies", ""])
        if relationship_rows:
            _table(lines, columns, _discrepancy_rows(relationship_rows, *audit_sources))
        else:
            lines.extend(["No relationship field discrepancies were recorded on matched entities.", ""])
        possible_moves = [
            row for row in entities
            if row["project_id"] == project_id and row["mode"] == "normalized"
            and row["gold_path"] is not None and row.get("possible_parent_mismatch")
        ]
        if possible_moves:
            lines.extend(["Unmatched components with unique matching source evidence under a different set", ""])
            _table(
                lines, ("Gold path", "Gold set", "Predicted path", "Predicted set"),
                ((row["gold_path"], row["gold_parent_id"], row["possible_parent_mismatch"]["other_path"],
                  row["possible_parent_mismatch"]["other_parent_id"]) for row in possible_moves[:15]),
            )

        lines.extend(["### Missing, unexpected, and ambiguous entities", ""])
        unpaired = [
            row for row in entities
            if row["project_id"] == project_id and row["mode"] == "normalized" and row["match_status"] != "matched"
        ]
        if unpaired:
            counts = Counter(row["match_status"] for row in unpaired)
            lines.extend([", ".join(f"{count} {name}" for name, count in sorted(counts.items())) + ".", ""])
            _table(
                lines, ("Entity", "Status", "Gold path", "Predicted path", "Method", "Candidate paths"),
                ((row["entity_type"], row["match_status"], row["gold_path"], row["predicted_path"],
                  row["matching_method"], ", ".join(row["candidate_paths"])) for row in unpaired[:15]),
            )
        else:
            lines.extend(["Every inventoried entity matched.", ""])

        lines.extend(["### Gold review candidates", ""])
        review = [row for row in value_rows if row["reason"] in {"gold_value_null", "gold_key_missing"}]
        if review:
            lines.extend([
                f"The audit found {len(review)} matched field comparisons with a gold key absent or a predicted "
                "value where gold has null. Check the original schedule before interpreting these as extraction errors.", "",
            ])
            _table(lines, columns, _discrepancy_rows(review[:8], *audit_sources))
        elif project["gold"]["issues"]:
            lines.extend(["See the gold validation findings above.", ""])
        else:
            lines.extend(["No gold review candidates were identified by these checks.", ""])
    return "\n".join(lines).rstrip() + "\n"
