"""Run the real phase driver, row audit and MERGEs against disposable in-memory tables.

DuckDB substitutes for the connector. Only the stage, dbt build/test process,
Snowflake metadata and session syntax are simulated, not DML or rollback.
"""

import json
import tempfile
import unittest
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import duckdb

from relationalisation import audit, cleanup, dbt_runner, run_metadata, workflow
from relationalisation.artifact_loader import FIXTURES, _fixture
from relationalisation.artifact_validation import validate_artifact_bytes
from relationalisation.contract import load_contract
from relationalisation.project import project_document
from relationalisation.settings import (
    ENTITY_TABLES,
    RelationalisationError,
    published_namespace,
    published_table,
    scratch_namespace,
)

ARTIFACT = "fixture_gold_bridgeport_v1"
FIRST, NEXT = "A" * 32, "B" * 32
RUNS = published_table("RELATIONALISATION_RUN")


class LocalCursor:
    def __init__(self):
        self.db = duckdb.connect(":memory:")
        self.db.execute("attach ':memory:' as BOOTCAMP")
        self.db.execute(f"create schema {published_namespace()}")
        self.db.execute(f"create schema {scratch_namespace()}")
        self.statements = []
        self.fault = None

    def execute(self, sql, params=()):
        self.statements.append(sql)
        self.sfqid = str(len(self.statements))
        if sql.startswith("alter session"):
            return
        sql = sql.replace("%s", "?").replace("current_timestamp()", "current_timestamp")
        if self.fault == "fourth_merge" and sql.startswith(
            f"merge into {published_table('RAW_COMPONENT_LINES')}"
        ):
            # Force a real database error inside the fourth MERGE.
            sql = sql.replace("run_id = src.run_id", "run_id = NULL")
        self.db.execute(sql, params)
        if sql.startswith(("update ", "insert ")):
            self.rowcount = self.db.fetchone()[0]
        self.description = [SimpleNamespace(name=col[0]) for col in self.db.description]
        if sql == "commit" and self.fault == "lost_ack":
            raise ConnectionError("lost acknowledgement")

    def fetchall(self):
        return self.db.fetchall()


