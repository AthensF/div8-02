import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import duckdb

from marts import runtime
from marts.__main__ import trigger_conf
from marts.notify import event_id, request_payload, send
from marts.project import MartError, digest

ARTIFACT = "test_canonical"
TOKEN = "A" * 32


class Cursor:
    def __init__(self):
        self.db = duckdb.connect(":memory:")
        self.db.execute("attach ':memory:' as BOOTCAMP")
        self.db.execute(f"create schema {runtime.MART}")
        self.fault = False
        self.lost_ack = False

    def execute(self, sql, params=()):
        sql = sql.replace("%s", "?")
        if self.fault and sql.startswith(f"insert into {runtime.MART}.FCT_COMPONENT_SUMMARY"):
            raise duckdb.ConstraintException("forced second insert failure")
        self.db.execute(sql, params)
        self.description = [SimpleNamespace(name=column[0]) for column in self.db.description]
        if sql == "commit" and self.lost_ack:
            raise ConnectionError("commit acknowledgement lost")

    def fetchall(self):
        return self.db.fetchall()


class Publication(unittest.TestCase):
    def setUp(self):
        self.folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(runtime, "WORK_ROOT", Path(self.folder)))
        self.cursor = Cursor()
        self.addCleanup(self.cursor.db.close)
        self.dims = [{
            "component_id": "P:one", "component_description": "Hinge",
            "manufacturer": None, "product_code": "ABC", "product_specification": "ABC",
            "size": None, "finish": None, "identity_status": "PROVISIONAL",
            "identity_scope_artifact_id": ARTIFACT, "identity_rule_version": "1.0.0",
        }]
        self.fact = [{
            "artifact_id": ARTIFACT, "component_id": "P:one", "unit_bucket": "V:2:EA",
            "quantity_unit": "EA", "takeoff_quantity": 3, "quantity_status": "PARTIAL",
            "hardware_set_count": 1, "component_line_count": 2,
            "valid_contribution_count": 1, "override_conflict_count": 0,
            "quantity_reason": "missing_quantity", "source_relational_run_id": TOKEN,
            "artifact_sha256": "a" * 64, "identity_rule_version": "1.0.0",
            "quantity_rule_version": "1.0.0", "config_revision_id": "NO_CONFIG",
            "config_revision_sha256": None,
        }]
        for name, columns in runtime.MODELS.items():
            types = {
                "takeoff_quantity": "decimal(38,10)",
                "hardware_set_count": "bigint", "component_line_count": "bigint",
                "valid_contribution_count": "bigint", "override_conflict_count": "bigint",
            }
            fields = ", ".join(f"{col} {types.get(col, 'varchar')}" for col in columns)
            self.cursor.execute(f"create table {runtime.MART}.{name} ({fields})")
            self.cursor.execute(f"create table {runtime.candidate(name, TOKEN)} ({fields})")
            for row in self.dims if name == "DIM_COMPONENTS" else self.fact:
                self.cursor.execute(
                    f"insert into {runtime.candidate(name, TOKEN)} values "
                    f"({','.join(['?'] * len(columns))})",
                    tuple(row[col] for col in columns),
                )

    def test_audit_promotion_and_idempotence(self):
        receipt = runtime.audit(self.cursor, ARTIFACT, TOKEN, (self.dims, self.fact))
        runtime.publish(self.cursor, ARTIFACT, TOKEN, receipt)
        self.assertEqual(
            [digest(rows) for rows in runtime.read_tables(self.cursor, ARTIFACT).values()],
            list(receipt.values()),
        )
        runtime.publish(self.cursor, ARTIFACT, TOKEN, receipt)
        self.assertEqual(len(runtime.read_tables(self.cursor, ARTIFACT)["FCT_COMPONENT_SUMMARY"]), 1)
        self.cursor.execute(
            f"update {runtime.candidate('FCT_COMPONENT_SUMMARY', TOKEN)} "
            "set takeoff_quantity=999"
        )
        with self.assertRaisesRegex(MartError, "candidate_mismatch"):
            runtime.audit(self.cursor, ARTIFACT, TOKEN, (self.dims, self.fact))

    def test_publish_revalidates_current_input_after_write_lock(self):
        receipt = runtime.audit(self.cursor, ARTIFACT, TOKEN, (self.dims, self.fact))
        with patch.object(runtime, "input_snapshot",
                          return_value=("a" * 64, None, (self.dims, self.fact))) as check:
            runtime.publish(self.cursor, ARTIFACT, TOKEN, receipt, TOKEN, "NO_CONFIG")
        self.assertEqual(check.call_count, 2)

    def test_second_insert_rolls_back_both_tables(self):
        receipt = runtime.audit(self.cursor, ARTIFACT, TOKEN, (self.dims, self.fact))
        runtime.publish(self.cursor, ARTIFACT, TOKEN, receipt)
        baseline = runtime.read_tables(self.cursor, ARTIFACT)
        self.cursor.fault = True
        with self.assertRaises(duckdb.ConstraintException):
            runtime.publish(self.cursor, ARTIFACT, TOKEN, receipt)
        self.assertEqual(runtime.read_tables(self.cursor, ARTIFACT), baseline)

    def test_lost_ack_reconciles_committed_rows(self):
        receipt = runtime.audit(self.cursor, ARTIFACT, TOKEN, (self.dims, self.fact))
        self.cursor.lost_ack = True
        with self.assertRaises(ConnectionError):
            runtime.publish(self.cursor, ARTIFACT, TOKEN, receipt)
        self.cursor.lost_ack = False
        path = Path(self.folder) / TOKEN / "transaction.json"
        self.assertEqual(json.loads(path.read_text())["state"], "pending")
        with patch.object(runtime, "input_snapshot",
                          return_value=("a" * 64, None, (self.dims, self.fact))):
            self.assertEqual(
                runtime.build(self.cursor, ARTIFACT, TOKEN, "NO_CONFIG", TOKEN), "already_published"
            )
        self.assertEqual(json.loads(path.read_text())["state"], "committed")

    def test_event_identity_stable_across_replay_and_revision(self):
        first = event_id(ARTIFACT, TOKEN, "NO_CONFIG")
        self.assertEqual(first, event_id(ARTIFACT, TOKEN, "NO_CONFIG"))
        self.assertNotEqual(first, event_id(ARTIFACT, TOKEN, "B" * 32))
        body = request_payload(ARTIFACT, TOKEN, "NO_CONFIG")
        self.assertIn("logical_date", body)
        self.assertIsNone(body["logical_date"])
        self.assertEqual(set(body["conf"]), {
            "artifact_id", "source_relational_run_id", "config_revision_id",
        })
        with patch.dict(os.environ, {"DIV8_MART_CONF": json.dumps({
            "artifact_id": ARTIFACT, "source_relational_run_id": TOKEN,
            "config_revision_id": "NO_CONFIG", "sql": "not_allowed",
        })}), self.assertRaisesRegex(MartError, "invalid_mart_dag_conf"):
            trigger_conf()
        with patch.dict(os.environ, {"DIV8_MART_AUTO_TRIGGER": "no"}):
            self.assertEqual(send(ARTIFACT, TOKEN, "NO_CONFIG"), "disabled")

    def test_input_snapshot_rejects_fixture_and_superseded_run(self):
        from marts.config import RAW, TABLE

        self.cursor.execute(f"create schema {RAW}")
        self.cursor.execute(
            f"create table {RAW}.EXTRACTION_ARTIFACT_REGISTRY "
            "(artifact_id varchar,artifact_sha256 varchar,artifact_kind varchar,"
            "source_kind varchar,parent_artifact_id varchar,raw_artifact_sha256 varchar,"
            "canonical_derivation_id varchar)"
        )
        self.cursor.execute(
            f"create table {RAW}.RELATIONALISATION_RUN "
            "(artifact_id varchar,artifact_sha256 varchar,run_id varchar,status varchar,"
            "output_hw_set_rows bigint,output_opening_rows bigint,"
            "output_opening_group_rows bigint,output_component_line_rows bigint,finished_at timestamptz,"
            "input_hw_set_count bigint,input_opening_count bigint,"
            "input_opening_group_count bigint,input_component_line_count bigint)"
        )
        self.cursor.execute(
            f"create table {TABLE} (artifact_id varchar,config_revision_id varchar,"
            "revision_number bigint,scope_key varchar,quantity_basis_override varchar,"
            "quantity_unit_override varchar,reason varchar,configured_by varchar,"
            "activated_at timestamptz,revision_sha256 varchar)"
        )
        self.cursor.execute(
            f"insert into {RAW}.EXTRACTION_ARTIFACT_REGISTRY values (?,?,?,?,?,?,?)",
            [ARTIFACT, "a" * 64, "raw", "fixture_gold", None, None, None],
        )
        self.cursor.execute(
            f"insert into {RAW}.RELATIONALISATION_RUN values (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [ARTIFACT, "a" * 64, TOKEN, "succeeded", 1, 0, 0, 1, "2026-01-01 00:00:00+00", 1, 0, 0, 1],
        )
        with (
            patch.object(runtime, "verify_mart_schema", lambda _: None),
            self.assertRaisesRegex(MartError, "ineligible"),
        ):
            runtime.input_snapshot(self.cursor, ARTIFACT, TOKEN, "NO_CONFIG")
        self.cursor.execute(
            f"insert into {RAW}.EXTRACTION_ARTIFACT_REGISTRY values (?,?,?,?,?,?,?)",
            ["raw_parent", "c" * 64, "raw", "document", None, None, None],
        )
        self.cursor.execute(
            f"update {RAW}.EXTRACTION_ARTIFACT_REGISTRY "
            "set artifact_kind='canonical',source_kind='document',parent_artifact_id='raw_parent',"
            "raw_artifact_sha256=?,canonical_derivation_id='d' where artifact_id=?",
            ("c" * 64, ARTIFACT),
        )
        for table in ("RAW_HW_SETS", "RAW_OPENINGS", "RAW_OPENING_GROUPS", "RAW_COMPONENT_LINES"):
            self.cursor.execute(
                f"create table {RAW}.{table} (artifact_id varchar,run_id varchar,artifact_sha256 varchar)"
            )
        self.cursor.execute(
            f"insert into {RAW}.RAW_HW_SETS values (?,?,?)", [ARTIFACT, "B" * 32, "a" * 64]
        )
        self.cursor.execute(
            f"insert into {RAW}.RAW_COMPONENT_LINES values (?,?,?)",
            [ARTIFACT, "B" * 32, "a" * 64],
        )
        with (
            patch.object(runtime, "verify_mart_schema", lambda _: None),
            self.assertRaisesRegex(MartError, "stale_published_rows"),
        ):
            runtime.input_snapshot(self.cursor, ARTIFACT, TOKEN, "NO_CONFIG")


if __name__ == "__main__":
    unittest.main()
