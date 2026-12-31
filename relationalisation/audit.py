"""Reconcile all rows with the verified input; never trust a boolean audit flag."""

import json
from decimal import Decimal

from .artifact_loader import load_and_verify
from .contract import contract_digest, load_contract, verify_schema
from .dbt_runner import evidence, relations, run_workspace
from .generate_dbt_tests import INPUT_COUNT_COLUMN, ORDINAL_COLUMN, verify_generated
from .project import (
    compare_row_sets,
    documents_equal,
    project_document,
    reconstruct_document,
    tables_digest,
)
from .settings import (
    ENTITY_TABLES,
    RelationalisationError,
    published_table,
    rows_as_dicts,
    save_json,
)


def read_rows(cursor, run_id, artifact_id=None):
    """Read entire candidates or the whole published artifact, including stale keys."""
    tables = load_contract()
    output = {}
    for name in ENTITY_TABLES:
        spec = tables[name]
        columns = ", ".join(spec.column_names)
        if artifact_id is None:
            cursor.execute(f"select {columns} from {relations(run_id)[name]}")
        else:
            cursor.execute(
                f"select {columns} from {published_table(name)} where artifact_id=%s", (artifact_id,)
            )
        rows = rows_as_dicts(cursor)
        for row in rows:
            for col in spec.columns:
                if col.type_name == "array" and isinstance(row[col.name], str):
                    row[col.name] = json.loads(row[col.name], parse_float=Decimal)
        rows.sort(key=lambda r: (int(r["source_json_path"].split("/")[2]), r[ORDINAL_COLUMN[name]]))
        output[name] = rows
    return output


def reconcile(validated, artifact_id, run_id, actual):
    expected = project_document(validated.document, artifact_id, run_id, validated.artifact_sha256)
    for table in ENTITY_TABLES:
        differences = compare_row_sets(expected[table], actual[table])
        if differences:
            raise RelationalisationError(f"candidate_row_mismatch:{table}:{differences[0]}")
    if not documents_equal(validated.document, reconstruct_document(actual)):
        raise RelationalisationError("candidate_reconstruction_mismatch")
    return tables_digest(actual)


def audit_candidates(cursor, artifact, run, *, promotion=False):
    run_id = run["run_id"]
    path = run_workspace(run_id) / "audit_receipt.json"
    if promotion and not path.is_file():
        raise RelationalisationError("missing_audit")
    verify_generated()
    verify_schema(cursor, run_id)
    build, test = evidence(run_id, "run"), evidence(run_id, "test")
    if build != run["dbt_invocation_id"] or test == build:
        raise RelationalisationError("dbt_invocation_mismatch")
    validated = load_and_verify(cursor, artifact)
    if any(run[key] != value for key, value in validated.counts.items()):
        raise RelationalisationError("input_cardinality_drift")
    actual = read_rows(cursor, run_id)
    digests = reconcile(validated, artifact["artifact_id"], run_id, actual)
    receipt = {
        key: run[key]
        for key in (
            "artifact_id",
            "artifact_sha256",
            "run_id",
            "git_sha",
            "relational_schema_version",
            "extraction_schema_version",
        )
    }
    receipt.update(
        contract_sha256=contract_digest(),
        candidate_relations=relations(run_id),
        row_counts={table: validated.counts[key] for table, key in INPUT_COUNT_COLUMN.items()},
        row_digests=digests,
        dbt_write_invocation_id=build,
        dbt_test_invocation_id=test,
    )
    if promotion:
        if json.loads(path.read_text()) != receipt:
            raise RelationalisationError("audit_receipt_changed")
    else:
        save_json(path, receipt)
    return receipt
