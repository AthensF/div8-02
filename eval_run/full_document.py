"""Retrospective full Bridgeport evaluation of a verified published document."""

import gzip
import json
from collections import Counter
from pathlib import Path

from schedule_normalization import RULES_VERSION, normalize_v1
from semantic_extraction.attempt import ARTIFACT
from semantic_extraction.batch_attempt import BatchRun, checked
from semantic_extraction.schemas.v1 import HardwareSchedule

from .batch_comparison import (
    GOLD, GOLD_SHA256, assignment_metrics, format_json, percent, selected_metric, sha256,
    successful_calls, table,
)
from .canonical_comparison import (
    EXCLUDED_BUSINESS_FIELDS, _write_canonical, artifact_info, business_field_metrics,
)
from .inputs import load_json
from .normalization import stable_json
from .runner import Metadata, ProjectSpec, evaluate, write_results
from .source_links import SourceLinks

OUTPUT = Path(__file__).resolve().parent / "bridgeport_full_90"
PDF = "../../../eval_set/bridgeport/Bridgeport%20-%2008-70-00-Hardware-Schedule%20-%20REF.pdf"
MODES = ("baseline", "relationship_only")
DISCREPANCIES = ("incorrect", "missing_from_prediction", "unexpectedly_populated", "ambiguous")


def source_pages(document, path):
    """Cite the exact entity if present, otherwise its enclosing hardware set."""
    if path is None:
        return []
    parts = path.strip("/").split("/")
    if len(parts) < 2 or parts[0] != "hardware_sets":
        return []
    try:
        parent = document["hardware_sets"][int(parts[1])]
        entity = parent if len(parts) == 2 else parent[parts[2]][int(parts[3])]
    except (KeyError, IndexError, ValueError, TypeError):
        return []
    return entity.get("source", {}).get("page_numbers", []) or parent["source"]["page_numbers"]


def page_link(pages):
    return ", ".join(f"[PDF p. {page}]({PDF}#page={page})" for page in pages) or "not cited"


def _cell(value):
    if value is None:
        return "null"
    text = json.dumps(value, ensure_ascii=False, allow_nan=False)
    return text.replace("|", "\\|").replace("\n", " ")[:240]


def field_discrepancies(entities, fields, gold, predicted):
    index = {row["entity_result_id"]: row for row in entities if row["mode"] == "strict"}
    rows = []
    for row in fields:
        if row["mode"] != "strict" or row["outcome"] not in DISCREPANCIES:
            continue
        parent = index[row["entity_result_id"]]
        gold_path, pred_path = parent["gold_path"], parent["predicted_path"]
        rows.append({
            "entity_type": row["entity_type"], "entity_id": row["entity_id"],
            "gold_set_ref": parent["gold_parent_id"] if row["entity_type"] != "hardware_set"
                            else parent["gold_id"],
            "predicted_set_ref": parent["predicted_parent_id"] if row["entity_type"] != "hardware_set"
                                 else parent["predicted_id"],
            "field": row["field"], "outcome": row["outcome"],
            "business_relevant": row["field"] not in EXCLUDED_BUSINESS_FIELDS,
            "gold_value": row["gold_value"], "predicted_value": row["predicted_value"],
            "gold_path": gold_path, "predicted_path": pred_path,
            "gold_pages": source_pages(gold, gold_path),
            "predicted_pages": source_pages(predicted, pred_path),
        })
    return rows


def _write_discrepancy_report(destination, filename, title, rows):
    lines = [
        f"# {title}", "",
        "PDF links refer to **physical** page numbers cited on each source entity, not inferred pages; "
        "gold and prediction citations are shown separately. JSON links resolve to lines in the "
        "readable canonical copies. `source.raw_text` rows have `business_relevant: false` in JSONL but are "
        "still shown here for spot checking. Unmatched entities are also listed in `report.md` and "
        "`eval_entity_results.jsonl`.", "",
    ]
    table(lines, ("Set (gold / predicted)", "Entity", "Field", "Outcome", "Gold", "Predicted",
                  "Gold evidence", "Predicted evidence", "JSON lines", "JSON paths"),
          ((f"{row['gold_set_ref']} / {row['predicted_set_ref']}", row["entity_id"],
            row["field"], row["outcome"], _cell(row["gold_value"]), _cell(row["predicted_value"]),
            page_link(row["gold_pages"]), page_link(row["predicted_pages"]),
            f"{row['gold_json_link'] or 'not present'} / {row['predicted_json_link'] or 'not present'}",
            f"{row['gold_path']} / {row['predicted_path']}")
           for row in rows))
    (destination / filename).write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _write_readable(path, document):
    payload = format_json(document)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() != payload:
        raise ValueError(f"readable_canonical_artifact_changed:{path.name}")
    path.write_bytes(payload)
    return path


