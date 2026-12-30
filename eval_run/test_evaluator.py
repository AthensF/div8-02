import copy
import json
import tempfile
import unittest
from pathlib import Path

from eval_run.inputs import build_catalog, load_input
from eval_run.matching import IdentifierCollision, canonical_group_ref
from eval_run.normalization import Profile
from eval_run.report import generate_report
from eval_run.runner import ProjectSpec, evaluate, write_results


def source(text):
    return {"page_numbers": [1], "raw_text": text}


def component(ref="A", code="H01", spec="H01 NRP", text="3 Hinge H01 NRP", **attributes):
    return {
        "hardware_set_ref": ref, "quantity": 3, "quantity_unit": None,
        "component_description": "Hinge", "manufacturer": None, "product_code": code,
        "product_specification": spec, "size": None, "finish": None, "provided_by": None,
        "notes": None, "source": source(text), **attributes,
    }


def opening(tag="001", ref="A", **attributes):
    return {
        "opening_tag": tag, "hardware_set_refs": [ref], "description": "Main Entrance",
        "opening_type": "SINGLE", "handing": "RHR", "dimensions": None,
        "door_material": "HM", "frame_material": "HM", "notes": None,
        "source": source(tag), **attributes,
    }


def group(item="41", **attributes):
    return {
        "item_ref": item, "quantity": 4, "group_type": "SINGLE_DOORS", "range_raw": "1-4",
        "description": "Typical", "handing": None, "dimensions": None,
        "door_material": "WD", "frame_material": "HM", "source": source(item), **attributes,
    }


def hardware_set(ref="A", **attributes):
    return {
        "hardware_set_ref": ref, "hardware_set_label": f"Set {ref}", "description": None,
        "fire_rating_raw": None, "quantity_basis": None, "operational_description": None,
        "notes": None, "source": source(ref), "openings": [opening(ref=ref)],
        "opening_groups": [], "component_lines": [component(ref=ref)], **attributes,
    }


def schedule(*sets):
    return {"hardware_sets": list(sets)}


def dimensions(width, unit):
    return {
        "width": width, "leaf_widths": None, "height": None, "thickness": None,
        "unit": unit, "raw_text": f"{width} {unit}",
    }


class EvaluatorTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.gold = self.directory / "gold.json"
        self.pred = self.directory / "pred.json"

    def evaluate(self, gold, predicted, profile=None, matching_mode="baseline"):
        self.gold.write_text(json.dumps(gold), encoding="utf-8")
        self.pred.write_text(json.dumps(predicted), encoding="utf-8")
        project = ProjectSpec(project_id="fixture", gold=str(self.gold), predicted=str(self.pred))
        return evaluate([project], profile, matching_mode)

    @staticmethod
    def metric(results, kind=None, mode="normalized", metric="entities", field=None, aggregation="overall_micro"):
        return next(
            row for row in results[1]
            if row["mode"] == mode and row["metric"] == metric and row.get("entity_type") == kind
            and row.get("field") == field and row["aggregation"] == aggregation
        )

    @staticmethod
    def field_result(results, kind, field, mode="normalized", match_status="matched"):
        return next(
            row for row in results[3]
            if row["mode"] == mode and row["entity_type"] == kind
            and row["field"] == field and row["match_status"] == match_status
        )

    def test_identical_valid_dataset_is_perfect_and_repeatable(self):
        gold = schedule(hardware_set(opening_groups=[group()]))
        results = self.evaluate(gold, gold)
        rerun = self.evaluate(gold, gold)
        self.assertEqual(results[0]["eval_run_id"], rerun[0]["eval_run_id"])
        self.assertEqual(results[1:], rerun[1:])
        self.assertTrue(results[0]["projects"][0]["gold"]["contract_valid"])
        for mode in ("strict", "normalized"):
            self.assertEqual(self.metric(results, mode=mode)["f1"], 1)
            field_metric = self.metric(results, mode=mode, metric="fields")
            self.assertEqual(field_metric["field_accuracy"], 1)
            self.assertEqual(field_metric["end_to_end_field_recall"], 1)
        write_results(self.directory / "output", *results)
        self.assertEqual(len(list((self.directory / "output").iterdir())), 5)
        self.assertEqual(json.loads(self.gold.read_text()), gold)

    def test_array_order_is_irrelevant_for_entities_and_normalized_relationships(self):
        gold = schedule(
            hardware_set(
                openings=[opening(hardware_set_refs=["A", "B"]), opening("002")],
                component_lines=[component(), component(code="H02", spec="H02", text="1 Hinge H02")],
            ),
            hardware_set("B", openings=[opening("003", "B")]),
        )
        pred = copy.deepcopy(gold)
        first = pred["hardware_sets"][0]
        first["openings"][0]["hardware_set_refs"].reverse()
        first["openings"].reverse()
        first["component_lines"].reverse()
        pred["hardware_sets"].reverse()
        results = self.evaluate(gold, pred)
        for mode in ("strict", "normalized"):
            self.assertEqual(self.metric(results, mode=mode)["f1"], 1)
        self.assertEqual(self.metric(results, metric="fields")["field_accuracy"], 1)
        self.assertLess(self.metric(results, mode="strict", metric="fields")["field_accuracy"], 1)

    def test_missing_entity_reduces_end_to_end_recall(self):
        gold = schedule(hardware_set(openings=[opening("1"), opening("2")]))
        pred = schedule(hardware_set(openings=[opening("1")]))
        results = self.evaluate(gold, pred)
        self.assertEqual(self.metric(results, "opening")["false_negatives"], 1)
        row = self.metric(results, "opening", metric="fields", field="description")
        self.assertEqual(row["field_accuracy"], 1)
        self.assertEqual(row["end_to_end_field_recall"], 0.5)
        self.assertEqual(self.field_result(results, "opening", "description", match_status="missing")["reason"], "gold_entity_unmatched")

    def test_unexpected_entities_and_equal_count_wrong_entities(self):
        gold = schedule(hardware_set(openings=[opening("1")]))
        pred = schedule(hardware_set(openings=[opening("2")]))
        result = self.metric(self.evaluate(gold, pred), "opening")
        self.assertEqual(result["absolute_difference"], 0)
        self.assertEqual((result["true_positives"], result["false_positives"], result["false_negatives"]), (0, 1, 1))
        self.assertEqual(result["f1"], 0)

    def test_field_errors_with_correct_entity_counts(self):
        gold = schedule(hardware_set())
        pred = schedule(hardware_set(openings=[opening(door_material="WD")], component_lines=[component(quantity=4)]))
        result = self.evaluate(gold, pred)
        self.assertEqual(self.metric(result)["f1"], 1)
        self.assertEqual(self.field_result(result, "opening", "door_material")["outcome"], "incorrect")
        self.assertEqual(self.field_result(result, "component_line", "quantity")["outcome"], "incorrect")

    def test_report_links_to_each_input_at_its_own_field_line(self):
        gold = schedule(hardware_set(openings=[opening("A1"), opening("A2")]))
        pred = schedule(hardware_set(openings=[opening("A2", description="Side Entrance"), opening("A1")]))
        self.gold.write_text(json.dumps(gold, indent=2), encoding="utf-8")
        self.pred.write_text(json.dumps(pred, indent=2), encoding="utf-8")
        project = ProjectSpec(project_id="fixture", gold=str(self.gold), predicted=str(self.pred))
        report = generate_report(*evaluate([project]), self.directory / "reports")
        audit_row = next(line for line in report.splitlines() if line.startswith("| opening | A2 |"))
        self.assertIn("[gold JSON](../gold.json)", report)
        self.assertIn("[predicted JSON](../pred.json)", report)
        for path, tag, value in ((self.gold, "A2", "Main Entrance"), (self.pred, "A2", "Side Entrance")):
            source_lines = path.read_text().splitlines()
            tag_line = next(i for i, line in enumerate(source_lines) if f'"opening_tag": "{tag}"' in line)
            field_line = next(
                index + 1 for index in range(tag_line, len(source_lines))
                if f'"description": "{value}"' in source_lines[index]
            )
            self.assertIn(f"](../{path.name}#L{field_line})", audit_row)

    def test_wrong_set_assignment_matches_opening_but_fails_relationships(self):
        gold = schedule(hardware_set(), hardware_set("B", openings=[]))
        pred = schedule(hardware_set(openings=[]), hardware_set("B", openings=[opening(ref="B")]))
        result = self.evaluate(gold, pred)
        self.assertEqual(self.metric(result, "opening")["f1"], 1)
        for field in ("parent_hardware_set_ref", "hardware_set_refs"):
            self.assertEqual(self.field_result(result, "opening", field)["outcome"], "incorrect")

    def test_moved_component_is_unmatched_on_both_sides(self):
        gold = schedule(hardware_set(), hardware_set("B", openings=[], component_lines=[]))
        pred = schedule(
            hardware_set(component_lines=[]),
            hardware_set("B", openings=[], component_lines=[component(ref="B")]),
        )
        results = self.evaluate(gold, pred)
        metric = self.metric(results, "component_line")
        self.assertEqual((metric["true_positives"], metric["false_positives"], metric["false_negatives"]), (0, 1, 1))
        moved = next(
            row for row in results[2]
            if row["entity_type"] == "component_line" and row["match_status"] == "missing"
        )
        self.assertEqual(moved["possible_parent_mismatch"]["other_parent_id"], "B")

    def test_group_is_one_entity_and_quantity_is_a_field(self):
        gold = schedule(hardware_set(opening_groups=[group()]))
        pred = schedule(hardware_set(opening_groups=[group(quantity=2)]))
        result = self.evaluate(gold, pred)
        self.assertEqual(self.metric(result, "opening_group")["true_positives"], 1)
        self.assertEqual(self.field_result(result, "opening_group", "quantity")["outcome"], "incorrect")

    def test_group_alias_does_not_change_literal_fields_or_opening_matching(self):
        gold = schedule(hardware_set(opening_groups=[group("150")]), hardware_set("B", openings=[]))
        pred = schedule(hardware_set(openings=[], opening_groups=[group("Item #150")]),
                        hardware_set("B", openings=[opening(ref="B")]))
        baseline = self.evaluate(gold, pred)
        alias = self.evaluate(gold, pred, matching_mode="alias")
        relationship = self.evaluate(gold, pred, matching_mode="relationship")
        self.assertEqual(self.metric(baseline, "opening_group")["f1"], 0)
        for result in (alias, relationship):
            self.assertEqual(self.metric(result, "opening_group")["f1"], 1)
            self.assertEqual(self.field_result(result, "opening_group", "item_ref")["outcome"], "incorrect")
        self.assertEqual(self.metric(baseline, "opening")["f1"], self.metric(alias, "opening")["f1"])
        self.assertEqual(self.metric(alias, "opening")["f1"], 1)
        self.assertEqual(self.field_result(alias, "opening", "parent_hardware_set_ref")["outcome"], "incorrect")
        self.assertEqual(self.metric(relationship, "opening")["f1"], 0)
        self.assertEqual(len({result[0]["eval_run_id"] for result in (baseline, alias, relationship)}), 3)

    def test_aliases_are_symmetric_set_scoped_and_preserve_leading_zeroes(self):
        self.assertEqual(canonical_group_ref("Item #0150"), "0150")
        self.assertNotEqual(canonical_group_ref("Item #0150"), canonical_group_ref("150"))
        gold = schedule(hardware_set(opening_groups=[group("Item #0150")]),
                        hardware_set("B", openings=[], opening_groups=[group("150")]))
        pred = schedule(hardware_set(opening_groups=[group("0150")]),
                        hardware_set("B", openings=[], opening_groups=[group("Item #150")]))
        alias = self.evaluate(gold, pred, matching_mode="alias")
        self.assertEqual(self.metric(alias, "opening_group")["f1"], 1)
        self.assertEqual(self.metric(self.evaluate(gold, pred), "opening_group")["f1"], 0)
        pred["hardware_sets"][1]["opening_groups"][0]["item_ref"] = "Item #0150"
        self.assertLess(self.metric(self.evaluate(gold, pred, matching_mode="alias"), "opening_group")["f1"], 1)

    def test_alias_collisions_are_explicit_and_baseline_still_runs(self):
        gold = schedule(hardware_set(opening_groups=[group("150"), group("Item #150")]))
        pred = schedule(hardware_set(opening_groups=[group("150")]))
        self.assertIsNotNone(self.metric(self.evaluate(gold, pred), "opening_group"))
        with self.assertRaises(IdentifierCollision) as error:
            self.evaluate(gold, pred, matching_mode="alias")
        self.assertEqual(error.exception.collisions[0]["side"], "gold")
        self.assertEqual(error.exception.collisions[0]["json_paths"],
                         ["/hardware_sets/0/opening_groups/0", "/hardware_sets/0/opening_groups/1"])
        gold["hardware_sets"][0]["opening_groups"] = [group("150")]
        pred["hardware_sets"][0]["opening_groups"] = [group("150"), group("Item #150")]
        with self.assertRaises(IdentifierCollision) as error:
            self.evaluate(gold, pred, matching_mode="relationship")
        self.assertEqual(error.exception.collisions[0]["side"], "predicted")

    def test_alias_group_is_scoped_even_when_item_exists_in_another_set(self):
        gold = schedule(hardware_set(opening_groups=[group("150")]),
                        hardware_set("B", openings=[], opening_groups=[]))
        pred = schedule(hardware_set(opening_groups=[]),
                        hardware_set("B", openings=[], opening_groups=[group("Item #150")]))
        for mode in ("alias", "relationship"):
            result = self.metric(self.evaluate(gold, pred, matching_mode=mode), "opening_group")
            self.assertEqual((result["true_positives"], result["false_positives"], result["false_negatives"]),
                             (0, 1, 1))

    def test_relationship_opening_key_collision_does_not_affect_other_views(self):
        gold = schedule(hardware_set(openings=[opening("001"), opening("001")]))
        pred = schedule(hardware_set(openings=[opening("001")]))
        self.assertIsNotNone(self.metric(self.evaluate(gold, pred, matching_mode="alias"), "opening"))
        with self.assertRaises(IdentifierCollision) as error:
            self.evaluate(gold, pred, matching_mode="relationship")
        self.assertEqual(error.exception.collisions[0]["entity_type"], "opening")

    def test_relationship_only_does_not_normalize_group_ids(self):
        gold = schedule(hardware_set(opening_groups=[group("150")]),
                        hardware_set("B", openings=[]))
        pred = schedule(hardware_set(openings=[], opening_groups=[group("Item #150")]),
                        hardware_set("B", openings=[opening(ref="B")]))
        result = self.evaluate(gold, pred, matching_mode="relationship_only")
        self.assertEqual(self.metric(result, "opening_group")["f1"], 0)
        self.assertEqual(self.metric(result, "opening")["f1"], 0)
        self.assertEqual(self.metric(self.evaluate(gold, pred, matching_mode="relationship"), "opening_group")["f1"], 1)

    def test_duplicate_component_occurrences_keep_surplus(self):
        gold = schedule(hardware_set(component_lines=[component(), component()]))
        pred = schedule(hardware_set())
        result = self.metric(self.evaluate(gold, pred), "component_line")
        self.assertEqual((result["true_positives"], result["false_positives"], result["false_negatives"]), (1, 0, 1))

    def test_duplicate_models_are_disambiguated_by_specification(self):
        gold = schedule(hardware_set(component_lines=[
            component(spec="left", text="left source"),
            component(spec="right", text="right source"),
        ]))
        pred = schedule(hardware_set(component_lines=[
            component(spec="right", text="rewritten right", quantity=1),
            component(spec="left", text="rewritten left", quantity=2),
        ]))
        results = self.evaluate(gold, pred)
        self.assertEqual(self.metric(results, "component_line")["f1"], 1)
        self.assertTrue(all(
            row["matching_method"] == "product_specification"
            for row in results[2] if row["entity_type"] == "component_line"
        ))

    def test_ambiguous_candidates_are_not_paired_by_position(self):
        gold = schedule(hardware_set(component_lines=[
            component(spec="first unknown", text="g1"),
            component(spec="second unknown", text="g2"),
        ]))
        pred = schedule(hardware_set(component_lines=[
            component(spec="predicted first", text="p1"),
            component(spec="predicted second", text="p2"),
        ]))
        results = self.evaluate(gold, pred)
        row = self.metric(results, "component_line")
        self.assertEqual((row["true_positives"], row["false_positives"], row["false_negatives"]), (0, 2, 2))
        self.assertEqual(row["ambiguous_entities"], 4)
        first = next(row for row in results[2] if row["entity_type"] == "component_line")
        self.assertEqual(len(first["candidate_paths"]), 2)
        recall = self.metric(results, "component_line", metric="fields", field="quantity")
        self.assertEqual(recall["end_to_end_field_recall"], 0)

    def test_numeric_equivalence_reports_both_profiles(self):
        gold = schedule(hardware_set())
        pred = schedule(hardware_set(component_lines=[component(quantity=3.0)]))
        result = self.evaluate(gold, pred)
        self.assertEqual(self.field_result(result, "component_line", "quantity", "strict")["outcome"], "incorrect")
        normalized = self.field_result(result, "component_line", "quantity")
        self.assertEqual(normalized["outcome"], "correct")
        self.assertIsInstance(normalized["predicted_value"], float)
        self.assertIsInstance(normalized["predicted_normalized"], int)

    def test_null_missing_empty_and_zero_are_distinct(self):
        gold = schedule(hardware_set(component_lines=[component(quantity=0, notes=None)]))
        pred = copy.deepcopy(gold)
        child = pred["hardware_sets"][0]["component_lines"][0]
        del child["notes"]
        child["finish"] = ""
        child["quantity"] = None
        results = self.evaluate(gold, pred)
        self.assertFalse(results[0]["projects"][0]["predicted"]["pydantic_valid"])
        notes = self.field_result(results, "component_line", "notes")
        self.assertEqual((notes["gold_state"], notes["predicted_state"]), ("null", "missing"))
        self.assertEqual(notes["outcome"], "missing_from_prediction")
        self.assertEqual(self.field_result(results, "component_line", "finish")["outcome"], "unexpectedly_populated")
        self.assertEqual(self.field_result(results, "component_line", "quantity")["outcome"], "missing_from_prediction")

    def test_unit_conversion_is_opt_in_and_identifiers_preserve_case(self):
        gold = schedule(hardware_set(openings=[opening(dimensions=dimensions(1, "in"))]))
        pred = schedule(hardware_set(openings=[opening(dimensions=dimensions(25.4, "mm"))]))
        self.assertEqual(self.field_result(self.evaluate(gold, pred), "opening", "dimensions.width")["outcome"], "ambiguous")
        results = self.evaluate(gold, pred, Profile(convert_dimension_units=True))
        self.assertEqual(self.field_result(results, "opening", "dimensions.width")["outcome"], "correct")
        pred["hardware_sets"][0]["openings"][0]["opening_tag"] = "001A"
        self.assertEqual(self.metric(self.evaluate(gold, pred), "opening")["f1"], 0)

    def test_invalid_relationships_and_schema_keep_inventory(self):
        document = schedule(hardware_set(
            openings=[opening(hardware_set_refs=["Z"], source={"page_numbers": [2], "raw_text": "Door"})],
            component_lines=[component(ref="Z"), 123],
        ))
        document["hardware_sets"][0]["unexpected"] = True
        catalog, valid = build_catalog(document, pdf_page_count=1)
        self.assertFalse(valid)
        self.assertEqual(len(catalog.entities["component_line"]), 2)
        codes = {issue["code"] for issue in catalog.issues}
        self.assertTrue({
            "schema_extra_forbidden", "opening_parent_missing", "dangling_opening_references",
            "component_parent_mismatch", "page_out_of_bounds", "child_pages_outside_parent",
        } <= codes)

    def test_invalid_json_returns_unavailable_without_fabricated_counts(self):
        self.gold.write_text(json.dumps(schedule(hardware_set())), encoding="utf-8")
        self.pred.write_text('{"hardware_sets":[],"hardware_sets":[]}', encoding="utf-8")
        self.assertFalse(load_input(self.pred).json_valid)
        project = ProjectSpec(project_id="fixture", gold=str(self.gold), predicted=str(self.pred))
        results = evaluate([project])
        metric = self.metric(results, "hardware_set", aggregation="project_micro")
        self.assertEqual(metric["gold_count"], 1)
        self.assertIsNone(metric["predicted_count"])
        self.assertIsNone(metric["false_negatives"])
        self.assertEqual(results[2][0]["match_status"], "unavailable")

    def test_quantity_totals_require_shared_explicit_basis_and_unit(self):
        gold = schedule(hardware_set(
            quantity_basis="PER_OPENING",
            openings=[opening("01"), opening("02")],
            component_lines=[component(quantity_unit="EA")],
        ))
        pred = schedule(hardware_set(
            quantity_basis="PER_OPENING",
            component_lines=[component(quantity=4, quantity_unit="EA")],
        ))
        result = self.evaluate(gold, pred)
        quantity = next(row for row in result[1] if row["metric"] == "component_quantity")
        self.assertEqual((quantity["gold_quantity"], quantity["predicted_quantity"]), (3, 4))
        self.assertTrue(quantity["comparable"])
        pred["hardware_sets"][0]["quantity_basis"] = "PER_SET"
        result = self.evaluate(gold, pred)
        self.assertTrue(all(not row["comparable"] for row in result[1] if row["metric"] == "component_quantity"))

    def test_project_and_entity_macros_have_equal_member_weight(self):
        self.gold.write_text(json.dumps(schedule(hardware_set())), encoding="utf-8")
        self.pred.write_text(json.dumps(schedule()), encoding="utf-8")
        specs = [
            ProjectSpec(project_id="first", gold=str(self.gold), predicted=str(self.gold)),
            ProjectSpec(project_id="second", gold=str(self.gold), predicted=str(self.pred)),
        ]
        result = evaluate(specs)
        self.assertAlmostEqual(self.metric(result)["f1"], 2 / 3)
        self.assertEqual(self.metric(result, aggregation="project_macro")["f1"], 0.5)
        self.assertAlmostEqual(self.metric(result, aggregation="entity_macro")["f1"], 2 / 3)


if __name__ == "__main__":
    unittest.main()
