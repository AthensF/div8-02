"""Full-document page links come from each matched entity's own citation."""

import unittest

from schedule_normalization import RULES_VERSION, NormalizedArtifact

from .batch_comparison import sha256
from .canonical_publish import canonical_directory, lineage_payload
from .full_document import field_discrepancies, page_link, source_pages


class FullDocumentPageTests(unittest.TestCase):
    def setUp(self):
        self.gold = {"hardware_sets": [{
            "hardware_set_ref": "55", "source": {"page_numbers": [30, 31]},
            "openings": [{
                "source": {"page_numbers": [30]}, "opening_tag": "A",
            }],
            "opening_groups": [],
            "component_lines": [{
                "source": {"page_numbers": [31]}, "component_description": "Threshold",
            }],
        }]}
        self.pred = {"hardware_sets": [{
            **self.gold["hardware_sets"][0],
            "component_lines": [{
                "source": {"page_numbers": [30]}, "component_description": "Threshold",
            }],
        }]}

    def test_child_pages_are_not_inferred_from_parent_or_other_side(self):
        self.assertEqual(source_pages(self.gold, "/hardware_sets/0/component_lines/0"), [31])
        self.assertEqual(source_pages(self.gold, "/hardware_sets/0/openings/0"), [30])
        self.assertEqual(source_pages(self.gold, "/hardware_sets/0"), [30, 31])
        self.assertEqual(source_pages(self.gold, None), [])
        self.assertIn("#page=31", page_link([31]))
        self.assertIn("../../../eval_set/", page_link([31]))

    def test_discrepancy_keeps_both_independent_page_citations(self):
        entities = [{
            "mode": "strict", "entity_result_id": "bridgeport/strict/1",
            "gold_path": "/hardware_sets/0/component_lines/0",
            "predicted_path": "/hardware_sets/0/component_lines/0",
            "gold_parent_id": "55", "predicted_parent_id": "55",
        }]
        fields = [{
            "mode": "strict", "outcome": "incorrect",
            "field": "source.page_numbers", "entity_result_id": "bridgeport/strict/1",
            "entity_type": "component_line", "entity_id": "/hardware_sets/0/component_lines/0",
            "gold_value": [31], "predicted_value": [30],
        }]
        rows = field_discrepancies(entities, fields, self.gold, self.pred)
        self.assertEqual((rows[0]["gold_pages"], rows[0]["predicted_pages"]), ([31], [30]))
        self.assertEqual(rows[0]["gold_set_ref"], "55")
        fields[0]["field"] = "source.raw_text"
        rows = field_discrepancies(entities, fields, self.gold, self.pred)
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows[0]["business_relevant"])

    def test_canonical_publish_path_and_lineage_are_deterministic(self):
        canonical = b'{"hardware_sets":[]}\n'
        normalized = NormalizedArtifact(canonical, {
            "rules_version": RULES_VERSION,
            "schema_version": "1.0.0",
            "input_sha256": "c" * 64,
            "canonical_sha256": sha256(canonical),
            "derivation_id": "d" * 64,
            "candidates": [], "transformations": [], "collisions": [],
        })
        record = {
            "extraction_id": "a" * 64,
            "markdown_conversion_id": "4e544be1d0b52b63cd710162b6f3566b0d18b8fd56545cf4c990b9e674de4092",
            "prompt_version": "1.0.0", "schema_version": "1.0.0",
            "document_id": "bridgeport", "artifact_sha256": "c" * 64,
            "airflow_run_id": "published-run", "provider": "codex", "model": "gpt-6.2-sol",
            "batch_size": 20, "finished_at": "2026-12-29T00:00:00+00:00",
        }
        from semantic_extraction.storage import artifact_path
        record["stage_path"] = artifact_path(record)
        directory = canonical_directory(record, normalized.audit["canonical_sha256"])
        self.assertTrue(directory.endswith(
            f"/canonical/{RULES_VERSION}/{normalized.audit['canonical_sha256']}"))
        self.assertTrue(directory.startswith(record["stage_path"].rsplit("/", 1)[0]))
        first, second = lineage_payload(record, normalized), lineage_payload(record, normalized)
        self.assertEqual(first, second)
        self.assertIn(record["stage_path"].encode(), first)
        self.assertIn(record["artifact_sha256"].encode(), first)

if __name__ == "__main__":
    unittest.main()
