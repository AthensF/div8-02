"""Opt-in shared sandbox drill. Never imported by offline unittest discovery."""

import argparse
import json
import os
import shutil
import tempfile
from contextlib import contextmanager, nullcontext
from pathlib import Path
from unittest.mock import patch

from relationalisation import dbt_runner, publish, run_metadata, workflow
from relationalisation.audit import read_rows
from relationalisation.project import tables_digest
from relationalisation.settings import ROOT, WORK_ROOT

GOLD = "fixture_gold_bridgeport_v1"


def snapshot():
    with workflow.session() as cursor:
        return read_rows(cursor, None, GOLD)


@contextmanager
def dbt_fault(fault):
    # Never alter the real project, its profile, or the registered fixture.
    with tempfile.TemporaryDirectory(dir=WORK_ROOT) as temp:
        project = Path(temp) / "dbt"
        project.mkdir()
        for folder in ("models", "tests", "macros"):
            shutil.copytree(ROOT / "dbt" / folder, project / folder)
        shutil.copyfile(ROOT / "dbt/dbt_project.yml", project / "dbt_project.yml")
        shutil.copyfile(ROOT / "dbt/profiles.example.yml", project / "profiles.yml")
        if fault == "fourth_model":
            # Explicit edges make component lines the last node only in this drill.
            model = project / "models/raw/candidate_component_lines.sql"
            deps = "".join(
                "-- depends_on: {{ ref('" + name + "') }}\n" for name in dbt_runner.MODEL_SELECTION[:3]
            )
            model.write_text(deps + model.read_text() + " where to_number(s.artifact_id) = 0\n")
        else:
            check = project / "tests/relationalisation/assert_candidate_component_lines_cardinality.sql"
            check.write_text("select 1 from {{ ref('candidate_component_lines') }} limit 1\n")
        with patch.object(dbt_runner, "ROOT", Path(temp)):
            yield


def exercise(fault, baseline):
    token = run_metadata.new_cli_run_id()
    expected = {"fourth_model": "write-candidates", "audit": "audit", "fourth_merge": "publish"}[fault]
    original = publish.merge_statement

    def bad_merge(table, *args):
        sql, params = original(table, *args)
        if table == "RAW_COMPONENT_LINES":
            sql = sql.replace("run_id = src.run_id", "run_id = null")
        return sql, params

    for phase in workflow.PHASES:
        inject = nullcontext()
        if phase == expected:
            inject = (
                patch.object(publish, "merge_statement", bad_merge)
                if fault == "fourth_merge"
                else dbt_fault(fault)
            )
        try:
            with inject:
                workflow.phase(phase, GOLD, token)
        except Exception:
            if phase != expected:
                raise
            break
        if phase == expected:
            raise AssertionError(f"Expected fault did not occur: {fault}")
    folder = dbt_runner.run_workspace(token)
    with workflow.session() as cursor:
        run = run_metadata.get_run(cursor, token)
    if run["status"] != "failed" or snapshot() != baseline:
        raise AssertionError("Failure status or published rows incorrect")
    state = folder / "transaction.json"
    if fault == "fourth_merge":
        tx = json.loads(state.read_text())
        if tx["state"] != "rolled_back" or len(tx["query_ids"]) != 3:
            raise AssertionError("Expected three successful writes then rollback")
    else:
        if state.exists():
            raise AssertionError("Publication attempted after dbt failure")
        results = list((folder / ("run" if fault == "fourth_model" else "test")).glob("*/run_results.json"))
        entries = json.loads(results[0].read_text())["results"]
        if fault == "fourth_model":
            if sum(e["status"] == "success" for e in entries) != 3 or len(entries) != 4:
                raise AssertionError("Expected three successful dbt models")
        elif not any(
            e["status"] == "fail" and "component_lines_cardinality" in e["unique_id"] for e in entries
        ):
            raise AssertionError("Expected the injected dbt test to fail")
    print(fault, token, run["error_code"], "all four tables unchanged")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approved-gold-sandbox", required=True, action="store_true")
    parser.parse_args()
    os.umask(0o077)
    baseline = snapshot()
    if [len(rows) for rows in baseline.values()] != [90, 426, 26, 731]:
        raise SystemExit("Publish and inspect the gold baseline first")
    print("Baseline", tables_digest(baseline))
    for scenario in ("fourth_model", "audit", "fourth_merge"):
        exercise(scenario, baseline)
