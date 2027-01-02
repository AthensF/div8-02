"""Offline checks for canonical publication lineage construction."""

import json
import unittest
from datetime import UTC, datetime

from relationalisation import canonical_publish
from relationalisation.settings import ROOT, RelationalisationError
from schedule_normalization import normalize_v1

EXAMPLE = ROOT / "eval_set/schemas/v1.0_hardware_sets.example.json"


class CanonicalPublish(unittest.TestCase):
    def test_parent_lineage_and_receipt_fields_are_deterministic(self):
        raw = EXAMPLE.read_bytes()
        normalized = normalize_v1(raw)
        row = {
            "stage_path": "@BOOTCAMP.STUDENT_MOMO98_DIV8.SEMANTIC_EXTRACTION_STAGE/pdf_x/c/p/s/e/hardware_schedule.json",
            "artifact_sha256": normalized.audit["input_sha256"],
            "extraction_id": "e" * 64,
            "airflow_run_id": "run",
            "markdown_conversion_id": "c" * 64,
            "prompt_version": "1.4.0",
            "schema_version": "1.0.0",
            "provider": "codex_cli",
            "model": "gpt-6.2-sol",
            "provider_settings": json.dumps({"batch_size": 20, "batch_size_policy_version": "discovery-document-v1"}),
            "finished_at": datetime(2027, 1, 2, tzinfo=UTC),
        }
        parent = canonical_publish.raw_parent(row)
        self.assertEqual(parent["batch_size"], 20)
        self.assertEqual(parent["finished_at"], "2027-01-02T00:00:00+00:00")
        directory = canonical_publish.canonical_directory(parent, "1.0.0", normalized.audit["canonical_sha256"])
        self.assertTrue(directory.endswith("/canonical/1.0.0/" + normalized.audit["canonical_sha256"]))
        first = canonical_publish.lineage_payload(parent, normalized, "1.0.0")
        self.assertEqual(first, canonical_publish.lineage_payload(parent, normalized, "1.0.0"))
        self.assertEqual(first["normalization_audit"], normalized.audit)
        self.assertEqual(canonical_publish.artifact_info(normalized)["canonical_sha256"],
                         normalized.audit["canonical_sha256"])

    def test_rejects_non_artifact_parent_path(self):
        with self.assertRaises(RelationalisationError):
            canonical_publish.canonical_directory({"stage_path": "@x/other"}, "1.0.0", "0" * 64)


if __name__ == "__main__":
    unittest.main()
