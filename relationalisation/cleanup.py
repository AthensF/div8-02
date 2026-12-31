"""Scratch-only retention, independent of publication. Dry run unless explicitly enabled."""

import json
import os
from datetime import UTC, datetime, timedelta

from .dbt_runner import relations, run_workspace
from .run_metadata import artifact_lock, get_run
from .settings import (
    DATABASE,
    SCRATCH_SCHEMA,
    RelationalisationError,
    published_table,
    role_for,
    rows_as_dicts,
    save_json,
    scratch_table,
)

RETENTION = {"succeeded": timedelta(hours=72), "failed": timedelta(days=7)}


def inventory(cursor, run_id):
    names = [relation.split(".")[-1] for relation in relations(run_id).values()]
    cursor.execute(
        f"""select table_name, table_owner, created, is_transient, table_type
        from {DATABASE}.information_schema.tables where table_schema=%s
        and table_name in (%s,%s,%s,%s)""",
        (SCRATCH_SCHEMA, *names),
    )
    objects = {}
    for row in rows_as_dicts(cursor):
        if (
            row["is_transient"] != "YES"
            or row["table_type"] != "BASE TABLE"
            or row["table_owner"] != role_for("DBT")
        ):
            raise RelationalisationError("scratch_object_conflict")
        objects[row["table_name"]] = [row["table_owner"], row["created"].astimezone(UTC).isoformat()]
    return objects


def build_candidates(cursor, run_id, build):
    path = run_workspace(run_id) / "scratch.json"
    previous = json.loads(path.read_text()) if path.exists() else {}
    if inventory(cursor, run_id) != previous:
        raise RelationalisationError("candidate_name_collision")
    try:
        result = build()
    finally:
        objects = inventory(cursor, run_id)
        save_json(path, objects)
    if len(objects) != 4:
        raise RelationalisationError("candidate_inventory_incomplete")
    return result


def expired(run, now):
    return (
        run
        and run["status"] in RETENTION
        and run["finished_at"] is not None
        and now - run["finished_at"] >= RETENTION[run["status"]]
    )


def cleanup(cursor, execute=False):
    if execute and os.getenv("DIV8_CLEANUP_APPROVED") != "yes":
        raise RelationalisationError("cleanup_not_enabled")
    cursor.execute(f"""select distinct run_id from {published_table("RELATIONALISATION_RUN")}
        where status in ('succeeded','failed') and finished_at is not null""")
    results = []
    for (run_id,) in cursor.fetchall():
        folder = run_workspace(run_id)
        path = folder / "scratch.json"
        if not path.is_file() or (folder / "PIN").exists():
            continue
        run = get_run(cursor, run_id)
        if not expired(run, datetime.now(UTC)):
            continue
        with artifact_lock(run["artifact_id"]):
            current = get_run(cursor, run_id)
            state = folder / "transaction.json"
            if (
                not expired(current, datetime.now(UTC))
                or current != run
                or (state.is_file() and json.loads(state.read_text())["state"] == "pending")
            ):
                continue
            expected = json.loads(path.read_text())
            for name, identity in inventory(cursor, run_id).items():
                if expected.get(name) != identity or (folder / "PIN").exists():
                    continue
                if execute:
                    cursor.execute(f"drop table {scratch_table(name)}")
                results.append({"name": name, "dropped": execute})
    return results
