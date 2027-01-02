import json
import tempfile
import unittest
from pathlib import Path

from schedule_normalization.test_v1 import schedule

from .__main__ import main


class CanonicalCLI(unittest.TestCase):
    def test_default_scores_canonical_pair_and_preserves_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gold, pred = root / "gold.json", root / "pred.json"
            gold.write_bytes(schedule("Item #38"))
            pred.write_bytes(schedule("#38"))
            flags = ["--gold", str(gold), "--predicted", str(pred),
                     "--project", "test", "--output", str(root / "eval")]
            self.assertEqual(main(flags), 0)
            output = root / "eval"
            row = json.loads((output / "eval_runs.json").read_bytes())[0]["projects"][0]
            paths = [Path(row[side]["path"]) for side in ("gold", "predicted")]
            for path in paths:
                group = json.loads(path.read_bytes())["hardware_sets"][0]["opening_groups"][0]
                self.assertEqual(group["item_ref"], "38")
                self.assertEqual(len(json.loads(path.with_suffix(".audit.json").read_bytes())["transformations"]), 1)
            metrics = [json.loads(line) for line in (output / "eval_metrics.jsonl").read_text().splitlines()]
            groups = next(row for row in metrics if row["aggregation"] == "project_micro"
                          and row["mode"] == "strict" and row["metric"] == "entities"
                          and row["entity_type"] == "opening_group")
            self.assertEqual(groups["f1"], 1)
            self.assertEqual(pred.read_bytes(), schedule("#38"))
            self.assertEqual(gold.read_bytes(), schedule("Item #38"))
