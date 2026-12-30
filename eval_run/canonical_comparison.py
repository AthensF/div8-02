"""Compare canonical V1 copies, retaining the earlier raw report as an archive."""

import gzip
import json
from pathlib import Path

from schedule_normalization import RULES_VERSION, normalize_v1

from .batch_comparison import (
    CONVERSION_ID, CRITICAL_FIELDS, GOLD, GOLD_SHA256, OUTPUT, REFS, USAGE,
    assignment_metrics, continuation_checks, format_json, frequent_errors,
    gold_subset, load_experiments, percent, selected_metric, sha256, successful_calls, table,
)
from .inputs import load_json
from .metrics import calculate_metrics
from .normalization import stable_json
from .runner import Metadata, ProjectSpec, evaluate, write_results

OUTPUT_DIR = OUTPUT / "canonical"
MATCHING_MODES = ("baseline", "relationship_only")
EXCLUDED_BUSINESS_FIELDS = ("source.raw_text",)


def business_field_metrics(run, entities, fields):
    """Recompute both numerators and denominators after excluding evidence text."""
    project = run["projects"][0]
    if project["semantic_status"] != "complete":
        raise ValueError("incomplete_evaluation_for_business_field_metrics")
    selected = [row for row in fields if row["field"] not in EXCLUDED_BUSINESS_FIELDS]
    availability = {project["project_id"]: (True, True, "complete")}
    return [{
        **row, "field_profile": "without_source_raw_text",
        "excluded_fields": list(EXCLUDED_BUSINESS_FIELDS),
    } for row in calculate_metrics(entities, selected, availability, run["eval_run_id"])
        if row["metric"] == "fields"]


def _write_canonical(path, result):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() != result.canonical_bytes:
        raise ValueError(f"canonical_artifact_changed:{path.name}")
    path.write_bytes(result.canonical_bytes)
    audit = path.with_suffix(".audit.json")
    payload = format_json(result.audit)
    if audit.exists() and audit.read_bytes() != payload:
        raise ValueError(f"normalization_audit_changed:{audit.name}")
    audit.write_bytes(payload)
    return path


def _score(output, gold_path, predicted_path, record, run_id, mode, source_hash):
    target = output / str(record["batch_size"]) / mode
    project = ProjectSpec(
        project_id="bridgeport", gold=str(gold_path), predicted=str(predicted_path),
        pdf_page_count=49, metadata=Metadata(
            prediction_run_id=run_id, gold_dataset_version=GOLD_SHA256,
            model=record["model"], prompt_version=record["prompt_version"],
            schema_version=record["schema_version"],
            notes=f"Post-normalization V1 rule {RULES_VERSION}; original prediction SHA-256: {source_hash}. "
                  "No gold or canonical JSON was used in model inference.",
        ),
    )
    run, metrics, entities, fields = evaluate([project], matching_mode=mode)
    if run["projects"][0]["semantic_status"] != "complete":
        raise ValueError(f"incomplete_canonical_evaluation:{run_id}:{mode}")
    write_results(target, run, metrics, entities, fields)
    filtered = business_field_metrics(run, entities, fields)
    (target / "eval_business_field_metrics.jsonl").write_text(
        "".join(stable_json(row) + "\n" for row in filtered), encoding="utf-8",
    )
    detailed = target / "report.md"
    detailed.write_text(detailed.read_text(encoding="utf-8").rstrip() + "\n", encoding="utf-8")
    field_audit = target / "eval_field_results.jsonl"
    (target / "eval_field_results.jsonl.gz").write_bytes(gzip.compress(field_audit.read_bytes(), mtime=0))
    field_audit.unlink()
    return {
        "run_id": run["eval_run_id"], "metrics": metrics, "business_metrics": filtered,
        "frequent_errors": frequent_errors(entities, fields, load_json(gold_path.read_bytes())),
    }


