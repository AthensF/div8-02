"""Run comparisons and write the four audit datasets and Markdown report."""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated

from pydantic import Field

from .comparison import compare_attributes, entity_result
from .inputs import load_input
from .matching import MATCHING_MODES, component_parent_candidates, match_entities
from .metrics import calculate_metrics, quantity_metrics
from .normalization import STRICT, Profile, stable_json
from .report import generate_report
from .schemas import Contract, Identifier

EVALUATOR_VERSION = "1.0.0"
SCHEMA_VERSION = "1.0.0"
MATCHING_DIAGNOSTIC_VERSION = "1.0.0"
OUTPUT_FILES = (
    "eval_runs.json", "eval_metrics.jsonl", "eval_entity_results.jsonl",
    "eval_field_results.jsonl", "report.md",
)


class Metadata(Contract):
    prediction_run_id: str | None = None
    gold_dataset_version: str | None = None
    model: str | None = None
    prompt_version: str | None = None
    schema_version: str | None = None
    notes: str | None = None


class ProjectSpec(Contract):
    project_id: Identifier
    gold: str
    predicted: str
    pdf_page_count: Annotated[int, Field(gt=0)] | None = None
    metadata: Metadata = Field(default_factory=Metadata)


class Manifest(Contract):
    projects: Annotated[list[ProjectSpec], Field(min_length=1)]


def evaluate(projects, profile=None, matching_mode="baseline"):
    if matching_mode not in MATCHING_MODES:
        raise ValueError(f"unknown_matching_mode: {matching_mode}")
    profile = Profile() if profile is None else profile
    ids = [project.project_id for project in projects]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("Supply one or more projects with unique project IDs.")

    inputs = []
    project_states = {}
    project_info = []
    for project in sorted(projects, key=lambda item: item.project_id):
        gold = load_input(project.gold, project.pdf_page_count)
        pred = load_input(project.predicted, project.pdf_page_count)
        inputs.append((project.project_id, gold, pred))
        gold_info = gold.summary()
        pred_info = pred.summary()
        status = "complete"
        if not gold_info["contract_valid"] or not pred_info["contract_valid"]:
            status = "partial"
        if not gold.catalog.available or not pred.catalog.available:
            status = "unavailable"
        project_states[project.project_id] = (gold.catalog.available, pred.catalog.available, status)
        project_info.append({
            "project_id": project.project_id,
            "semantic_status": status,
            "gold": gold_info,
            "predicted": pred_info,
            "pdf_page_count": project.pdf_page_count,
            "metadata": project.metadata.model_dump(),
        })

    identity = {
        "evaluator_version": EVALUATOR_VERSION,
        "contract_schema_version": SCHEMA_VERSION,
        "normalization": profile.as_dict(),
        "projects": [{
            "project_id": item["project_id"],
            "gold": item["gold"]["sha256"] or item["gold"]["path"],
            "predicted": item["predicted"]["sha256"] or item["predicted"]["path"],
            "pdf_page_count": item["pdf_page_count"],
            "metadata": item["metadata"],
        } for item in project_info],
    }
    if matching_mode != "baseline":
        identity["matching_mode"] = matching_mode
        identity["matching_diagnostic_version"] = MATCHING_DIAGNOSTIC_VERSION
    run_id = "v1-" + hashlib.sha256(stable_json(identity).encode()).hexdigest()[:20]
    run = {
        "eval_run_id": run_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "evaluator_version": EVALUATOR_VERSION,
        "contract_schema_version": SCHEMA_VERSION,
        "normalization": profile.as_dict(),
        "projects": project_info,
    }
    if matching_mode != "baseline":
        run["matching_mode"] = matching_mode
        run["matching_diagnostic_version"] = MATCHING_DIAGNOSTIC_VERSION

    entities = []
    fields = []
    quantities = []
    for project_id, gold, pred in inputs:
        project_context = {"eval_run_id": run_id, "project_id": project_id}
        quantities.extend(quantity_metrics(
            gold.catalog, pred.catalog, {**project_context, "mode": None, "aggregation": "project_micro"},
            project_states[project_id][2],
        ))
        for mode, active_profile in (("strict", STRICT), ("normalized", profile)):
            context = {**project_context, "mode": mode}
            matches = match_entities(gold.catalog, pred.catalog, active_profile, matching_mode)
            parent_candidates = component_parent_candidates(matches, active_profile)
            for index, match in enumerate(matches, 1):
                result_id = f"{project_id}/{mode}/{index}"
                result = entity_result(match, context, result_id)
                if candidate := parent_candidates.get(match.gold or match.predicted):
                    result["possible_parent_mismatch"] = {
                        "other_path": candidate.path, "other_parent_id": candidate.parent_ref,
                        "evidence": "unique_source_text_and_pages",
                    }
                entities.append(result)
                fields.extend(compare_attributes(
                    match, gold.catalog, pred.catalog, active_profile, context, result_id,
                ))

    metrics = list(calculate_metrics(entities, fields, project_states, run_id)) + quantities
    return run, metrics, entities, fields


def write_results(output, run, metrics, entities, fields):
    directory = Path(output)
    directory.mkdir(parents=True, exist_ok=True)
    input_paths = {
        Path(project[side]["path"]).resolve()
        for project in run["projects"]
        for side in ("gold", "predicted")
    }
    for name in OUTPUT_FILES:
        if (directory / name).resolve() in input_paths:
            raise ValueError(f"Output {name} would replace an evaluation input.")
    with TemporaryDirectory(prefix=".staging-", dir=directory) as staged:
        staging = Path(staged)
        (staging / "eval_runs.json").write_text(
            json.dumps([run], ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8",
        )
        for filename, rows in zip(OUTPUT_FILES[1:4], (metrics, entities, fields)):
            with (staging / filename).open("w", encoding="utf-8") as stream:
                for row in rows:
                    stream.write(stable_json(row) + "\n")
        (staging / "report.md").write_text(
            generate_report(run, metrics, entities, fields, directory), encoding="utf-8"
        )
        for name in OUTPUT_FILES:
            (staging / name).replace(directory / name)