def _audit(output, mode, run, metrics, entities, fields, gold, predicted, link_paths):
    destination = output / mode
    write_results(destination, run, metrics, entities, fields)
    filtered = business_field_metrics(run, entities, fields)
    (destination / "eval_business_field_metrics.jsonl").write_text(
        "".join(stable_json(row) + "\n" for row in filtered), encoding="utf-8",
    )
    plain = destination / "eval_field_results.jsonl"
    (destination / "eval_field_results.jsonl.gz").write_bytes(gzip.compress(plain.read_bytes(), mtime=0))
    plain.unlink()
    discrepancies = field_discrepancies(entities, fields, gold, predicted)
    gold_links = SourceLinks.from_summary({
        "path": str(link_paths[0]), "sha256": sha256(link_paths[0].read_bytes()),
        "json_valid": True,
    }, destination)
    predicted_links = SourceLinks.from_summary({
        "path": str(link_paths[1]), "sha256": sha256(link_paths[1].read_bytes()),
        "json_valid": True,
    }, destination)
    for row in discrepancies:
        row["gold_json_link"] = gold_links.field_link(row["gold_path"], row["field"])
        row["predicted_json_link"] = predicted_links.field_link(row["predicted_path"], row["field"])
    (destination / "field_discrepancies.jsonl").write_text(
        "".join(stable_json(row) + "\n" for row in discrepancies), encoding="utf-8",
    )
    _write_discrepancy_report(
        destination, "field_discrepancies.md",
        f"Full Bridgeport field discrepancies ({mode})", discrepancies,
    )
    business = [row for row in discrepancies if row["business_relevant"]]
    _write_discrepancy_report(
        destination, "business_field_discrepancies.md",
        f"Full Bridgeport business-field discrepancies ({mode})", business,
    )
    return filtered, discrepancies


def _verified_document(run, store=None):
    record = run.manifest()
    if (record.get("mode") != "document" or record.get("status") != "succeeded"
            or not record.get("published") or record.get("batch_size") != 20):
        raise ValueError("not_successfully_published_20_set_document")
    if len(run._batches()) != 5 or any(run._load_state(entry).get("status") != "succeeded"
                                     for entry in run._batches()):
        raise ValueError("incomplete_document_batches")
    raw = checked(run.root, ARTIFACT, record["artifact_sha256"])
    parsed = HardwareSchedule.model_validate(load_json(raw))
    if [s.hardware_set_ref for s in parsed.hardware_sets] != [str(n) for n in range(1, 91)]:
        raise ValueError("document_set_coverage_mismatch")
    if store is None:
        from contextlib import closing
        from ingestion.upload_markdown import connection
        from semantic_extraction.storage import SnowflakeStore

        with closing(connection()) as conn, closing(conn.cursor()) as cursor:
            if SnowflakeStore(cursor).verify(record) != raw:
                raise ValueError("document_registry_or_stage_mismatch")
    elif store.verify(record) != raw:
        raise ValueError("document_registry_or_stage_mismatch")
    return record, raw


def _run_reports(active):
    reports = []
    seen = set()
    current = active
    while current:
        if current.run_id in seen:
            raise ValueError("cyclic_resume_lineage")
        seen.add(current.run_id)
        reports.append(current.report())
        prior = current.manifest().get("resume_from_run_id")
        current = BatchRun(prior) if prior else None
    reports.reverse()
    return reports