def gold_scope_origins(full_gold):
    indexed = [(ordinal, item["hardware_set_ref"])
               for ordinal, item in enumerate(full_gold["hardware_sets"])
               if item["hardware_set_ref"] in REFS]
    if [ref for _, ref in indexed] != REFS:
        raise ValueError("full_gold_scope_paths_mismatch")
    return [{
        "hardware_set_ref": ref,
        "full_gold_path": f"/hardware_sets/{ordinal}",
        "scoped_gold_path": f"/hardware_sets/{scoped_ordinal}",
    } for scoped_ordinal, (ordinal, ref) in enumerate(indexed)]


def evidence_checks(schedule):
    sets = {item["hardware_set_ref"]: item for item in schedule["hardware_sets"]}
    opening = sets["42"]["openings"][0]
    groups = sets["54"]["opening_groups"]
    return {
        "set_42_opening_tag": opening["opening_tag"],
        "set_42_opening_pages": opening["source"]["page_numbers"],
        "set_54_group_count": len(groups),
        "set_54_group_150_pages": [
            group["source"]["page_numbers"] for group in groups if group["item_ref"] == "150"
        ],
        **continuation_checks(schedule),
    }


def render_report(manifest, scores):
    lines = [
        "# Bridgeport #41-60: canonical-artifact batch evaluation", "",
        "This is the **current A report for review**. The [earlier raw three-view report](../report.md) "
        "is retained as a historical archive; its raw scores are not used to rank batch sizes. "
        "All four genuine saved model outputs and the scoped gold reference were separately normalized "
        "with the **same** V1 rule before scoring. Original input JSON bytes remain unchanged.", "",
        f"Rules version `{RULES_VERSION}` transforms only supported printed opening-group IDs "
        "(`Item #150` to `150`, including existing case/whitespace variants). Leading zeros survive; "
        "unsupported values are flagged rather than repaired. Every candidate and changed value is recorded "
        "in a JSON-Pointer-level audit. No normalization collision was found.", "",
        "Gold inventory: 20 sets, 201 openings, 20 groups, 152 component lines (#41-60, pages 23-36). "
        "Scores use one prediction per size: they are not a reliability distribution. "
        f"Full gold SHA-256 `{GOLD_SHA256}`; [inputs and derived hashes](inputs.json).", "",
        "No LLM judge or evaluation prompt is used: scoring is deterministic Python. The saved predictions "
        "were generated earlier with the [extraction prompt](../../../eval_set/prompts/v1.0_hardware_set_prompt.md) "
        f"(version `1.0.0`, template SHA-256 `{manifest['extraction_prompt_template_sha256']}`); "
        "gold and evaluation artifacts were not supplied to that prompt.", "",
        "## Entity and field quality", "",
        "All four sizes use **literal group-ID and global opening-tag matching on canonical JSON**. "
        "The separate `relationship_only` view changes only opening matching to require the same enclosing set. "
        "Strict/normalized below refer to **field-comparison profiles**, not data transformation. "
        "Group aliases are standardized upstream; the evaluator does not need alias matching for this report.", "",
    ]
    table(lines, ("Size", "Matching", "Sets F1", "Openings F1", "Groups F1", "Lines F1",
                  "Strict field accuracy", "Strict E2E recall", "Normalized field accuracy"),
          ((size, mode, *(percent(selected_metric(item["metrics"], "entities", kind)["f1"])
            for kind in ("hardware_set", "opening", "opening_group", "component_line")),
            percent(selected_metric(item["metrics"], "fields")["field_accuracy"]),
            percent(selected_metric(item["metrics"], "fields")["end_to_end_field_recall"]),
           percent(selected_metric(item["metrics"], "fields", mode="normalized")["field_accuracy"]))
           for size, modes in scores.items() for mode, item in modes.items()))
    lines += [
        "The two field profiles below score the same canonical JSON with the same baseline "
        "entity matcher; only field-value comparison differs.", "",
    ]
    table(lines, ("Size", "Field profile", "Matched accuracy", "Matched coverage",
                  "End-to-end recall"),
          ((size, profile,
            percent(selected_metric(scores[size]["baseline"]["metrics"], "fields", mode=profile)
                    ["field_accuracy"]),
            percent(selected_metric(scores[size]["baseline"]["metrics"], "fields", mode=profile)
                    ["field_coverage"]),
            percent(selected_metric(scores[size]["baseline"]["metrics"], "fields", mode=profile)
                    ["end_to_end_field_recall"]))
           for size in scores for profile in ("strict", "normalized")))
    lines += [
        "## Field quality excluding source.raw_text", "",
        "This supplemental view excludes **every** `source.raw_text` field, correct or incorrect, "
        "from both numerators and denominators across hardware sets, openings, opening groups and "
        "component lines. It keeps `source.page_numbers`, all other business fields, the same canonical "
        "inputs, and the same entity matches. Source text remains available in the unfiltered audit "
        "and may still be used as evidence when pairing component lines; this filter changes scoring "
        "only, not matching. The denominators make that distinction auditable.", "",
    ]
    table(lines, ("Size", "Matching", "Field profile", "All-field accuracy",
                  "Without raw text accuracy (correct / compared)", "Without raw text coverage",
                  "Without raw text E2E recall (correct / gold populated)"),
          ((size, mode, profile,
            percent(selected_metric(item["metrics"], "fields", mode=profile)["field_accuracy"]),
            f"{percent(selected_metric(item['business_metrics'], 'fields', mode=profile)['field_accuracy'])} "
            f"({selected_metric(item['business_metrics'], 'fields', mode=profile)['field_accuracy_numerator']} / "
            f"{selected_metric(item['business_metrics'], 'fields', mode=profile)['field_accuracy_denominator']})",
            percent(selected_metric(item["business_metrics"], "fields", mode=profile)["field_coverage"]),
            f"{percent(selected_metric(item['business_metrics'], 'fields', mode=profile)['end_to_end_field_recall'])} "
            f"({selected_metric(item['business_metrics'], 'fields', mode=profile)['end_to_end_field_recall_numerator']} / "
            f"{selected_metric(item['business_metrics'], 'fields', mode=profile)['end_to_end_field_recall_denominator']})")
           for size, modes in scores.items() for mode, item in modes.items()
           for profile in ("strict", "normalized")))
    lines += [
        "### Without raw text, by entity type (baseline, strict)", "",
    ]
    table(lines, ("Size", "Entity", "Matched accuracy", "End-to-end recall"),
          ((size, kind,
            percent(selected_metric(scores[size]["baseline"]["business_metrics"], "fields", kind)
                    ["field_accuracy"]),
            percent(selected_metric(scores[size]["baseline"]["business_metrics"], "fields", kind)
                    ["end_to_end_field_recall"]))
           for size in scores for kind in ("hardware_set", "opening", "opening_group", "component_line")))
    lines += [
        "## Opening detection and assignment", "",
        "Detection F1 ignores enclosing set; assignment accuracy counts unique detected tags assigned "
        "to their correct set. End-to-end assigned recall uses all gold tags. The relationship view's "
        "opening F1 penalizes an otherwise detected tag placed in the wrong set.", "",
    ]
    table(lines, ("Size", "Gold / predicted", "Tag detection F1", "Correct / assessed assignments",
                  "Assignment accuracy", "End-to-end assigned recall", "Missing / extra tags"),
          ((size, f"{row['gold']} / {row['predicted']}", percent(row["detection_f1"]),
            f"{row['correct_assignments']} / {row['assignment_assessed']}",
            percent(row["assignment_accuracy"]), percent(row["end_to_end_assigned_recall"]),
            f"{row['missing_tags']} / {row['unexpected_tags']}")
           for size, row in manifest["assignments"].items()))
    lines += ["## Critical fields (strict comparisons of canonical values)", ""]
    table(lines, ("Size", "Entity", "Field", "Matched accuracy", "E2E recall"),
          ((size, kind, field,
            percent(selected_metric(scores[size]["baseline"]["metrics"], "fields", kind, field)["field_accuracy"]),
            percent(selected_metric(scores[size]["baseline"]["metrics"], "fields", kind, field)
                    ["end_to_end_field_recall"]))
           for size in scores for kind, field in CRITICAL_FIELDS))
    lines += ["## Normalization audit", ""]
    table(lines, ("Artifact", "Source SHA-256", "Canonical SHA-256", "Changed", "Already", "Unrecognized", "Audit"),
          ((label, data["source_sha256"], data["canonical_sha256"],
            data["transformed"], data["already_canonical"], data["unrecognized"],
            f"[changes](artifacts/{label}.audit.json)")
           for label, data in manifest["artifacts"].items()))
    lines += [
        "Canonical copies are separately identified, tracked V1 JSON. A second pass produces the same bytes "
        "and no new changes. Gold and predictions are processed independently: no gold lookup is performed "
        "while normalizing a prediction. Collision errors would block the canonical artifact and the report.", "",
        "## Tokens, processing time and recovery", "",
    ]
    table(lines, ("Size", "New calls", "Input", "Cached input", "Output", "Reasoning output",
                  "Raw JSON bytes", "Validated JSON bytes", "Provider seconds", "Slowest seconds",
                  "Airflow wall seconds"),
          ((size, usage["calls"], *(usage["usage"][name] for name in USAGE),
            usage["raw_json_bytes"], usage["validated_json_bytes"], usage["provider_seconds"],
            usage["slowest_batch_seconds"], " + ".join(map(str, usage["attempt_wall_seconds"])))
           for size, usage in manifest["usage"].items()))
    lines += [
        "Usage/time are from the **original inference runs**, not extra normalization or evaluation calls. "
        "Reused batches are not double-counted. The size-2 first attempt required validation-only recovery; "
        "the size-5 first attempt hit a provider quota limit and resumed only missing work. "
        "These single runs do not establish repeatability; unreported cost remains unknown.", "",
        "### Original first-attempt failures", "",
    ]
    for size, usage in manifest["usage"].items():
        failures = usage["first_attempt_failures"]
        details = ", ".join(f"#{entry['refs'][0]}-{entry['refs'][-1]} `{entry['error']}`"
                            for entry in failures) if failures else "none"
        lines.append(f"- {size} sets: {details}")
    lines += [
        "", "## Source-evidence spot checks", "",
        "These are the model's cited pages and identifiers, not independently scored field accuracy. "
        "[inputs.json](inputs.json) maps each scoped gold set path to its path in the unchanged full "
        "gold JSON; child JSON Pointers retain the same suffix.", "",
    ]
    table(lines, ("Size", "Set #42 tag / pages", "Set #54 groups / #150 pages",
                  "Set #55 pages", "Page-31 threshold", "Set #59 pages", "Set #60 pages"),
          ((size, f"{check['set_42_opening_tag']} / {check['set_42_opening_pages']}",
            f"{check['set_54_group_count']} / {check['set_54_group_150_pages']}",
            check["set_55_pages"], check["page_31_threshold"],
            check["set_59_pages"], check["set_60_pages"])
           for size, check in manifest["evidence_checks"].items()))
    lines += ["", "## Reviewer notes", ""]
    for size, modes in scores.items():
        row = modes["baseline"]["frequent_errors"]
        lines += [
            f"### {size} sets", "",
            f"Most frequent nonmatching fields: {row['fields'] or 'none'}.",
            f"Sets with most discrepancies: {row['sets'] or 'none'}.",
            f"- [Canonical baseline audit]({size}/baseline/report.md)",
            f"- [Separate relationship audit]({size}/relationship_only/report.md)", "",
        ]
    lines += [
        "Raw `source.raw_text` comparisons can reflect Markdown punctuation/table-format differences; "
        "review source pages and dimensions before equating every literal mismatch with a takeoff error. "
        "Canonical-only scoring is a **change in evaluation input**, not a correction to raw model output. "
        "If a gold annotation appears inconsistent, flag it for source review; do not edit the reference silently.", "",
        "After a separately approved and published 90-set run, the same normalizer can derive a full-90 "
        "canonical gold and prediction and score them offline with this baseline and the separate "
        "relationship view. These four 20-set inputs were non-publishing experiments; no document artifact "
        "was published. Gold must never enter extraction prompts.", "",
        "**A review gate:** confirm the canonical results and methodology before selecting a configurable "
        "default batch size or running/publishing all 90 sets.", "",
    ]
    return "\n".join(lines)


