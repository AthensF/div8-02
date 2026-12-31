"""Scope each dbt invocation to a single candidate graph and verify its artifacts."""

import json
import os
import subprocess
import uuid
from pathlib import Path

from .generate_dbt_tests import generate, verify_generated
from .settings import (
    DATABASE,
    ENTITY_TO_CANDIDATE,
    PUBLISHED_SCHEMA,
    ROOT,
    WORK_ROOT,
    RelationalisationError,
    candidate_relation,
    require_artifact_id,
    require_run_id,
    require_sha256,
    require_stage_path,
    save_json,
    scratch_table,
)

MODEL_SELECTION = tuple(ENTITY_TO_CANDIDATE.values())


def run_workspace(run_id):
    return WORK_ROOT / require_run_id(run_id)


def variables(row, run_id):
    return {
        "rel_run_id": require_run_id(run_id),
        "rel_artifact_id": require_artifact_id(row["artifact_id"]),
        "rel_artifact_sha256": require_sha256(row["artifact_sha256"]),
        "rel_stage_path": require_stage_path(row["stage_path"]),
        "rel_database": DATABASE,
        "rel_published_schema": PUBLISHED_SCHEMA,
    }


def relations(run_id):
    return {
        table: scratch_table(candidate_relation(model, run_id))
        for table, model in ENTITY_TO_CANDIDATE.items()
    }


def validate_results(command, run_id, manifest, results):
    nodes = manifest["nodes"]
    models = {f"model.div8.{model}": relations(run_id)[table] for table, model in ENTITY_TO_CANDIDATE.items()}
    tests = {f"test.div8.{Path(name).stem}" for name in generate()}
    actual = {key for key in nodes if key.startswith("test.div8.assert_candidate_")}
    if not tests or actual != tests:
        raise RelationalisationError("audit_test_inventory_mismatch")
    for key, relation in models.items():
        node = nodes.get(key, {})
        config = node.get("config", {})
        if (
            node.get("relation_name") != relation
            or config.get("materialized") != "table"
            or config.get("transient") is not True
            or "relationalisation" not in config.get("tags", [])
        ):
            raise RelationalisationError("unexpected_candidate_relation")
    invocation = manifest["metadata"]["invocation_id"]
    if not invocation or results["metadata"]["invocation_id"] != invocation:
        raise RelationalisationError("stale_dbt_manifest")
    if command != "compile":
        expected = tests if command == "test" else set(models)
        entries = results.get("results", [])
        failed = [
            e
            for e in entries
            if e["status"] not in ("success", "pass")
            and not (
                e["unique_id"] == "test.div8.assert_candidate_source_diagnostics" and e["status"] == "warn"
            )
        ]
        if len(entries) != len(expected) or {e["unique_id"] for e in entries} != expected or failed:
            raise RelationalisationError(f"dbt_{command}_incomplete")
    return invocation


def evidence(run_id, command):
    folder = run_workspace(run_id)
    token = json.loads((folder / f"{command}.json").read_text())["attempt"]
    attempt = folder / command / require_run_id(token)
    manifest = json.loads((attempt / "manifest.json").read_text())
    results = json.loads((attempt / "run_results.json").read_text())
    return validate_results(command, run_id, manifest, results)


def invoke(command, row, run_id):
    verify_generated()
    workspace = run_workspace(run_id)
    args = variables(row, run_id)
    if command == "compile":
        save_json(workspace / "dbt_vars.json", args)
    if args != json.loads((workspace / "dbt_vars.json").read_text()):
        raise RelationalisationError("dbt_input_changed")
    if command in ("run", "test"):
        save_json(workspace / "audit_receipt.json", {"invalidated": True})
    # Never reuse dbt's run_results file, even on a retry of the same task.
    token = uuid.uuid4().hex.upper()
    folder = workspace / command / token
    folder.mkdir(parents=True, mode=0o700)
    select = ["path:tests/relationalisation"] if command == "test" else MODEL_SELECTION
    cmd = [
        os.getenv("DIV8_DBT", "dbt"),
        command,
        "--select",
        *select,
        "--project-dir",
        str(ROOT / "dbt"),
        "--profiles-dir",
        str(ROOT / "dbt"),
        "--target",
        "rel_dev",
        "--vars",
        json.dumps(args),
        "--target-path",
        str(folder),
        "--log-path",
        str(folder / "logs"),
    ]
    with (folder / "output.log").open("w") as output:
        result = subprocess.run(cmd, cwd=ROOT, stdout=output, stderr=subprocess.STDOUT, check=False)
    if result.returncode:
        raise RelationalisationError(f"dbt_{command}_failed:{folder}/output.log")
    save_json(workspace / f"{command}.json", {"attempt": token})
    return evidence(run_id, command)