class Transactions(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(dbt_runner, "WORK_ROOT", folder))
        self.enterContext(patch.object(run_metadata, "LOCK_ROOT", folder / "locks"))
        self.cursor = LocalCursor()
        self.addCleanup(self.cursor.db.close)
        self.tables = load_contract()
        self.artifact = _fixture(ARTIFACT)[1]
        self.validated = validate_artifact_bytes(FIXTURES[ARTIFACT][0].read_bytes())
        for table in self.tables.values():
            fields = []
            for col in table.columns:
                kind = {"array": "varchar", "timestamp_tz": "timestamptz"}.get(
                    col.type_name, col.snowflake_type
                )
                fields.append(
                    f"{col.name} {kind.replace('NUMBER', 'DECIMAL')}" + ("" if col.nullable else " not null")
                )
            self.cursor.execute(f"create table {published_table(table.name)} ({','.join(fields)})")

        @contextmanager
        def local_session():
            yield self.cursor

        for module, name, value in (
            (workflow, "session", local_session),
            (workflow.artifact_loader, "resolve_artifact", lambda *_: self.artifact),
            (workflow.artifact_loader, "load_and_verify", lambda *_: self.validated),
            (audit, "load_and_verify", lambda *_: self.validated),
            (workflow, "verify_schema", lambda *_: None),
            (audit, "verify_schema", lambda *_: None),
            (dbt_runner, "invoke", self.invoke),
            (dbt_runner, "evidence", lambda _, command: command),
            (audit, "evidence", lambda _, command: command),
            (workflow, "build_candidates", lambda cursor, token, build: build()),
        ):
            self.enterContext(patch.object(module, name, value))

    def invoke(self, command, artifact, token):
        if command == "test" and self.cursor.fault == "audit":
            raise RelationalisationError("dbt_test_failed")
        if command != "run":
            return command
        rows = project_document(self.validated.document, ARTIFACT, token, self.validated.artifact_sha256)
        for table, name in dbt_runner.relations(token).items():
            if self.cursor.fault == "fourth_model" and table == "RAW_COMPONENT_LINES":
                raise RelationalisationError("dbt_run_failed")
            self.cursor.execute(f"create table {name} as select * from {published_table(table)} where false")
            values = [
                [json.dumps(v, default=float) if isinstance(v, list) else v for v in row.values()]
                for row in rows[table]
            ]
            self.cursor.db.executemany(
                f"insert into {name} values ({','.join(['?'] * len(values[0]))})", values
            )
        return command

    def pipeline(self, token):
        for step in workflow.PHASES:
            workflow.phase(step, ARTIFACT, token)

    def snapshot(self):
        return audit.read_rows(self.cursor, FIRST, ARTIFACT)

    def test_failure_matrix(self):
        self.pipeline(FIRST)
        baseline = self.snapshot()
        self.assertEqual([len(baseline[k]) for k in ENTITY_TABLES], [90, 426, 26, 731])
        for fault, token in (("fourth_model", NEXT), ("audit", "C" * 32), ("fourth_merge", "D" * 32)):
            with self.subTest(fault=fault):
                self.cursor.fault = fault
                self.cursor.statements.clear()
                with self.assertRaises(
                    duckdb.ConstraintException if fault == "fourth_merge" else RelationalisationError
                ):
                    self.pipeline(token)
                queries = self.cursor.statements
                self.assertEqual(
                    sum(q.startswith("merge into") for q in queries), 4 if fault == "fourth_merge" else 0
                )
                if fault == "fourth_merge":
                    self.assertLess(queries.index("rollback"), len(queries) - 1)
                    self.assertNotIn("commit", queries)
                self.assertEqual(run_metadata.get_run(self.cursor, token)["status"], "failed")
                self.assertEqual(self.snapshot(), baseline)
                self.assertEqual(run_metadata.get_run(self.cursor, FIRST)["status"], "succeeded")

    def test_retry_reprocess_busy_and_uncertain_commit(self):
        workflow.phase("start", ARTIFACT, FIRST)
        with self.assertRaisesRegex(RelationalisationError, "artifact_busy"):
            workflow.phase("start", ARTIFACT, NEXT)
        self.cursor.fault = "lost_ack"
        self.pipeline(FIRST)
        self.assertFalse(workflow.pending(FIRST))
        self.assertEqual(workflow.phase("publish", ARTIFACT, FIRST), "succeeded")
        self.assertEqual(self.cursor.statements.count("commit"), 1)
        self.cursor.fault = None
        self.pipeline("C" * 32)
        rows = self.snapshot()
        self.assertEqual([len(rows[k]) for k in ENTITY_TABLES], [90, 426, 26, 731])
        self.assertEqual({row["run_id"] for table in rows.values() for row in table}, {"C" * 32})

    def test_tampered_candidate_cannot_promote(self):
        for step in workflow.PHASES[:6]:
            workflow.phase(step, ARTIFACT, FIRST)
        table = dbt_runner.relations(FIRST)["RAW_OPENINGS"]
        self.cursor.execute(f"update {table} set source_raw_text='changed'")
        with self.assertRaisesRegex(RelationalisationError, "candidate_row_mismatch"):
            workflow.phase("publish", ARTIFACT, FIRST)
        self.assertNotIn("begin", self.cursor.statements)
        self.assertFalse(any(self.snapshot().values()))

    def test_cleanup_expiry(self):
        now = datetime.now(UTC)
        run = {"status": "succeeded", "finished_at": now - timedelta(hours=73)}
        self.assertTrue(cleanup.expired(run, now))
        for status in ("failed", "running", "unknown"):
            self.assertFalse(cleanup.expired(dict(run, status=status), now))