def generate(run_id, output=OUTPUT):
    active = BatchRun(run_id)
    record, raw_pred = _verified_document(active)
    raw_gold = GOLD.read_bytes()
    if sha256(raw_gold) != GOLD_SHA256:
        raise ValueError("full_gold_hash_changed")
    if [s.hardware_set_ref for s in HardwareSchedule.model_validate(load_json(raw_gold)).hardware_sets
            ] != [str(n) for n in range(1, 91)]:
        raise ValueError("full_gold_set_coverage_mismatch")
    gold = normalize_v1(raw_gold)
    pred = normalize_v1(raw_pred)
    artifact_dir = output / "artifacts"
    gold_path = _write_canonical(artifact_dir / "gold_full.json", gold)
    pred_path = _write_canonical(artifact_dir / "pred_full.json", pred)
    scores = {}
    pair = (load_json(gold.canonical_bytes), load_json(pred.canonical_bytes))
    link_paths = (
        _write_readable(artifact_dir / "gold_full.readable.json", pair[0]),
        _write_readable(artifact_dir / "pred_full.readable.json", pair[1]),
    )
    for mode in MODES:
        project = ProjectSpec(
            project_id="bridgeport", gold=str(gold_path), predicted=str(pred_path),
            pdf_page_count=49, metadata=Metadata(
                prediction_run_id=run_id, gold_dataset_version=GOLD_SHA256,
                model=record["model"], prompt_version=record["prompt_version"],
                schema_version=record["schema_version"],
                notes=f"Retrospective offline evaluation; canonical rule {RULES_VERSION}. "
                      "Predictions came only from the verified published raw document.",
            ),
        )
        run, metrics, entities, fields = evaluate([project], matching_mode=mode)
        if run["projects"][0]["semantic_status"] != "complete":
            raise ValueError(f"incomplete_full_document_evaluation:{mode}")
        filtered, discrepancies = _audit(output, mode, run, metrics, entities, fields, *pair,
                                         link_paths)
        scores[mode] = (metrics, filtered, discrepancies)
    reports = _run_reports(active)
    usage = successful_calls(reports)
    assignment = assignment_metrics(*pair)
    provenance = {
        "raw_gold_sha256": sha256(raw_gold), "raw_prediction_sha256": sha256(raw_pred),
        "canonical_gold": artifact_info(gold), "canonical_prediction": artifact_info(pred),
        "readable_gold_sha256": sha256(link_paths[0].read_bytes()),
        "readable_prediction_sha256": sha256(link_paths[1].read_bytes()),
        "rules_version": RULES_VERSION, "run_id": run_id, "extraction_id": active.id,
        "stage_path": record["stage_path"], "published": True,
        "schema_version": record["schema_version"], "prompt_version": record["prompt_version"],
        "prompt_template_sha256": record["prompt_template_sha256"],
        "batch_size": record["batch_size"], "batch_policy_version": record.get("batch_size_policy_version"),
        "batch_manifest_sha256": record["batch_manifest_sha256"],
        "usage": usage, "assignments": assignment,
        "attempts": [{"run_id": report["run_id"], "status": report["status"],
                      "wall_seconds": report["wall_seconds"],
                      "batches": [{"refs": b["refs"], "status": b["status"],
                                   "error_code": b["error_code"], "reused_from": b["reused_from"],
                                   "usage": b["usage"], "provider_seconds": b["elapsed_seconds"]}
                                  for b in report["batches"]]} for report in reports],
    }
    (output / "inputs.json").write_bytes(format_json(provenance))
    lines = [
        "# Full Bridgeport 90-set retrospective evaluation", "",
        "This evaluates only the **hash-verified successfully published** document. Neither gold nor "
        "canonical JSON was part of the extraction prompt. Scoring is deterministic and offline; "
        "`source.raw_text` is omitted only from the supplemental business-field score, never from "
        "entity matching or original audits. Both gold and prediction use the same versioned "
        f"group-ID normalization ({RULES_VERSION}).", "",
        f"- Published raw artifact: `{record['stage_path']}`; SHA-256 `{provenance['raw_prediction_sha256']}`.",
        f"- Gold SHA-256 `{GOLD_SHA256}`; canonical gold/prediction SHA-256 "
        f"`{gold.audit['canonical_sha256']}` / `{pred.audit['canonical_sha256']}`.",
        f"- Group IDs changed: gold {len(gold.audit['transformations'])}, "
        f"prediction {len(pred.audit['transformations'])}. No collisions.", "",
        "## Quality", "",
    ]
    table(lines, ("Matcher", "Sets F1", "Openings F1", "Groups F1", "Lines F1",
                  "All fields strict", "Excluding source.raw_text", "Business E2E recall"),
          ((mode, *(percent(selected_metric(metrics, "entities", kind)["f1"])
                    for kind in ("hardware_set", "opening", "opening_group", "component_line")),
            percent(selected_metric(metrics, "fields")["field_accuracy"]),
            percent(selected_metric(filtered, "fields")["field_accuracy"]),
            percent(selected_metric(filtered, "fields")["end_to_end_field_recall"]))
           for mode, (metrics, filtered, _) in scores.items()))
    lines += [
        "The `relationship_only` view requires each opening tag to match within its enclosing set; "
        "it does not change group IDs or canonicalization. "
        f"Opening tag detection F1 {percent(assignment['detection_f1'])}; "
        f"set assignment {assignment['correct_assignments']}/{assignment['assignment_assessed']} "
        f"({percent(assignment['assignment_accuracy'])}); correctly assigned recall "
        f"{percent(assignment['end_to_end_assigned_recall'])}.",
        f"Missing tags: `{assignment['missing_tags']}`; extra tags: `{assignment['unexpected_tags']}`; "
        f"cross-set moves: `{assignment['moved']}`; ambiguous tags: `{assignment['ambiguous_tags']}`.", "",
        "## Field discrepancies with physical PDF pages", "",
        "Every strict discrepancy has a page-linked row with **gold and predicted pages independently**, "
        "JSON pointers, readable-canonical JSON line links, set references and both values. "
        "`source.raw_text` rows remain available for spot checking but are marked "
        "`business_relevant: false`; a second report contains only business-field discrepancies.", "",
    ]
    for mode, (_, filtered, discrepancies) in scores.items():
        business = [row for row in discrepancies if row["business_relevant"]]
        by_field = Counter(row["field"] for row in business)
        lines += [
            f"- {mode}: {len(discrepancies)} strict discrepancy rows ({len(business)} business-field); "
            f"[all page-linked rows]({mode}/field_discrepancies.md); "
            f"[business rows]({mode}/business_field_discrepancies.md); "
            f"[JSONL]({mode}/field_discrepancies.jsonl); "
            f"[full evaluator report]({mode}/report.md).",
            f"- {mode} most frequent business fields: {by_field.most_common(10)}.",
        ]
    lines += ["", "## Fresh inference and recovery", ""]
    table(lines, ("Calls", "Input", "Cached input", "Output", "Reasoning output",
                  "Raw JSON bytes", "Validated JSON bytes", "Provider seconds", "Slowest seconds",
                  "Attempt wall seconds"),
          ((usage["calls"], *(usage["usage"][key] for key in (
              "input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")),
            usage["raw_json_bytes"], usage["validated_json_bytes"], usage["provider_seconds"],
            usage["slowest_batch_seconds"], " + ".join(map(str, usage["attempt_wall_seconds"]))),))
    for attempt in provenance["attempts"]:
        lines.append(f"- `{attempt['run_id']}`: {attempt['status']}; wall "
                     f"{attempt['wall_seconds']} seconds.")
        for batch in attempt["batches"]:
            lines.append(
                f"  - #{batch['refs'][0]}–{batch['refs'][-1]}: {batch['status']}; "
                f"provider {batch['provider_seconds']} seconds; "
                f"reuse origin `{batch['reused_from']}`; error `{batch['error_code']}`."
            )
    lines += [
        "", "Usage excludes reused calls; unknown token/cost fields remain null where the provider "
        "did not report them. This full-document quality check is retrospective, not a prompt input. "
        "Inspect the cited PDF pages before adjudicating possible gold disagreements.", "",
    ]
    report_path = output / "report.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    if sha256(GOLD.read_bytes()) != GOLD_SHA256 or sha256(
            checked(active.root, ARTIFACT, record["artifact_sha256"])) != provenance["raw_prediction_sha256"]:
        raise ValueError("evaluation_source_hash_changed")
    return report_path


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    args = parser.parse_args()
    print(generate(args.run_id))
