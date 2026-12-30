"""Evaluate hash-verified Bridgeport experiments without invoking a provider."""

import gzip
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from semantic_extraction.batch_attempt import ARTIFACT, BatchRun, checked
from semantic_extraction.schemas.v1 import HardwareSchedule

from .inputs import load_json
from .matching import IdentifierCollision, canonical_group_ref
from .runner import Metadata, ProjectSpec, evaluate, write_results

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "eval_set/bridgeport/v1.0_eval_bridgeport.json"
OUTPUT = ROOT / "eval_run/bridgeport_batch_41_60"
GOLD_SHA256 = "40ddb40038f84422399938540229124406a8b43133a33d17e5a45b5bc30f6d71"
CONVERSION_ID = "4e544be1d0b52b63cd710162b6f3566b0d18b8fd56545cf4c990b9e674de4092"
REFS = [str(number) for number in range(41, 61)]
RUNS = {
    2: ("bridgeport_batch_2_20261229", "bridgeport_batch_2_revalidate_20261229"),
    5: ("bridgeport_batch_5_20261229", "bridgeport_batch_5_resume_20261229"),
    10: ("bridgeport_batch_10_20261229",),
    20: ("bridgeport_batch_20_20261229",),
}
USAGE = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")
ARCHIVED_MATCHING_MODES = ("baseline", "alias", "relationship")
CRITICAL_FIELDS = (
    ("opening", "opening_tag"), ("opening", "parent_hardware_set_ref"),
    ("opening", "hardware_set_refs"), ("opening", "handing"),
    ("opening", "dimensions.width"), ("opening", "dimensions.height"),
    ("opening", "door_material"), ("opening", "frame_material"),
    ("opening_group", "item_ref"), ("opening_group", "quantity"),
    ("component_line", "quantity"), ("component_line", "product_code"),
    ("component_line", "product_specification"), ("component_line", "finish"),
    ("component_line", "source.page_numbers"),
)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def format_json(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def gold_subset(path=GOLD):
    data = path.read_bytes()
    if sha256(data) != GOLD_SHA256:
        raise ValueError("gold_source_hash_changed")
    schedule = HardwareSchedule.model_validate(load_json(data))
    if [item.hardware_set_ref for item in schedule.hardware_sets] != [str(n) for n in range(1, 91)]:
        raise ValueError("gold_full_set_inventory_changed")
    selected = [item for item in load_json(data)["hardware_sets"] if item["hardware_set_ref"] in REFS]
    if [item["hardware_set_ref"] for item in selected] != REFS:
        raise ValueError("gold_scope_mismatch")
    for item in selected:
        for opening in item["openings"]:
            if not set(opening["hardware_set_refs"]) <= set(REFS):
                raise ValueError("gold_scope_has_external_references")
    if (sum(len(s["openings"]) for s in selected),
        sum(len(s["opening_groups"]) for s in selected),
        sum(len(s["component_lines"]) for s in selected)) != (201, 20, 152):
        raise ValueError("gold_scope_inventory_changed")
    return format_json({"hardware_sets": selected})


def load_experiments(run_ids=RUNS):
    experiments = {}
    baseline = None
    for size, ids in sorted(run_ids.items()):
        if not ids or len(ids) > 2:
            raise ValueError("unexpected_experiment_lineage")
        runs = [BatchRun(run_id) for run_id in ids]
        active = runs[-1]
        record = active.manifest()
        reports = [run.report() for run in runs]
        if record.get("status") != "succeeded" or record["mode"] != "experiment" or record["batch_size"] != size:
            raise ValueError("experiment_not_successful")
        if len(runs) == 2 and record["resume_from_run_id"] != ids[0]:
            raise ValueError("experiment_resume_lineage_mismatch")
        if len(runs) == 1 and record.get("resume_from_run_id"):
            raise ValueError("unexpected_experiment_resume")
        identity = (record["markdown_conversion_id"], record["source_markdown_sha256"],
                    record["prompt_template_sha256"], record["schema_sha256"],
                    record["prompt_version"], record["schema_version"],
                    record["provider"], record["model"], record["provider_settings"]["cli"])
        if identity[0] != CONVERSION_ID or baseline is not None and identity != baseline:
            raise ValueError("incomparable_experiment_inputs")
        baseline = identity
        entries = active._batches()
        if [ref for entry in entries for ref in entry["refs"]] != REFS:
            raise ValueError("experiment_set_scope_mismatch")
        for entry in entries:
            state = active._load_state(entry)
            if state.get("status") != "succeeded":
                raise ValueError("unvalidated_batch_artifact")
            checked(active._folder(entry), ARTIFACT, state["artifact_sha256"])
        raw = checked(active.root, ARTIFACT, record["artifact_sha256"])
        schedule = HardwareSchedule.model_validate(load_json(raw))
        if [item.hardware_set_ref for item in schedule.hardware_sets] != REFS:
            raise ValueError("experiment_artifact_scope_mismatch")
        experiments[size] = {
            "run_ids": list(ids), "path": active.root / ARTIFACT, "sha256": sha256(raw),
            "schedule": load_json(raw), "record": record, "reports": reports,
        }
    if list(experiments) != [2, 5, 10, 20]:
        raise ValueError("missing_experiment_size")
    return experiments


def assignment_metrics(gold, predicted):
    def inventory(schedule):
        by_tag = defaultdict(list)
        for hardware_set in schedule["hardware_sets"]:
            for opening in hardware_set["openings"]:
                by_tag[opening["opening_tag"]].append(hardware_set["hardware_set_ref"])
        return by_tag

    left, right = inventory(gold), inventory(predicted)
    detected = sum(min(len(parents), len(right.get(tag, ()))) for tag, parents in left.items())
    ambiguous = sorted(tag for tag in left.keys() | right.keys()
                       if len(left.get(tag, ())) > 1 or len(right.get(tag, ())) > 1)
    matched = [tag for tag in left.keys() & right.keys() if tag not in ambiguous]
    moved = [(tag, left[tag][0], right[tag][0]) for tag in sorted(matched)
             if left[tag][0] != right[tag][0]]
    correct = len(matched) - len(moved)
    gold_count = sum(map(len, left.values()))
    predicted_count = sum(map(len, right.values()))
    return {
        "gold": gold_count, "predicted": predicted_count, "detected": detected,
        "detection_precision": detected / predicted_count if predicted_count else None,
        "detection_recall": detected / gold_count if gold_count else None,
        "detection_f1": 2 * detected / (gold_count + predicted_count)
        if gold_count + predicted_count else None,
        "assignment_assessed": len(matched), "correct_assignments": correct,
        "assignment_accuracy": correct / len(matched) if matched else None,
        "end_to_end_assigned_recall": correct / gold_count if gold_count else None,
        "ambiguous_tags": ambiguous, "moved": moved,
        "missing_tags": sorted(tag for tag in left if tag not in right),
        "unexpected_tags": sorted(tag for tag in right if tag not in left),
    }


def group_collisions(schedule, side):
    collisions = []
    for index, hardware_set in enumerate(schedule["hardware_sets"]):
        groups = defaultdict(list)
        for ordinal, item in enumerate(hardware_set["opening_groups"]):
            groups[canonical_group_ref(item["item_ref"])].append(
                (item["item_ref"], f"/hardware_sets/{index}/opening_groups/{ordinal}"))
        for canonical, entries in groups.items():
            if len(entries) > 1:
                collisions.append({
                    "side": side, "set": hardware_set["hardware_set_ref"],
                    "canonical_id": canonical, "raw_ids": [item[0] for item in entries],
                    "json_paths": [item[1] for item in entries],
                })
    return collisions


def continuation_checks(schedule):
    sets = {item["hardware_set_ref"]: item for item in schedule["hardware_sets"]}
    threshold = [line for line in sets["55"]["component_lines"]
                 if line["component_description"] == "Threshold"
                 and line["source"]["page_numbers"] == [31]
                 and "483 Threshold" in line["source"]["raw_text"]
                 and 'CT-65 x 38"' in line["source"]["raw_text"]]
    return {
        "set_55_pages": sets["55"]["source"]["page_numbers"],
        "page_31_threshold": len(threshold) == 1,
        "set_59_pages": sets["59"]["source"]["page_numbers"],
        "set_60_pages": sets["60"]["source"]["page_numbers"],
    }


def successful_calls(reports):
    rows = [batch for report in reports for batch in report["batches"]
            if batch["reused_from"] is None and batch["usage"] is not None]
    def total(field):
        values = [batch[field] for batch in rows]
        return round(sum(values), 3) if all(value is not None for value in values) else None
    return {
        "calls": len(rows),
        "usage": {name: sum(batch["usage"][name] for batch in rows)
                  if all(name in batch["usage"] for batch in rows) else None for name in USAGE},
        "raw_json_bytes": total("raw_json_bytes"),
        "validated_json_bytes": sum(batch["validated_json_bytes"]
                                    for batch in reports[-1]["batches"]),
        "provider_seconds": total("elapsed_seconds"),
        "slowest_batch_seconds": max((batch["elapsed_seconds"] for batch in rows), default=None),
        "attempt_wall_seconds": [report["wall_seconds"] for report in reports],
        "first_attempt_failures": [
            {"refs": batch["refs"], "error": batch["error_code"]}
            for batch in reports[0]["batches"] if batch["status"] == "failed"
        ],
    }


def selected_metric(metrics, kind, entity=None, field=None, mode="strict"):
    if metrics is None:
        return {"f1": None, "field_accuracy": None, "end_to_end_field_recall": None,
                "outcomes": {"ambiguous": "n/a"}}
    return next(row for row in metrics if row["aggregation"] == "project_micro"
                and row["mode"] == mode and row["metric"] == kind
                and row.get("entity_type") == entity and row.get("field") == field)


def frequent_errors(entities, fields, gold):
    index = {row["entity_result_id"]: row for row in entities if row["mode"] == "strict"}
    by_set, by_field = Counter(), Counter()
    for row in fields:
        if row["mode"] != "strict" or row["outcome"] in ("correct", "not_applicable"):
            continue
        pair = index[row["entity_result_id"]]
        path = pair["gold_path"] or pair["predicted_path"]
        if path and path.startswith("/hardware_sets/"):
            ordinal = int(path.split("/")[2])
            by_set[gold["hardware_sets"][ordinal]["hardware_set_ref"]] += 1
        by_field[(row["entity_type"], row["field"], row["outcome"])] += 1
    return {"sets": by_set.most_common(6), "fields": by_field.most_common(8)}


def percent(value):
    return f"{value:.1%}" if value is not None else "n/a"


def table(lines, names, rows):
    lines += ["| " + " | ".join(names) + " |", "| " + " | ".join("---" for _ in names) + " |"]
    lines += ["| " + " | ".join(str(cell).replace("|", "\\|") for cell in row) + " |" for row in rows]
    lines.append("")


def render_summary(inputs, comparisons):
    lines = [
        "# Bridgeport #41-60: independent batch-size evaluation", "",
        "**Archived raw three-view report.** This earlier diagnostic is preserved for provenance, "
        "not batch-size selection. The [current canonical-artifact report](canonical/report.md) "
        "scores separately standardized JSON with baseline matching.", "",
        "Four genuine Codex extractions were compared with a derived 20-set copy of the full gold JSON. "
        "Neither source JSON nor any prediction was edited or used as a model input. "
        "Each table is one observation per batch size, not a statistical reliability estimate.", "",
        "Gold: 20 hardware sets, 201 tagged openings, 20 opening groups, 152 component lines; "
        "physical pages 23-36. The earlier 200-opening source floor is not the gold count.", "",
        f"Full gold SHA-256: `{inputs['full_gold_sha256']}`. "
        f"Derived scoped gold SHA-256: `{inputs['scoped_gold_sha256']}`. "
        "See [inputs.json](inputs.json) for exact run IDs, source fingerprints and artifact hashes.", "",
        "## Matching views", "",
        "1. **baseline**: literal group IDs; openings paired globally by tag (existing evaluator behavior).",
        "2. **alias**: group `150` and `Item #150` paired within the enclosing set; openings still paired globally.",
        "3. **relationship**: the same group aliases, with openings paired only within the enclosing set.", "",
        "Alias matching is symmetric and preserves leading zeroes. Raw `item_ref` field differences count "
        "as incorrect in all views, even when entities are paired. All views include strict and normalized "
        "field comparison profiles; neither profile rewrites identifiers.", "",
    ]
    table(lines, ("Size", "View", "Status", "Sets F1", "Openings F1", "Groups F1", "Lines F1",
                  "Strict field accuracy", "Strict E2E recall", "Alias-assisted groups"),
          ((size, view, result["status"], *(percent(selected_metric(result["metrics"], "entities", kind)["f1"])
            for kind in ("hardware_set", "opening", "opening_group", "component_line")),
            percent(selected_metric(result["metrics"], "fields")["field_accuracy"]),
            percent(selected_metric(result["metrics"], "fields")["end_to_end_field_recall"]),
            result["alias_assisted"])
           for size, views in comparisons.items() for view, result in views.items()))
    lines += [
        "## Opening detection versus set assignment", "",
        "Detection checks opening tags regardless of parent. Assignment accuracy is the fraction of uniquely "
        "detected tags whose enclosing set agrees; end-to-end assigned recall uses all gold tags as denominator. "
        "Ambiguous duplicate tags are listed, not assigned by guesswork. Relationship-view opening F1 also "
        "penalizes a moved opening as missing plus unexpected; baseline/alias F1 can match its tag while the "
        "`parent_hardware_set_ref` field is incorrect.", "",
    ]
    table(lines, ("Size", "Gold / predicted", "Tag detection F1", "Assignment assessed",
                  "Correct", "Assignment accuracy", "E2E assigned recall", "Moves", "Ambiguous"),
          ((size, f"{a['gold']} / {a['predicted']}", percent(a["detection_f1"]),
            a["assignment_assessed"], a["correct_assignments"], percent(a["assignment_accuracy"]),
            percent(a["end_to_end_assigned_recall"]), len(a["moved"]), len(a["ambiguous_tags"]))
           for size, a in inputs["assignments"].items()))
    lines += ["## Critical strict fields", ""]
    table(lines, ("Size", "View", "Entity", "Field", "Matched accuracy", "E2E recall", "Ambiguous"),
          ((size, view, kind, field,
            percent(selected_metric(result["metrics"], "fields", kind, field)["field_accuracy"]),
            percent(selected_metric(result["metrics"], "fields", kind, field)["end_to_end_field_recall"]),
            selected_metric(result["metrics"], "fields", kind, field)["outcomes"]["ambiguous"])
           for size, views in comparisons.items() for view, result in views.items()
           for kind, field in CRITICAL_FIELDS))
    lines += ["## Usage, latency and recovery", ""]
    table(lines, ("Size", "New calls", "Input", "Cached input", "Output", "Reasoning output",
                  "Raw bytes", "Validated bytes", "Provider seconds", "Slowest seconds", "Run wall seconds"),
          ((size, usage["calls"], *(usage["usage"][name] for name in USAGE),
            usage["raw_json_bytes"], usage["validated_json_bytes"], usage["provider_seconds"],
            usage["slowest_batch_seconds"], " + ".join(map(str, usage["attempt_wall_seconds"])))
           for size, usage in inputs["usage"].items()))
    lines += [
        "Provider usage is counted only on fresh, reported calls; reused batches incur no new usage. "
        "Cost is unknown where Codex did not report it. Wall time for recovered runs is shown per attempt, "
        "not as uninterrupted execution. These experiments were not published to Snowflake.", "",
        "### First-attempt failures", "",
    ]
    for size, usage in inputs["usage"].items():
        failures = usage["first_attempt_failures"]
        lines += [f"- {size} sets: " + (", ".join(
            f"#{row['refs'][0]}-{row['refs'][-1]} `{row['error']}`" for row in failures) if failures else "none")]
    lines += ["", "## Identifier normalization collisions", ""]
    for size, collisions in inputs["collisions"].items():
        lines.append(f"- {size} sets: " + (json.dumps(collisions, ensure_ascii=False) if collisions else "none"))
    lines += ["", "## Cross-page evidence checks", ""]
    table(lines, ("Size", "Set #55 pages", "CT-65 x 38 in page-31 threshold",
                  "Set #59 pages", "Set #60 pages"),
          ((size, value["set_55_pages"], value["page_31_threshold"],
            value["set_59_pages"], value["set_60_pages"])
           for size, value in inputs["continuations"].items()))
    lines += [
        "", "## Review notes and per-size audits", "",
        "Matching counts and source-derived floors do not prove field accuracy. Strict scores include printed "
        "group-ID formatting differences; the alias view isolates this effect without changing global opening "
        "matching. The relationship view isolates the further effect of set-scoped opening matching. Review "
        "product specifications, quantities, source citations and mismatches in the linked detailed audits "
        "before selecting any default. A possible gold disagreement requires source-PDF review, not an "
        "automatic gold correction. Exact `source.raw_text` mismatches also include differences in "
        "Markdown punctuation/table formatting; examine citations and source pages separately.", "",
    ]
    for size, views in comparisons.items():
        lines += [f"### Batch size {size}", ""]
        a = inputs["assignments"][size]
        errors = views["alias"]["frequent_errors"]
        lines += [f"Opening moves (tag, gold set, predicted set): {a['moved'][:12] or 'none'}.",
                  f"Missing / unexpected opening tags: {a['missing_tags'] or 'none'} / "
                  f"{a['unexpected_tags'] or 'none'}.",
                  f"Sets with most strict field discrepancies: {errors['sets'] or 'none'}.",
                  f"Most frequent strict field discrepancies: {errors['fields'] or 'none'}.", ""]
        for view, result in views.items():
            lines.append(f"- [{view} report]({size}/{view}/report.md) "
                         f"(`{result['run_id']}`; all audit JSONL files in the same directory).")
        lines.append("")
    lines += [
        "Prediction files remain in private `.div8/semantic` checkpoints; links to them inside detailed "
        "reports work only in the original local workspace. Audit records contain the original JSON paths, "
        "while [inputs.json](inputs.json) pins each prediction hash.", "",
        "After a separately approved and fully published 90-set document run, evaluate that verified artifact "
        "against the unchanged full Bridgeport gold with the same three views. Record its tokens and wall time "
        "separately from the evaluation; do not send gold to the extraction provider.", "",
        "**Gate A:** present these scores and discrepancies for user review. Do not choose a batch-size default "
        "or trigger the 90-set document run until the report is accepted.", "",
    ]
    return "\n".join(lines)


def generate(output=OUTPUT, gold_path=GOLD, run_ids=RUNS):
    experiments = load_experiments(run_ids)
    before_gold = sha256(gold_path.read_bytes())
    scoped = gold_subset(gold_path)
    output.mkdir(parents=True, exist_ok=True)
    scoped_path = output / "gold_scoped.json"
    if scoped_path.exists() and scoped_path.read_bytes() != scoped:
        raise ValueError("scoped_gold_changed")
    scoped_path.write_bytes(scoped)
    gold = load_json(scoped)
    inputs = {
        "source_commit": "78e9902", "full_gold_sha256": before_gold,
        "scoped_gold_sha256": sha256(scoped), "set_refs": REFS,
        "assignments": {}, "usage": {}, "collisions": {}, "continuations": {}, "experiments": {},
    }
    comparisons = {}
    for size, item in experiments.items():
        inputs["experiments"][size] = {
            "run_ids": item["run_ids"], "artifact_sha256": item["sha256"],
            "artifact_path_local_only": str(item["path"]), "source_markdown_sha256":
            item["record"]["source_markdown_sha256"], "model": item["record"]["model"],
            "prompt_version": item["record"]["prompt_version"],
            "schema_version": item["record"]["schema_version"],
        }
        inputs["assignments"][size] = assignment_metrics(gold, item["schedule"])
        inputs["continuations"][size] = continuation_checks(item["schedule"])
        inputs["usage"][size] = successful_calls(item["reports"])
        collisions = group_collisions(gold, "gold") + group_collisions(item["schedule"], "predicted")
        inputs["collisions"][size] = collisions
        comparisons[size] = {}
        for view in ARCHIVED_MATCHING_MODES:
            folder = output / str(size) / view
            if collisions and view != "baseline":
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "report.md").write_text(
                    "# Identifier normalization collisions\n\n" + json.dumps(collisions, indent=2) + "\n",
                    encoding="utf-8")
                comparisons[size][view] = {
                    "status": "unavailable_collision", "metrics": None, "run_id": "n/a",
                    "alias_assisted": "n/a", "frequent_errors": {"sets": [], "fields": []},
                }
                continue
            project = ProjectSpec(project_id="bridgeport", gold=str(scoped_path), predicted=str(item["path"]),
                                  pdf_page_count=49, metadata=Metadata(
                                      prediction_run_id=item["run_ids"][-1],
                                      gold_dataset_version=before_gold,
                                      model=item["record"]["model"],
                                      prompt_version=item["record"]["prompt_version"],
                                      schema_version=item["record"]["schema_version"],
                                      notes="Independent 20-set experiment; no gold data in model input.",
                                  ))
            try:
                run, metrics, entities, fields = evaluate([project], matching_mode=view)
            except IdentifierCollision as error:
                inputs["collisions"][size].extend(error.collisions)
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "report.md").write_text(
                    "# Identifier collisions\n\n" + json.dumps(error.collisions, indent=2) + "\n",
                    encoding="utf-8")
                comparisons[size][view] = {
                    "status": "unavailable_collision", "metrics": None, "run_id": "n/a",
                    "alias_assisted": "n/a", "frequent_errors": {"sets": [], "fields": []},
                }
                continue
            if run["projects"][0]["semantic_status"] != "complete":
                raise ValueError(f"incomplete_evaluation:{size}:{view}")
            write_results(folder, run, metrics, entities, fields)
            detailed = folder / "report.md"
            detailed.write_text(detailed.read_text(encoding="utf-8").rstrip() + "\n", encoding="utf-8")
            field_audit = folder / "eval_field_results.jsonl"
            (folder / "eval_field_results.jsonl.gz").write_bytes(gzip.compress(field_audit.read_bytes(), mtime=0))
            field_audit.unlink()
            comparisons[size][view] = {
                "status": "complete", "metrics": metrics, "run_id": run["eval_run_id"],
                "alias_assisted": sum(row["matching_method"] == "item_ref_alias_within_set"
                                      for row in entities if row["mode"] == "strict"),
                "frequent_errors": frequent_errors(entities, fields, gold),
            }
    (output / "inputs.json").write_bytes(format_json(inputs))
    (output / "report.md").write_text(render_summary(inputs, comparisons), encoding="utf-8")
    if before_gold != sha256(gold_path.read_bytes()) or any(
        item["sha256"] != sha256(item["path"].read_bytes()) for item in experiments.values()
    ):
        raise ValueError("evaluation_input_changed")
    return output / "report.md"


if __name__ == "__main__":
    print(generate())
