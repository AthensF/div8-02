"""Relationalisation run lifecycle: admission, locking and metadata DML.

The durable RELATIONALISATION_RUN row spans the whole run; the OS file lock
only serializes admission and publication on this single host. Statuses:
running -> succeeded | failed. Unknown counts stay null, never zero.
"""

import fcntl
import hashlib
import re
import subprocess
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime

from .settings import (
    LOCK_ROOT,
    RELATIONAL_SCHEMA_VERSION,
    ROOT,
    RelationalisationError,
    published_table,
    require_artifact_id,
    require_run_id,
    require_sha256,
    rows_as_dicts,
)

ERROR_CODE = re.compile(r"[a-z0-9_.:-]{1,200}")
STATUSES = ("running", "succeeded", "failed")
OUTPUT_COLUMNS = (
    "output_hw_set_rows",
    "output_opening_rows",
    "output_opening_group_rows",
    "output_component_line_rows",
)


def git_sha():
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, timeout=10).strip()


def new_cli_run_id():
    return uuid.uuid4().hex.upper()


def airflow_run_token(environment, dag_id, dag_run_id):
    """Stable UUID5 so retried tasks of one DAG run share one run identity."""
    return uuid.uuid5(
        uuid.NAMESPACE_URL, f"div8-relationalisation:{environment}:{dag_id}:{dag_run_id}"
    ).hex.upper()


@contextmanager
def artifact_lock(artifact_id, *, scope="artifact"):
    """OS-level admission/publication lock for one artifact on this host."""
    require_artifact_id(artifact_id)
    LOCK_ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    key = hashlib.sha256(f"{scope}:{artifact_id}".encode()).hexdigest()
    handle = (LOCK_ROOT / f"{key}.lock").open("a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(handle, fcntl.LOCK_UN)
        handle.close()


def get_run(cursor, run_id):
    cursor.execute(
        f"select * from {published_table('RELATIONALISATION_RUN')} where run_id = %s",
        (require_run_id(run_id),),
    )
    rows = rows_as_dicts(cursor)
    if len(rows) > 1:
        raise RelationalisationError("run_id_not_unique")
    return rows[0] if rows else None


def runs_for_artifact(cursor, artifact_id):
    cursor.execute(
        f"select * from {published_table('RELATIONALISATION_RUN')} where artifact_id = %s order by started_at",
        (require_artifact_id(artifact_id),),
    )
    return rows_as_dicts(cursor)


def reserve_run(
    cursor, run_id, artifact_id, artifact_sha256, runner, extraction_schema_version, input_counts=None
):
    """Insert a running attempt exactly once; idempotent for the same identity."""
    run_id = require_run_id(run_id)
    require_artifact_id(artifact_id)
    require_sha256(artifact_sha256)
    existing = get_run(cursor, run_id)
    if existing is not None:
        if existing["artifact_id"] != artifact_id or existing["artifact_sha256"] != artifact_sha256:
            raise RelationalisationError("run_id_identity_conflict")
        return existing
    busy = bool(admission_decision(cursor, artifact_id))
    columns = (
        "run_id",
        "artifact_id",
        "artifact_sha256",
        "relational_schema_version",
        "extraction_schema_version",
        "git_sha",
        "runner",
        "status",
        "input_hw_set_count",
        "input_opening_count",
        "input_opening_group_count",
        "input_component_line_count",
        "started_at",
        "finished_at",
        "error_code",
    )
    counts = input_counts or {}
    values = (
        run_id,
        artifact_id,
        artifact_sha256,
        RELATIONAL_SCHEMA_VERSION,
        extraction_schema_version,
        git_sha(),
        runner,
        "failed" if busy else "running",
        counts.get("input_hw_set_count"),
        counts.get("input_opening_count"),
        counts.get("input_opening_group_count"),
        counts.get("input_component_line_count"),
        datetime.now(UTC),
        datetime.now(UTC) if busy else None,
        "artifact_busy" if busy else None,
    )
    placeholders = ", ".join(["%s"] * len(columns))
    cursor.execute(
        f"insert into {published_table('RELATIONALISATION_RUN')} ({', '.join(columns)}) values ({placeholders})",
        values,
    )
    if cursor.rowcount != 1:
        raise RelationalisationError("run_reservation_failed")
    return get_run(cursor, run_id)


def record_input_counts(cursor, run_id, counts):
    expected = {
        "input_hw_set_count",
        "input_opening_count",
        "input_opening_group_count",
        "input_component_line_count",
    }
    if set(counts) != expected or any(not isinstance(v, int) or v < 0 for v in counts.values()):
        raise RelationalisationError("invalid_input_counts")
    assignments = ", ".join(f"{key} = %s" for key in sorted(expected))
    cursor.execute(
        f"update {published_table('RELATIONALISATION_RUN')} set {assignments} "
        f"where run_id = %s and status = 'running'",
        tuple(counts[key] for key in sorted(expected)) + (require_run_id(run_id),),
    )
    if cursor.rowcount != 1:
        raise RelationalisationError("run_input_counts_not_recorded")


def record_dbt_invocation(cursor, run_id, invocation_id):
    if not invocation_id or not isinstance(invocation_id, str) or len(invocation_id) > 200:
        raise RelationalisationError("invalid_dbt_invocation_id")
    cursor.execute(
        f"update {published_table('RELATIONALISATION_RUN')} set dbt_invocation_id = %s "
        f"where run_id = %s and status = 'running'",
        (invocation_id, require_run_id(run_id)),
    )
    if cursor.rowcount != 1:
        raise RelationalisationError("run_invocation_not_recorded")


def mark_failed(cursor, run_id, error_code):
    """Record failure in a separate transaction; never touches published rows."""
    require_run_id(run_id)
    if not ERROR_CODE.fullmatch(str(error_code)):
        error_code = "unspecified_failure"
    cursor.execute(
        f"update {published_table('RELATIONALISATION_RUN')} set status = 'failed', error_code = %s, "
        f"finished_at = current_timestamp() where run_id = %s and status = 'running'",
        (str(error_code)[:200], run_id),
    )
    return cursor.rowcount


def require_running_owner(cursor, run_id, artifact_id, artifact_sha256):
    """Publication precondition: exactly one running row with this exact identity."""
    run = get_run(cursor, run_id)
    if run is None:
        raise RelationalisationError("run_not_found")
    if run["status"] != "running":
        raise RelationalisationError(f"run_not_running:{run['status']}")
    if run["artifact_id"] != artifact_id or run["artifact_sha256"] != artifact_sha256:
        raise RelationalisationError("run_identity_mismatch")
    if len(admission_decision(cursor, artifact_id)) != 1:
        raise RelationalisationError("ambiguous_running_attempt")
    if run["git_sha"] != git_sha() or run["relational_schema_version"] != RELATIONAL_SCHEMA_VERSION:
        raise RelationalisationError("run_version_changed")
    return run


def admission_decision(cursor, artifact_id):
    """Inspect durable state for the artifact: block concurrent foreign attempts."""
    active = [run for run in runs_for_artifact(cursor, artifact_id) if run["status"] == "running"]
    return active