def generate(output=OUTPUT_DIR):
    experiments = load_experiments()
    source_gold = GOLD.read_bytes()
    if sha256(source_gold) != GOLD_SHA256:
        raise ValueError("gold_source_hash_changed")
    raw_scoped = gold_subset()
    scoped_path = OUTPUT / "gold_scoped.json"
    if scoped_path.read_bytes() != raw_scoped:
        raise ValueError("scoped_gold_hash_mismatch")
    artifact_dir = output / "artifacts"
    manifest = {
        "rules_version": RULES_VERSION, "full_gold_sha256": GOLD_SHA256,
        "full_gold_path_repo": "eval_set/bridgeport/v1.0_eval_bridgeport.json",
        "raw_scoped_gold_sha256": sha256(raw_scoped), "markdown_conversion_id": CONVERSION_ID,
        "extraction_prompt_template_sha256": experiments[2]["record"]["prompt_template_sha256"],
        "field_metric_profiles": {
            "all_fields": [],
            "without_source_raw_text": list(EXCLUDED_BUSINESS_FIELDS),
        },
        "gold_scope_origins": gold_scope_origins(load_json(source_gold)),
        "set_refs": REFS, "artifacts": {}, "experiments": {}, "assignments": {},
        "usage": {}, "evidence_checks": {},
    }
    gold = normalize_v1(raw_scoped)
    canonical_gold = _write_canonical(artifact_dir / "gold_scoped.json", gold)
    results = {}
    for label, normalized in [("gold_scoped", gold)]:
        manifest["artifacts"][label] = artifact_info(normalized)
    for size, experiment in experiments.items():
        raw = experiment["path"].read_bytes()
        if sha256(raw) != experiment["sha256"]:
            raise ValueError("raw_prediction_changed")
        canonical = normalize_v1(raw)
        label = f"pred_{size}"
        pred_path = _write_canonical(artifact_dir / f"{label}.json", canonical)
        manifest["artifacts"][label] = artifact_info(canonical)
        manifest["experiments"][size] = {
            "run_ids": experiment["run_ids"], "raw_checkpoint_sha256": experiment["sha256"],
            "canonical_sha256": canonical.audit["canonical_sha256"],
            "provider": experiment["record"]["provider"], "model": experiment["record"]["model"],
            "prompt_version": experiment["record"]["prompt_version"],
            "schema_version": experiment["record"]["schema_version"],
        }
        manifest["assignments"][size] = assignment_metrics(
            load_json(gold.canonical_bytes), load_json(canonical.canonical_bytes))
        manifest["usage"][size] = successful_calls(experiment["reports"])
        manifest["evidence_checks"][size] = evidence_checks(load_json(canonical.canonical_bytes))
        results[size] = {
            mode: _score(output, canonical_gold, pred_path, experiment["record"],
                         experiment["run_ids"][-1], mode, experiment["sha256"])
            for mode in MATCHING_MODES
        }
    (output / "inputs.json").write_bytes(format_json(manifest))
    report = output / "report.md"
    report.write_text(render_report(manifest, results), encoding="utf-8")
    if sha256(GOLD.read_bytes()) != GOLD_SHA256 or any(
        sha256(item["path"].read_bytes()) != item["sha256"] for item in experiments.values()
    ):
        raise ValueError("evaluation_input_changed")
    return report


def artifact_info(result):
    candidates = result.audit["candidates"]
    return {
        "source_sha256": result.audit["input_sha256"],
        "canonical_sha256": result.audit["canonical_sha256"],
        "derivation_id": result.audit["derivation_id"],
        "transformed": len(result.audit["transformations"]),
        "already_canonical": sum(row["status"] == "already_canonical" for row in candidates),
        "unrecognized": sum(row["status"] == "unrecognized" for row in candidates),
    }


if __name__ == "__main__":
    print(generate())
