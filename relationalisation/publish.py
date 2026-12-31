"""Transactional publication: four explicit MERGEs plus success update, one commit.

No DDL inside the transaction. Explicit target columns generated from the
authoritative DDL manifest. Match key is (artifact_id, source_json_path) —
never the previous run id. Any failure rolls everything back; the failed run
status is recorded in a separate transaction afterwards.
"""

from .audit import audit_candidates, read_rows
from .contract import load_contract
from .dbt_runner import run_workspace
from .project import tables_digest
from .run_metadata import require_running_owner
from .settings import (
    ENTITY_TABLES,
    ENTITY_TO_CANDIDATE,
    RelationalisationError,
    candidate_relation,
    published_table,
    require_run_id,
    save_json,
    scratch_table,
)

PUBLISH_ORDER = ENTITY_TABLES
OUTPUT_COLUMN = {
    "RAW_HW_SETS": "output_hw_set_rows",
    "RAW_OPENINGS": "output_opening_rows",
    "RAW_OPENING_GROUPS": "output_opening_group_rows",
    "RAW_COMPONENT_LINES": "output_component_line_rows",
}


def merge_statement(table, candidate_relation_name, artifact_id, run_id, artifact_sha256):
    """Explicit-column MERGE generated entirely from the DDL manifest."""
    contract = load_contract()[table]
    columns = contract.column_names
    if contract.primary_key != ("artifact_id", "source_json_path"):
        raise RelationalisationError("unexpected_primary_key_shape")
    non_key = [name for name in columns if name not in contract.primary_key]
    source_alias = "src"
    update_set = ",\n        ".join(f"{name} = {source_alias}.{name}" for name in non_key)
    insert_columns = ", ".join(columns)
    insert_values = ", ".join(f"{source_alias}.{name}" for name in columns)
    source_columns = ",\n            ".join(columns)
    return (
        f"""merge into {published_table(table)} as target
    using (
        select
            {source_columns}
        from {scratch_table(candidate_relation_name)}
        where artifact_id = %s and run_id = %s and artifact_sha256 = %s
    ) as {source_alias}
    on target.artifact_id = {source_alias}.artifact_id
       and target.source_json_path = {source_alias}.source_json_path
    when matched then update set
        {update_set}
    when not matched then insert ({insert_columns})
        values ({insert_values})""",
        (artifact_id, run_id, artifact_sha256),
    )


def publish(cursor, artifact_row, run_id):
    """Publish validated candidates for one run inside one Snowflake transaction.

    The caller passes an open connection whose session is NOT yet in a
    transaction. Returns the output counts on success. Raises after rollback
    on any failure; the caller records the failed run separately.
    """
    run_id = require_run_id(run_id)
    artifact_id = artifact_row["artifact_id"]
    artifact_sha256 = artifact_row["artifact_sha256"]

    run = require_running_owner(cursor, run_id, artifact_id, artifact_sha256)
    receipt = audit_candidates(cursor, artifact_row, run, promotion=True)
    return commit_projection(cursor, receipt)


def commit_projection(cursor, receipt):
    artifact_id, run_id, artifact_sha256 = (
        receipt[key] for key in ("artifact_id", "run_id", "artifact_sha256")
    )
    cursor.execute("alter session set error_on_nondeterministic_merge = true")
    query_ids = []
    state = run_workspace(run_id) / "transaction.json"
    save_json(state, {"state": "pending"})
    try:
        cursor.execute("begin")
        counts = {}
        for table in PUBLISH_ORDER:
            candidate_name = candidate_relation(ENTITY_TO_CANDIDATE[table], run_id)
            statement, params = merge_statement(table, candidate_name, artifact_id, run_id, artifact_sha256)
            cursor.execute(statement, params)
            query_ids.append(cursor.sfqid)
            counts[table] = receipt["row_counts"][table]

        # in-transaction verification: typed rows, lineage and digests for the
        # whole artifact (not merely this run's rows) must match the receipt
        rows = read_rows(cursor, run_id, artifact_id)
        if tables_digest(rows) != receipt["row_digests"] or any(len(rows[t]) != counts[t] for t in rows):
            raise RelationalisationError("published_projection_mismatch")

        assignments = ", ".join(f"{OUTPUT_COLUMN[table]} = %s" for table in PUBLISH_ORDER)
        cursor.execute(
            f"update {published_table('RELATIONALISATION_RUN')} set status = 'succeeded', "
            f"{assignments}, finished_at = current_timestamp(), error_code = null "
            f"where run_id = %s and artifact_id = %s and artifact_sha256 = %s and status = 'running'",
            tuple(counts[table] for table in PUBLISH_ORDER) + (run_id, artifact_id, artifact_sha256),
        )
        if cursor.rowcount != 1:
            raise RelationalisationError("run_success_update_not_exactly_one")
        query_ids.append(cursor.sfqid)
        save_json(state, {"state": "pending", "query_ids": query_ids})
    except Exception:
        cursor.execute("rollback")
        save_json(state, {"state": "rolled_back", "query_ids": query_ids})
        raise
    # A dropped acknowledgement does not prove rollback. Leave the durable
    # attempt untouched until a new session reads the committed status.
    cursor.execute("commit")
    save_json(state, {"state": "committed", "query_ids": query_ids})
    return {"output_counts": counts, "query_ids": query_ids}
