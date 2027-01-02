import copy
import json
import os
import shutil
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from eval_run.inputs import build_catalog, load_json
from relationalisation import artifact_loader as loader
from relationalisation import dbt_runner
from relationalisation.__main__ import airflow_input
from relationalisation.artifact_validation import validate_artifact_bytes
from relationalisation.audit import reconcile
from relationalisation.contract import check_columns, load_contract, parse_ddl
from relationalisation.generate_dbt_tests import generate, verify_generated
from relationalisation.generate_setup_sql import SETUP_PATH, generate_setup_sql
from relationalisation.project import project_document, tables_digest
from relationalisation.settings import ROOT, RelationalisationError, require_stage_path
from schedule_normalization import normalize_v1
from semantic_extraction.context import digest, json_bytes

GOLD = "fixture_gold_bridgeport_v1"
TOKEN = "A" * 32
EXAMPLE = ROOT / "eval_set/schemas/v1.0_hardware_sets.example.json"


class Fidelity(unittest.TestCase):
    def test_inventory_and_round_trip(self):
        inputs = [
            (path, sha, (90, 426, 26, 731) if key == GOLD else (20, 201, 20, 152))
            for key, (path, sha, _) in loader.FIXTURES.items()
        ]
        receipt = load_json(loader.RECEIPT.read_bytes())
        inputs.append(
            (
                loader.RECEIPT.parent / "artifacts/pred_full.json",
                receipt["artifact_sha256"],
                (90, 426, 26, 731),
            )
        )
        for path, sha, counts in inputs:
            with self.subTest(path=path):
                data = path.read_bytes()
                verified = validate_artifact_bytes(data, sha)
                rows = project_document(verified.document, "fixture", TOKEN, sha)
                inventory, _ = build_catalog(load_json(data))
                self.assertEqual(tuple(map(len, rows.values())), counts)
                for table, entities in zip(rows.values(), inventory.entities.values(), strict=True):
                    self.assertEqual([r["source_json_path"] for r in table], [e.path for e in entities])
                self.assertEqual(reconcile(verified, "fixture", TOKEN, rows), tables_digest(rows))

    def test_duplicate_parents_nulls_and_order(self):
        document = load_json(EXAMPLE.read_bytes())
        first, second = document["hardware_sets"]
        second["hardware_set_ref"] = first["hardware_set_ref"]
        first["component_lines"] *= 12
        first["component_lines"][0].update(quantity=None, notes="[]", hardware_set_ref="0008")
        opening = next(o for s in document["hardware_sets"] for o in s["openings"])
        opening.update(dimensions=None, hardware_set_refs=["008", "8", "008"])
        verified = validate_artifact_bytes(json_bytes(document))
        rows = project_document(verified.document, "x", TOKEN, verified.artifact_sha256)
        reconcile(verified, "x", TOKEN, rows)
        for key, wrong in (
            ("quantity", 0),
            ("notes", None),
            ("hardware_set_ref", "8"),
            ("source_json_path", "/hardware_sets/1/component_lines/0"),
        ):
            changed = copy.deepcopy(rows)
            changed["RAW_COMPONENT_LINES"][0][key] = wrong
            with self.assertRaisesRegex(RelationalisationError, "candidate_row_mismatch"):
                reconcile(verified, "x", TOKEN, changed)
        self.assertEqual(
            tables_digest({"x": [{"n": 20}]}), tables_digest({"x": [{"n": Decimal("20.0000000000")}]})
        )

    def test_strict_parser_and_numeric_headroom(self):
        for data in (
            b'{"hardware_sets":[],"hardware_sets":[]}',
            b'{"hardware_sets":NaN}',
            b"\xff",
            '{"hardware_sets":[]}'.encode("utf-16"),
            b'{"hardware_sets":[],"unexpected":1}',
        ):
            with self.assertRaises(RelationalisationError):
                validate_artifact_bytes(data)
        for n in (10**28, 0.00000000001):
            doc = load_json(EXAMPLE.read_bytes())
            doc["hardware_sets"][0]["component_lines"][0]["quantity"] = n
            with self.assertRaisesRegex(RelationalisationError, "numeric_precision"):
                validate_artifact_bytes(json_bytes(doc))
        with self.assertRaisesRegex(RelationalisationError, "hash_mismatch"):
            validate_artifact_bytes(EXAMPLE.read_bytes(), "0" * 64)

    def _canonical_case(self, raw, payload):
        sha, raw_sha = digest(payload), digest(raw)
        version = "1.0.0"
        parent = {
            "artifact_id": "a" * 64,
            "extraction_id": "a" * 64,
            "source_kind": "document",
            "extraction_schema_version": version,
            "schema_version": version,
            "artifact_sha256": raw_sha,
            "markdown_conversion_id": "b" * 64,
            "provider": "test",
            "model": "demo",
            "prompt_version": "any",
            "airflow_run_id": "upstream",
            "stage_path": "@BOOTCAMP.STUDENT_MOMO98_DIV8.SEMANTIC_EXTRACTION_STAGE/doc/hardware_schedule.json",
        }
        derivation = digest(json_bytes([version, version, raw_sha, sha]))
        directory = parent["stage_path"].rsplit("/", 1)[0] + f"/canonical/{version}/{sha}"
        audit = normalize_v1(raw).audit if sha == raw_sha else {
            "schema_version": version,
            "rules_version": version,
            "input_sha256": raw_sha,
            "canonical_sha256": sha,
            "derivation_id": derivation,
        }
        sidecar = json_bytes(
            {
                "artifact_type": "hardware_schedule.canonical",
                "raw_parent": parent,
                "normalization_audit": audit,
                "rules_version": version,
                "canonical_artifact": {
                    "filename": "hardware_schedule.json",
                    "sha256": sha,
                    "bytes": len(payload),
                },
            }
        )
        receipt = {
            "raw_parent": parent,
            "verified": True,
            "rules_version": version,
            "artifact_sha256": sha,
            "lineage_sha256": digest(sidecar),
            "stage_directory": directory,
            "stage_path": directory + "/hardware_schedule.json",
            "lineage_stage_path": directory + "/lineage.json",
            "normalization": {"source_sha256": raw_sha, "derivation_id": derivation, "canonical_sha256": sha},
        }
        return parent, receipt, sidecar

    def test_canonical_sidecar_and_parent(self):
        raw = EXAMPLE.read_bytes()
        payload = json_bytes(load_json(raw))
        parent, receipt, sidecar = self._canonical_case(raw, payload)
        with patch.object(loader, "download", side_effect=[sidecar, payload, b"altered"]):
            row, _ = loader._canonical(None, parent, receipt)
            self.assertEqual(row["parent_artifact_id"], parent["artifact_id"])
            self.assertTrue(row["artifact_id"].endswith(receipt["normalization"]["derivation_id"]))
            with self.assertRaisesRegex(RelationalisationError, "canonical_lineage_mismatch"):
                loader._canonical(None, parent, receipt)

    def test_equal_hash_requires_proven_noop(self):
        for raw, accepted in ((normalize_v1(EXAMPLE.read_bytes()).canonical_bytes, True),
                              (EXAMPLE.read_bytes(), False)):
            parent, receipt, sidecar = self._canonical_case(raw, raw)
            if not accepted:
                lineage = load_json(sidecar)
                lineage["normalization_audit"]["canonical_sha256"] = receipt["artifact_sha256"]
                lineage["normalization_audit"]["derivation_id"] = receipt["normalization"]["derivation_id"]
                sidecar = json_bytes(lineage)
                receipt["lineage_sha256"] = digest(sidecar)
            with patch.object(loader, "download", side_effect=[sidecar, raw, raw]):
                if accepted:
                    row, _ = loader._canonical(None, parent, receipt)
                    self.assertNotEqual(row["artifact_id"], parent["artifact_id"])
                    self.assertEqual(row["artifact_sha256"], parent["artifact_sha256"])
                else:
                    with self.assertRaisesRegex(RelationalisationError, "canonical_noop_replay_failed"):
                        loader._canonical(None, parent, receipt)

    def test_input_boundaries(self):
        with self.assertRaises(RelationalisationError):
            require_stage_path("@other.stage/x/hardware_schedule.json")
        for conf in ({"artifact_id": "x", "sql": "invalid"}, {"artifact_id": "bad input"}):
            with (
                patch.dict(os.environ, DIV8_WAP_CONF=json.dumps(conf), DIV8_WAP_RUN="run"),
                self.assertRaises(RelationalisationError),
            ):
                airflow_input()
        with (
            patch.object(loader, "_document", side_effect=RelationalisationError("upstream_document_not_succeeded")),
            self.assertRaisesRegex(RelationalisationError, "not_succeeded"),
        ):
            loader.load_and_verify(None, {"source_kind": "document", "extraction_id": "a" * 64})


