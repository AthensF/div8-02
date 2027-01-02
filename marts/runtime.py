"""Candidate audit and atomic two-table publication; never touches RAW_* tables."""

import json
import os
import subprocess
from contextlib import closing, contextmanager

from relationalisation.run_metadata import artifact_lock
from relationalisation.settings import (
    ROOT,
    connection,
    require_artifact_id,
    require_run_id,
    rows_as_dicts,
    save_json,
)

from .config import RAW, SCHEMA, current_revision
from .contract import verify_mart_schema
from .project import MartError, digest, project

DATABASE = "BOOTCAMP"
MART = f"{DATABASE}.{SCHEMA}"
WORK_ROOT = ROOT / ".div8" / "marts"
DIM_COLUMNS = (
    "component_id", "component_description", "manufacturer", "product_code",
    "product_specification", "size", "finish", "identity_status",
    "identity_scope_artifact_id", "identity_rule_version",
)
FACT_COLUMNS = (
    "artifact_id", "component_id", "unit_bucket", "quantity_unit",
    "takeoff_quantity", "quantity_status", "hardware_set_count", "component_line_count",
    "valid_contribution_count", "override_conflict_count", "quantity_reason",
    "source_relational_run_id", "artifact_sha256", "identity_rule_version",
    "quantity_rule_version", "config_revision_id", "config_revision_sha256",
)
MODELS = {"DIM_COMPONENTS": DIM_COLUMNS, "FCT_COMPONENT_SUMMARY": FACT_COLUMNS}
TESTS = {
    "test.div8.assert_mart_eligibility", "test.div8.assert_mart_identity",
    "test.div8.assert_mart_quantity", "test.div8.assert_mart_config",
}


@contextmanager
def session():
    with closing(connection()) as conn, closing(conn.cursor()) as cursor:
        yield cursor


def candidate(table, token):
    token = require_run_id(token)
    if table not in MODELS:
        raise MartError("invalid_mart_table")
    return f"{MART}.{table}__{token}"


def _rows(cursor, sql, params=()):
    cursor.execute(sql, params)
    return rows_as_dicts(cursor)


def input_snapshot(cursor, artifact_id, run_id, revision_id):
    """Recheck durable ownership and complete input before and after dbt."""
    require_artifact_id(artifact_id)
    require_run_id(run_id)
    verify_mart_schema(cursor)
    registry = _rows(
        cursor, f"""select a.artifact_id,a.artifact_sha256,a.artifact_kind,a.source_kind,
        a.parent_artifact_id,r.run_id,r.output_hw_set_rows,r.output_opening_rows,
        r.output_opening_group_rows,r.output_component_line_rows,
        r.input_hw_set_count,r.input_opening_count,r.input_opening_group_count,
        r.input_component_line_count
        from {RAW}.EXTRACTION_ARTIFACT_REGISTRY a
        join {RAW}.RELATIONALISATION_RUN r on r.artifact_id=a.artifact_id
          and r.artifact_sha256=a.artifact_sha256
        where a.artifact_id=%s and r.run_id=%s and r.status='succeeded'
          and r.finished_at is not null and a.canonical_derivation_id is not null
          and exists (
              select 1 from {RAW}.EXTRACTION_ARTIFACT_REGISTRY parent
              where parent.artifact_id=a.parent_artifact_id
                and parent.artifact_sha256=a.raw_artifact_sha256
                and parent.artifact_kind='raw'
                and parent.source_kind=a.source_kind)""",
        (artifact_id, run_id),
    )
    if (
        len(registry) != 1 or registry[0]["artifact_kind"] != "canonical"
        or registry[0]["source_kind"] != "document" or not registry[0]["parent_artifact_id"]
    ):
        raise MartError("ineligible_canonical_artifact")
    row = registry[0]
    if any(row[f"input_{entity}_count"] != row[f"output_{entity}_rows"]
           for entity in ("hw_set", "opening", "opening_group", "component_line")):
        raise MartError("input_count_mismatch")
    revision = current_revision(cursor, artifact_id)
    selected = revision["config_revision_id"] if revision else "NO_CONFIG"
    if revision_id != selected:
        raise MartError("stale_config_revision")
    data = {}
    for name, key in (
        ("RAW_HW_SETS", "hw_set"),
        ("RAW_OPENINGS", "opening"),
        ("RAW_OPENING_GROUPS", "opening_group"),
        ("RAW_COMPONENT_LINES", "component_line"),
    ):
        values = _rows(cursor, f"select * from {RAW}.{name} where artifact_id=%s", (artifact_id,))
        if len(values) != row[f"output_{key}_rows"] or any(
            item["run_id"] != run_id or item["artifact_sha256"] != row["artifact_sha256"]
            for item in values
        ):
            raise MartError("stale_published_rows")
        data[name] = values
    expected = project(
        artifact_id, run_id, row["artifact_sha256"],
        data["RAW_HW_SETS"], data["RAW_OPENINGS"], data["RAW_COMPONENT_LINES"], revision,
    )
    return row["artifact_sha256"], revision, expected


