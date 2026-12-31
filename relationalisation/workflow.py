"""Shared phase boundary for the standalone CLI and Airflow workers."""

import json
from contextlib import closing, contextmanager

from . import artifact_loader, dbt_runner, run_metadata
from .audit import audit_candidates, read_rows
from .cleanup import build_candidates
from .contract import verify_schema
from .project import tables_digest
from .publish import publish
from .settings import (
    RelationalisationError,
    connection,
    require_artifact_id,
    require_run_id,
    save_json,
)

PHASES = ("resolve", "start", "verify", "prepare-dbt", "write-candidates", "audit", "publish", "finalise")


@contextmanager
def session(purpose="PUBLISH"):
    with closing(connection(purpose)) as conn, closing(conn.cursor()) as cursor:
        yield cursor


def perform(cursor, phase, row, run):
    token = run["run_id"]
    if phase == "verify":
        verified = artifact_loader.load_and_verify(cursor, row)
        run_metadata.record_input_counts(cursor, token, verified.counts)
        return verified.counts
    if phase == "prepare-dbt":
        verify_schema(cursor)
        return dbt_runner.invoke("compile", row, token)
    if phase == "write-candidates":
        dbt_runner.evidence(token, "compile")
        invocation = build_candidates(cursor, token, lambda: dbt_runner.invoke("run", row, token))
        run_metadata.record_dbt_invocation(cursor, token, invocation)
        return invocation
    if phase == "audit":
        dbt_runner.invoke("test", row, token)
        return audit_candidates(cursor, row, run)["row_counts"]
    if phase == "publish":
        return publish(cursor, row, token)
    raise RelationalisationError("unknown_phase")


def pending(run_id):
    path = dbt_runner.run_workspace(run_id) / "transaction.json"
    return path.is_file() and json.loads(path.read_text())["state"] == "pending"


def recover(cursor, run_id):
    folder = dbt_runner.run_workspace(run_id)
    receipt = json.loads((folder / "audit_receipt.json").read_text())
    rows = read_rows(cursor, run_id, receipt["artifact_id"])
    if tables_digest(rows) != receipt["row_digests"]:
        raise RelationalisationError("commit_reconciliation_required")
    path = folder / "transaction.json"
    save_json(path, dict(json.loads(path.read_text()), state="committed"))


def phase(phase_name, artifact_id, run_id, runner="cli"):
    artifact_id, run_id = require_artifact_id(artifact_id), require_run_id(run_id)
    if phase_name == "resolve":
        with session() as cursor:
            return artifact_loader.resolve_artifact(cursor, artifact_id)["artifact_sha256"]
    # A caller supplying an existing token must not reserve it for a second
    # artifact while another local worker is admitting the original request.
    with run_metadata.artifact_lock(run_id, scope="run"), run_metadata.artifact_lock(artifact_id):
        with session() as cursor:
            if phase_name == "start":
                row = artifact_loader.resolve_artifact(cursor, artifact_id)
                run = run_metadata.reserve_run(
                    cursor,
                    run_id,
                    artifact_id,
                    row["artifact_sha256"],
                    runner,
                    row["extraction_schema_version"],
                )
            else:
                run = run_metadata.get_run(cursor, run_id)
            if not run or run["artifact_id"] != artifact_id:
                raise RelationalisationError("run_identity_mismatch")
            if run["status"] == "succeeded":
                if pending(run_id):
                    recover(cursor, run_id)
                return "succeeded"
            if run["status"] != "running":
                raise RelationalisationError(run["error_code"] or "run_failed")
            if pending(run_id):
                raise RelationalisationError("commit_reconciliation_required")
            if phase_name == "start":
                return "running"
            if phase_name == "finalise":
                run_metadata.mark_failed(cursor, run_id, "interrupted_before_publication")
                raise RelationalisationError("not_published")

        try:
            with session() as cursor:
                row = artifact_loader.resolve_artifact(cursor, artifact_id)
                run = run_metadata.require_running_owner(cursor, run_id, artifact_id, row["artifact_sha256"])
                return perform(cursor, phase_name, row, run)
        except Exception as exc:
            # Never mark an uncertain commit as failed. Query from a fresh
            # autocommit session after the publication connection has closed.
            with session() as cursor:
                if pending(run_id):
                    if run_metadata.get_run(cursor, run_id)["status"] == "succeeded":
                        recover(cursor, run_id)
                        return "succeeded"
                else:
                    code = (
                        str(exc).split(":")[0]
                        if isinstance(exc, RelationalisationError)
                        else type(exc).__name__
                    )
                    run_metadata.mark_failed(cursor, run_id, f"{phase_name.replace('-', '_')}:{code.lower()}")
            raise
