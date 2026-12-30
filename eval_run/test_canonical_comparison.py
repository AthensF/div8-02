"""Canonical artifacts are immutable, audited inputs to the same evaluator."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from schedule_normalization import normalize_v1
from schedule_normalization.test_v1 import schedule

from eval_run.batch_comparison import GOLD, gold_subset, selected_metric, sha256
from eval_run.canonical_comparison import (
    _write_canonical, artifact_info, business_field_metrics, evidence_checks, gold_scope_origins,
)
from eval_run.runner import ProjectSpec, evaluate
from eval_run.test_evaluator import group, hardware_set, schedule as evaluation_schedule


class CanonicalComparisonTests(unittest.TestCase):
    def test_evidence_text_filter_removes_all_values_from_both_denominators(self):
        gold = evaluation_schedule(hardware_set(opening_groups=[group("150")]))
        for corrupt_evidence in (False, True):
            pred = copy.deepcopy(gold)
            pred["hardware_sets"][0]["openings"][0]["door_material"] = "WD"
            if corrupt_evidence:
                current = pred["hardware_sets"][0]
                for record in (current, current["openings"][0],
                               current["opening_groups"][0], current["component_lines"][0]):
                    record["source"]["raw_text"] += " different"
            with tempfile.TemporaryDirectory() as temp:
                gold_path, pred_path = Path(temp) / "gold.json", Path(temp) / "pred.json"
                gold_path.write_text(json.dumps(gold), encoding="utf-8")
                pred_path.write_text(json.dumps(pred), encoding="utf-8")
                run, metrics, entities, fields = evaluate([
                    ProjectSpec(project_id="sample", gold=str(gold_path), predicted=str(pred_path))
                ])
            filtered = business_field_metrics(run, entities, fields)
            for mode in ("strict", "normalized"):
                original = selected_metric(metrics, "fields", mode=mode)
                business = selected_metric(filtered, "fields", mode=mode)
                self.assertEqual(original["field_accuracy_denominator"] -
                                 business["field_accuracy_denominator"], 4)
                self.assertEqual(original["end_to_end_field_recall_denominator"] -
                                 business["end_to_end_field_recall_denominator"], 4)
                self.assertEqual(original["field_accuracy_numerator"] -
                                 business["field_accuracy_numerator"], 0 if corrupt_evidence else 4)
                self.assertEqual(business["excluded_fields"], ["source.raw_text"])
                self.assertLess(business["field_accuracy"], 1)
                self.assertEqual(selected_metric(filtered, "fields", "opening", "source.page_numbers",
                                                 mode=mode)["field_accuracy"], 1)
            self.assertFalse(any(row["field"] == "source.raw_text" for row in filtered
                                 if row["aggregation"] == "project_micro" and row["field"]))

    def test_scoped_gold_retains_full_gold_json_paths_and_source_evidence(self):
        origins = gold_scope_origins(json.loads(GOLD.read_bytes()))
        self.assertEqual(len(origins), 20)
        self.assertEqual(origins[0], {
            "hardware_set_ref": "41",
            "full_gold_path": "/hardware_sets/40",
            "scoped_gold_path": "/hardware_sets/0",
        })
        self.assertEqual(origins[-1]["full_gold_path"], "/hardware_sets/59")
        self.assertEqual(origins[-1]["scoped_gold_path"], "/hardware_sets/19")
        checks = evidence_checks(json.loads(normalize_v1(gold_subset()).canonical_bytes))
        self.assertEqual((checks["set_42_opening_tag"], checks["set_42_opening_pages"]),
                         ("137", [24]))
        self.assertEqual((checks["set_54_group_count"], checks["set_54_group_150_pages"]),
                         (6, [[29]]))
        self.assertTrue(checks["page_31_threshold"])

    def test_artifact_is_independent_hash_checked_and_repeatable(self):
        original = schedule("Item #150")
        normalized = normalize_v1(original)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "canonical" / "pred_2.json"
            _write_canonical(path, normalized)
            self.assertEqual(original, schedule("Item #150"))
            self.assertEqual(normalized.canonical_bytes, path.read_bytes())
            audit = json.loads(path.with_suffix(".audit.json").read_bytes())
            self.assertEqual(audit["input_sha256"], sha256(original))
            self.assertEqual(audit["canonical_sha256"], sha256(path.read_bytes()))
            self.assertEqual(artifact_info(normalized)["transformed"], 1)
            _write_canonical(path, normalize_v1(original))
            with self.assertRaisesRegex(ValueError, "canonical_artifact_changed"):
                _write_canonical(path, normalize_v1(schedule("Item #151")))

    def test_gold_and_prediction_use_same_rule_before_literal_matching(self):
        raw_gold, raw_pred = schedule("150"), schedule("ITEM #150")
        gold = normalize_v1(raw_gold).canonical_bytes
        pred = normalize_v1(raw_pred).canonical_bytes
        self.assertEqual(json.loads(gold)["hardware_sets"][0]["opening_groups"][0]["item_ref"], "150")
        self.assertEqual(json.loads(pred)["hardware_sets"][0]["opening_groups"][0]["item_ref"], "150")
        self.assertEqual(artifact_info(normalize_v1(raw_gold))["already_canonical"], 1)
        with tempfile.TemporaryDirectory() as temp:
            gold_path, pred_path = Path(temp) / "gold.json", Path(temp) / "pred.json"
            gold_path.write_bytes(gold)
            pred_path.write_bytes(pred)
            run = evaluate([ProjectSpec(project_id="sample", gold=str(gold_path),
                                        predicted=str(pred_path))])
        groups = [row for row in run[1] if row["aggregation"] == "project_micro"
                  and row["mode"] == "strict" and row["metric"] == "entities"
                  and row["entity_type"] == "opening_group"]
        self.assertEqual(groups[0]["f1"], 1)


if __name__ == "__main__":
    unittest.main()