def _run_dbt(command, token, artifact_id, source_run_id, sha, revision):
    work = WORK_ROOT / require_run_id(token) / command
    work.mkdir(parents=True, mode=0o700, exist_ok=True)
    variables = {
        "mart_run_id": token,
        "mart_artifact_id": artifact_id,
        "mart_artifact_sha256": sha,
        "mart_source_run_id": source_run_id,
        "mart_config_revision_id": revision["config_revision_id"] if revision else "NO_CONFIG",
        "mart_config_sha256": revision["revision_sha256"] if revision else "NO_CONFIG",
    }
    variables_path = WORK_ROOT / require_run_id(token) / "dbt_vars.json"
    if command == "compile":
        save_json(variables_path, variables)
    elif not variables_path.is_file() or json.loads(variables_path.read_text()) != variables:
        raise MartError("mart_dbt_input_changed")
    cmd = [
        os.getenv("DIV8_DBT", "dbt"), command, "--project-dir", str(ROOT / "dbt"),
        "--profiles-dir", str(ROOT / "dbt"), "--target", "marts_dev",
        "--select", *(("path:tests/marts",) if command == "test" else
                       ("dim_components", "fct_component_summary")),
        "--vars", json.dumps(variables), "--target-path", str(work),
        "--log-path", str(work / "logs"),
    ]
    with (work / "output.log").open("w") as output:
        process = subprocess.run(cmd, cwd=ROOT, stdout=output, stderr=subprocess.STDOUT, check=False)
    if process.returncode:
        raise MartError(f"mart_dbt_{command}_failed")
    manifest = json.loads((work / "manifest.json").read_text())
    results = json.loads((work / "run_results.json").read_text())
    if manifest["metadata"]["invocation_id"] != results["metadata"]["invocation_id"]:
        raise MartError("stale_mart_dbt_results")
    expected = TESTS if command == "test" else {f"model.div8.{name.lower()}" for name in MODELS}
    if command != "compile":
        actual = results["results"]
        if len(actual) != len(expected) or {node["unique_id"] for node in actual} != expected or any(
            node["status"] not in ("success", "pass") for node in actual
        ):
            raise MartError("incomplete_mart_dbt_evidence")
    for name in MODELS:
        key = f"model.div8.{name.lower()}"
        model = manifest["nodes"].get(key, {})
        if model.get("relation_name") != candidate(name, token) or model.get("config", {}).get(
            "materialized"
        ) != "table" or model.get("config", {}).get("transient") is not True:
            raise MartError("mart_candidate_target_mismatch")


def read_tables(cursor, artifact_id, token=None):
    result = {}
    for name, columns in MODELS.items():
        relation = candidate(name, token) if token else f"{MART}.{name}"
        where, params = ("", ()) if token else (
            " where " + ("identity_scope_artifact_id" if name == "DIM_COMPONENTS" else "artifact_id")
            + "=%s", (artifact_id,),
        )
        rows = _rows(cursor, f"select {', '.join(columns)} from {relation}{where}", params)
        result[name] = sorted(rows, key=lambda row: (
            row["component_id"], row.get("unit_bucket", "")
        ))
    return result


