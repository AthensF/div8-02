"""Guards for scoped Bridgeport reporting without model or Snowflake access."""

import unittest

from eval_run.batch_comparison import (
    assignment_metrics, gold_subset, group_collisions, load_experiments, sha256, successful_calls,
)
from eval_run.test_evaluator import group, hardware_set, opening, schedule


class BatchComparisonTests(unittest.TestCase):
    def test_gold_is_scoped_without_changing_full_source(self):
        from eval_run.batch_comparison import GOLD, GOLD_SHA256, REFS
        from eval_run.inputs import load_json

        original = GOLD.read_bytes()
        scoped = load_json(gold_subset())
        self.assertEqual(sha256(original), GOLD_SHA256)
        self.assertEqual([item["hardware_set_ref"] for item in scoped["hardware_sets"]], REFS)
        self.assertEqual(sum(len(item["openings"]) for item in scoped["hardware_sets"]), 201)
        self.assertEqual(original, GOLD.read_bytes())

    def test_detection_is_separate_from_set_assignment(self):
        gold = schedule(hardware_set(), hardware_set("B", openings=[]))
        moved = schedule(hardware_set(openings=[]), hardware_set("B", openings=[opening(ref="B")]))
        result = assignment_metrics(gold, moved)
        self.assertEqual(result["detection_f1"], 1)
        self.assertEqual(result["assignment_accuracy"], 0)
        self.assertEqual(result["end_to_end_assigned_recall"], 0)
        self.assertEqual(result["moved"], [("001", "A", "B")])
        self.assertEqual(result["missing_tags"], [])
        self.assertEqual(result["unexpected_tags"], [])
        self.assertEqual(assignment_metrics(gold, gold)["assignment_accuracy"], 1)
        missing = assignment_metrics(gold, schedule(hardware_set(openings=[opening("002")])))
        self.assertEqual((missing["missing_tags"], missing["unexpected_tags"]), (["001"], ["002"]))

    def test_collision_inventory_is_set_scoped(self):
        document = schedule(hardware_set(opening_groups=[group("150"), group("Item #150")]),
                            hardware_set("B", openings=[], opening_groups=[group("150")]))
        collisions = group_collisions(document, "gold")
        self.assertEqual(len(collisions), 1)
        self.assertEqual(collisions[0]["set"], "A")
        self.assertEqual(collisions[0]["raw_ids"], ["150", "Item #150"])

    def test_usage_counts_only_fresh_calls_and_nulls_are_not_zero(self):
        fresh = {
            "reused_from": None, "usage": {"input_tokens": 12, "output_tokens": 5},
            "raw_json_bytes": 9, "validated_json_bytes": 10, "elapsed_seconds": 2.25,
            "status": "succeeded",
        }
        reused = {**fresh, "reused_from": "older", "usage": None}
        reports = [{"batches": [fresh], "wall_seconds": 4.0},
                   {"batches": [reused], "wall_seconds": 1.0}]
        stats = successful_calls(reports)
        self.assertEqual(stats["calls"], 1)
        self.assertEqual(stats["usage"]["input_tokens"], 12)
        self.assertIsNone(stats["usage"]["cached_input_tokens"])
        self.assertEqual(stats["provider_seconds"], 2.25)
        self.assertEqual(stats["validated_json_bytes"], 10)

    def test_missing_experiments_cannot_appear_successful(self):
        with self.assertRaises(ValueError):
            load_experiments({})


if __name__ == "__main__":
    unittest.main()
