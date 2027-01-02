"""Pinned offline fixtures; these inputs are never registered for publication."""

import unittest
from collections import Counter

from eval_run.inputs import build_catalog
from marts.project import project
from relationalisation.artifact_validation import validate_artifact_bytes
from relationalisation.audit import reconcile
from relationalisation.project import project_document
from relationalisation.settings import ROOT

RUN = "A" * 32


class ProjectFixtures(unittest.TestCase):
    def test_projection_and_mart_isolation(self):
        cases = (
            ("hagerstown", "2f9d5a3a032621f6d4b2da62b370c4897f8c5078ea5dfb9293a52783eb359903",
             (44, 103, 0, 398), 44, 97, {"COMPLETE": 82, "UNKNOWN": 15}),
            ("gerrard", "e8884f99e8f0ed3497456cb496303aca7c096a0845e3bef6b18f8499ac80b78e",
             (35, 84, 0, 466), 52, 152, {"UNKNOWN": 152}),
        )
        seen = set()
        for name, sha, counts, supplied, dimension_count, statuses in cases:
            with self.subTest(name=name):
                path = ROOT / "eval_set" / name / f"v1.0_eval_{name}.json"
                fixture = validate_artifact_bytes(path.read_bytes(), sha)
                artifact = f"test_{name}"
                projected = project_document(fixture.document, artifact, RUN, sha)
                sets, openings, groups, lines = projected.values()
                self.assertEqual(tuple(map(len, (sets, openings, groups, lines))), counts)
                catalog, valid = build_catalog(fixture.schedule.model_dump(mode="json"))
                self.assertTrue(valid)
                self.assertEqual(catalog.issues, [])
                reconcile(fixture, artifact, RUN, projected)
                self.assertEqual(sum(line["provided_by"] is not None for line in lines), supplied)
                dims, facts = project(artifact, RUN, sha, sets, openings, lines)
                self.assertEqual(len(dims), dimension_count)
                self.assertEqual(Counter(row["quantity_status"] for row in facts), statuses)
                self.assertEqual(sum(row["component_line_count"] for row in facts), counts[-1])
                ids = {row["component_id"] for row in dims}
                self.assertTrue(ids.isdisjoint(seen))
                seen.update(ids)
                if name == "hagerstown":
                    self.assertIn("001", {row["opening_tag"] for row in openings})
                    self.assertEqual(sum(row["takeoff_quantity"] for row in facts
                                         if row["quantity_unit"] == "EA"), 1202)
                else:
                    self.assertIn("AL 01", {row["hardware_set_ref"] for row in sets})
                    self.assertTrue(all(row["takeoff_quantity"] is None for row in facts))


    def test_hagerstown_reviewed_revision_preserves_inventory(self):
        path = ROOT / "eval_set/hagerstown/v1.1_eval_hagerstown_reviewed.json"
        fixture = validate_artifact_bytes(
            path.read_bytes(), "010b8ceec38d516c25c5f808e2a7bd3bfc92f55b04fe4e8f3f92634d3562b6a9"
        )
        document = fixture.document
        self.assertEqual(len(document["hardware_sets"]), 44)
        self.assertEqual(sum(len(item["component_lines"]) for item in document["hardware_sets"]), 398)
        corrected = [
            item["hardware_set_ref"]
            for item in document["hardware_sets"]
            for line in item["component_lines"]
            if line["component_description"] == "COVER PLATE"
            and line["product_specification"] == "DOGGING KIT-LDK-98"
            and line["product_code"] == "DOGGING KIT-LDK-98"
        ]
        self.assertEqual(corrected, ["X01", "X05"])