def audit(cursor, artifact_id, token, expected):
    actual = read_tables(cursor, artifact_id, token)
    if any(
        digest(actual[name]) != digest(sorted(rows, key=lambda row: (
            row["component_id"], row.get("unit_bucket", "")
        )))
        for name, rows in zip(MODELS, expected, strict=True)
    ):
        raise MartError("mart_candidate_mismatch")
    return {name: digest(actual[name]) for name in MODELS}


def publish(cursor, artifact_id, token, digests, source_run_id=None, revision_id=None):
    state = WORK_ROOT / require_run_id(token) / "transaction.json"
    save_json(state, {"state": "pending", "row_digests": digests})
    try:
        cursor.execute("begin")
        if source_run_id is not None:
            input_snapshot(cursor, artifact_id, source_run_id, revision_id)
        if any(digest(rows) != digests[name]
               for name, rows in read_tables(cursor, artifact_id, token).items()):
            raise MartError("mart_candidate_changed_after_audit")
        cursor.execute(f"delete from {MART}.FCT_COMPONENT_SUMMARY where artifact_id=%s", (artifact_id,))
        cursor.execute(f"delete from {MART}.DIM_COMPONENTS where identity_scope_artifact_id=%s",
                       (artifact_id,))
        if source_run_id is not None:
            input_snapshot(cursor, artifact_id, source_run_id, revision_id)
        for name, columns in MODELS.items():
            column_list = ", ".join(columns)
            cursor.execute(
                f"insert into {MART}.{name} ({column_list}) "
                f"select {column_list} from {candidate(name, token)}",
            )
        if any(digest(rows) != digests[name]
               for name, rows in read_tables(cursor, artifact_id).items()):
            raise MartError("mart_publication_mismatch")
    except Exception:
        cursor.execute("rollback")
        save_json(state, {"state": "rolled_back"})
        raise
    cursor.execute("commit")
    save_json(state, {"state": "committed", "row_digests": digests})


def build(cursor, artifact_id, source_run_id, revision_id, token):
    """Entire mart candidate/audit/publish workflow. The CLI gates all writes."""
    with artifact_lock(artifact_id):
        sha, revision, expected = input_snapshot(cursor, artifact_id, source_run_id, revision_id)
        state = WORK_ROOT / require_run_id(token) / "transaction.json"
        expected_digests = {
            name: digest(sorted(projected, key=lambda row: (
                row["component_id"], row.get("unit_bucket", "")
            )))
            for name, projected in zip(MODELS, expected, strict=True)
        }
        actual_digests = {
            name: digest(rows) for name, rows in read_tables(cursor, artifact_id).items()
        }
        pending = json.loads(state.read_text()) if state.exists() else None
        if actual_digests == expected_digests:
            if pending and pending["state"] == "pending":
                if pending.get("row_digests") != expected_digests:
                    raise MartError("mart_commit_reconciliation_required")
                save_json(state, {"state": "committed", "row_digests": actual_digests})
            return "already_published"
        if pending and pending["state"] == "pending":
            raise MartError("mart_commit_reconciliation_required")
        for command in ("compile", "run", "test"):
            _run_dbt(command, token, artifact_id, source_run_id, sha, revision)
        digests = audit(cursor, artifact_id, token, expected)
        current_sha, current_revision_value, current_expected = input_snapshot(
            cursor, artifact_id, source_run_id, revision_id
        )
        if (sha != current_sha or
            (revision or {}).get("revision_sha256") != (current_revision_value or {}).get("revision_sha256") or
            any(digest(a) != digest(b) for a, b in zip(expected, current_expected, strict=True))):
            raise MartError("mart_input_changed_after_audit")
        audit(cursor, artifact_id, token, current_expected)
        publish(cursor, artifact_id, token, digests, source_run_id, revision_id)
        return "published"