class Contract(unittest.TestCase):
    def test_no_drift(self):
        verify_generated()
        self.assertEqual(SETUP_PATH.read_text(), generate_setup_sql())
        with self.assertRaises(RelationalisationError):
            parse_ddl("create table x (a boolean not null, constraint pk primary key (a))", "bad")
        table = load_contract()["RAW_COMPONENT_LINES"]
        with self.assertRaisesRegex(RelationalisationError, "column_drift"):
            check_columns(
                table,
                [{"column_name": "other", "data_type": "TEXT", "character_maximum_length": 16777216}]
                * len(table.columns),
            )

    @unittest.skipUnless(shutil.which("dbt"), "requires local dbt")
    def test_offline_compile_and_incomplete_audit(self):
        env = {
            "SNOWFLAKE_ACCOUNT": "offline",
            "SNOWFLAKE_USER": "offline",
            "SNOWFLAKE_ROLE": "offline",
            "SNOWFLAKE_WAREHOUSE": "offline",
            "SNOWFLAKE_PRIVATE_KEY_PATH": "/nonexistent",
            "DIV8_DBT_ROLE": "offline",
            "DIV8_DBT": shutil.which("dbt"),
        }
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, env),
            patch.object(dbt_runner, "WORK_ROOT", Path(tmp)),
            patch.object(dbt_runner, "ROOT", Path(tmp)),
        ):
            project = Path(tmp) / "dbt"
            project.mkdir()
            for folder in ("models", "tests", "macros"):
                shutil.copytree(ROOT / "dbt" / folder, project / folder)
            shutil.copyfile(ROOT / "dbt/dbt_project.yml", project / "dbt_project.yml")
            shutil.copyfile(ROOT / "dbt/profiles.example.yml", project / "profiles.yml")
            _, row = loader._fixture(GOLD)
            invocation = dbt_runner.invoke("compile", row, TOKEN)
            folder = next((Path(tmp) / TOKEN / "compile").iterdir())
            manifest = json.loads((folder / "manifest.json").read_text())
            results = {
                "metadata": {"invocation_id": invocation},
                "results": [
                    {"unique_id": "test.div8." + Path(name).stem, "status": "pass"} for name in generate()
                ],
            }
            dbt_runner.validate_results("test", TOKEN, manifest, results)
            results["results"].pop()
            with self.assertRaisesRegex(RelationalisationError, "incomplete"):
                dbt_runner.validate_results("test", TOKEN, manifest, results)
