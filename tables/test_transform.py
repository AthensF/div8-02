import csv
import json
import re
import tempfile
import unittest
from copy import deepcopy
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from eval_run.inputs import load_input

from .export import NULL_TOKEN, export_tables, render_report
from .transform import TABLE_COLUMNS, Scope, reconcile, transform

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "eval_set/schemas/v1.0_hardware_sets.example.json"
PREDICTION = ROOT / "predicted_set/v1.0_bridgeport-1.json"
SCOPE = Scope("bridgeport", "bridgeport-door-hardware")


class TransformationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.source = self.directory / "input.json"
        self.document = json.loads(EXAMPLE.read_bytes())
        self.sets = self.document["hardware_sets"]

    def load(self):
        self.source.write_text(json.dumps(self.document), encoding="utf-8")
        return load_input(self.source, 49)

    def test_openings_and_groups_preserve_quantities_and_citations(self):
        result = transform(self.load(), SCOPE)
        self.assertEqual(result.reconciliation["counts"], {
            "hardware_sets": (2, 2),
            "tagged_openings": (2, 2),
            "opening_groups": (1, 1),
            "opening_references": (2, 2),
            "component_lines": (9, 9),
        })
        opens = result.tables["openings"]
        self.assertEqual([row["opening_tag"] for row in opens], ["107", "142", None])
        group = opens[-1]
        self.assertEqual(group["record_kind"], "GROUP")
        self.assertEqual(group["item_ref"], "451")
        self.assertEqual(group["range_raw"], "1-260(DINING)")
        self.assertEqual(group["group_quantity"], 260)
        self.assertEqual(group["source_page_numbers"], [49])
        self.assertEqual(group["source_json_path"], "/hardware_sets/1/opening_groups/0")
        self.assertEqual(result.reconciliation["group_quantities"],
                         [("ELEVATIONS", 1, 1, Decimal(260), Decimal(260))])
        self.assertEqual(result.tables["component_lines"][0]["quantity"], 6)
        self.assertEqual(result.tables["component_lines"][-3]["quantity"], 780)
        self.assertEqual(result.reconciliation["excluded_quantities"], 9)
        self.assertEqual(result.reconciliation["comparable_quantities"], [])

    def test_preserves_duplicate_occurrences_and_separates_variants(self):
        hinge = self.sets[0]["component_lines"][0]
        nrp = {**hinge, "product_specification": hinge["product_specification"] + " NRP"}
        second_set = self.sets[1]
        second_hinge = {
            **hinge, "hardware_set_ref": second_set["hardware_set_ref"],
            "source": {**hinge["source"], "page_numbers": second_set["source"]["page_numbers"]},
        }
        self.sets[0]["component_lines"] = [hinge, deepcopy(hinge), nrp]
        second_set["component_lines"] = [second_hinge]
        result = transform(self.load(), SCOPE)
        lines = result.tables["component_lines"]
        self.assertEqual(len({line["component_line_id"] for line in lines}), 4)
        self.assertEqual([line["line_ordinal"] for line in lines], [1, 2, 3, 1])
        self.assertEqual(lines[0]["component_id"], lines[1]["component_id"])
        self.assertEqual(lines[0]["component_id"], lines[3]["component_id"])
        self.assertNotEqual(lines[0]["component_id"], lines[2]["component_id"])
        self.assertEqual(result.reconciliation["component_statuses"], {"schedule_provisional": 2})
        self.assertEqual(result.reconciliation["recurring_components"], 1)
        self.assertEqual([row["quantity"] for row in result.tables["components"]], [Decimal(18), Decimal(6)])

    def test_unresolved_lines_are_not_grouped(self):
        line = self.sets[1]["component_lines"][-1]  # IVES 69 / 63 As Required.
        self.sets[0]["component_lines"] = []
        self.sets[1]["component_lines"] = [line, deepcopy(line)]
        result = transform(self.load(), SCOPE)
        components = result.tables["components"]
        self.assertEqual({row["identity_status"] for row in components}, {"unresolved"})
        self.assertEqual(len({row["component_id"] for row in components}), 2)
        self.assertEqual({row["product_specification"] for row in components}, {"IVES 69 / 63 As Required"})

    def test_ids_are_reproducible_and_respect_scope(self):
        self.sets[0]["component_lines"] = self.sets[0]["component_lines"][:2]
        self.sets[1]["component_lines"] = []
        first = self.sets[0]["component_lines"][0]
        first.update(manufacturer="IVE", product_code="050", product_specification="050 NRP")
        extraction = self.load()
        baseline = transform(extraction, SCOPE)
        self.assertEqual(baseline, transform(extraction, SCOPE))
        other_contexts = (
            replace(SCOPE, project_id="gerrard"),
            replace(SCOPE, document_ref="other-document"),
            replace(SCOPE, document_revision="IFC"),
            replace(SCOPE, extraction_run_id="independent-run"),
        )
        for context in other_contexts:
            with self.subTest(context=context):
                other = transform(extraction, context)
                self.assertNotEqual(baseline.scope["snapshot_id"], other.scope["snapshot_id"])
                self.assertNotEqual(baseline.tables["hardware_sets"][0]["hardware_set_id"],
                                    other.tables["hardware_sets"][0]["hardware_set_id"])
                self.assertEqual(baseline.tables["components"][0], other.tables["components"][0])
                self.assertNotEqual(baseline.tables["components"][1], other.tables["components"][1])
        self.source.write_bytes(self.source.read_bytes() + b"\n")
        other = transform(load_input(self.source), SCOPE)
        self.assertNotEqual(baseline.scope["snapshot_id"], other.scope["snapshot_id"])
        self.assertEqual(other.tables["components"][0]["product_code"], "050")

    def test_reconciliation_only_sums_compatible_quantities(self):
        a, b = self.sets
        a["quantity_basis"], b["quantity_basis"] = "PER_OPENING", "PER_SET"
        line = {**a["component_lines"][0], "quantity": 1.25, "quantity_unit": "EA"}
        a["component_lines"] = [line, {**line, "quantity": 0.75},
                                {**line, "quantity_unit": "PR"}, {**line, "quantity_unit": None}]
        b["component_lines"] = [{
            **line, "hardware_set_ref": b["hardware_set_ref"], "quantity": 2,
            "source": {**line["source"], "page_numbers": b["source"]["page_numbers"]},
        }]
        output = transform(self.load(), SCOPE)
        self.assertEqual(output.reconciliation["excluded_quantities"], 1)
        self.assertEqual({(basis, unit): (n, before, after)
                          for _, basis, unit, n, before, after in output.reconciliation["comparable_quantities"]}, {
            ("PER_OPENING", "EA"): (2, Decimal(2), Decimal(2)),
            ("PER_OPENING", "PR"): (1, Decimal("1.25"), Decimal("1.25")),
            ("PER_SET", "EA"): (1, Decimal(2), Decimal(2)),
        })
        component = output.tables["components"][0]
        self.assertIsNone(component["quantity"])
        report = render_report(output)
        self.assertIn("Conflicting explicit units", report)
        self.assertIn("Per-opening quantities mixed", report)

    def test_component_quantity_nulls_and_single_explicit_unit(self):
        a, b = self.sets
        line = a["component_lines"][0]
        a["quantity_basis"] = "PER_OPENING"
        a["component_lines"] = [
            {**line, "quantity": 1.25, "quantity_unit": "EA"},
            {**line, "quantity": 0.75},
            {**line, "quantity": None, "quantity_unit": "PR"},
            {**a["component_lines"][1], "quantity": None},
        ]
        b["component_lines"] = []
        result = transform(self.load(), SCOPE)
        first, second = result.tables["components"]
        self.assertEqual(first["quantity"], Decimal("2.00"))
        self.assertIsNone(second["quantity"])
        self.assertEqual(result.reconciliation["per_opening_component_sums"], [first["component_id"]])
        self.assertIn("only printed per-opening quantities", render_report(result))

    def test_component_quantity_suppresses_each_conflict_on_its_own(self):
        a, b = self.sets
        a["quantity_basis"], b["quantity_basis"] = "PER_OPENING", None
        line = {**a["component_lines"][0], "quantity_unit": "EA"}
        a["component_lines"] = [line]
        other = {
            **line, "hardware_set_ref": b["hardware_set_ref"],
            "source": {**line["source"], "page_numbers": b["source"]["page_numbers"]},
        }
        for basis, unit, reason in (
            (None, "EA", "Per-opening quantities mixed"),
            ("PER_OPENING", "PR", "Conflicting explicit units"),
        ):
            with self.subTest(basis=basis, unit=unit):
                b["quantity_basis"] = basis
                b["component_lines"] = [{**other, "quantity_unit": unit}]
                result = transform(self.load(), SCOPE)
                self.assertIsNone(result.tables["components"][0]["quantity"])
                self.assertIn(reason, render_report(result))

    def test_rejects_multiple_parents_without_losing_assignments(self):
        a, b = self.sets
        original = deepcopy(a["openings"][0])
        a["openings"][0]["hardware_set_refs"].append(b["hardware_set_ref"])
        with self.assertRaisesRegex(ValueError, "opening_hardware_sets"):
            transform(self.load(), SCOPE)
        a["openings"][0] = original
        b["openings"].append({
            **original, "hardware_set_refs": [b["hardware_set_ref"]], "source": b["source"],
        })
        with self.assertRaisesRegex(ValueError, "opening_hardware_sets"):
            transform(self.load(), SCOPE)

    def test_rejects_duplicate_ids_and_invalid_source(self):
        self.sets.append(deepcopy(self.sets[0]))
        with self.assertRaisesRegex(ValueError, "appears on 2 records"):
            transform(self.load(), SCOPE)
        self.sets.pop()
        self.sets[0]["component_lines"][0]["source"]["page_numbers"] = [50]
        with self.assertRaisesRegex(ValueError, r"/component_lines/0/source/page_numbers.*page count"):
            transform(self.load(), SCOPE)

    def test_reconciliation_rejects_broken_fk_and_quantity(self):
        extraction = self.load()
        result = transform(extraction, SCOPE)
        for column, value, message in (
            ("hardware_set_id", "missing", "invalid hardware_set_id"),
            ("component_id", "missing", "invalid component_id"),
            ("quantity", 100, "quantity differs"),
        ):
            with self.subTest(column=column):
                rows = deepcopy(result.tables)
                rows["component_lines"][0][column] = value
                with self.assertRaisesRegex(ValueError, message):
                    reconcile(extraction, rows, result.scope)
        result.tables["components"][0]["quantity"] += 1
        with self.assertRaisesRegex(ValueError, "quantity differs"):
            reconcile(extraction, result.tables, result.scope)

    def test_export_preserves_csv_null_empty_array_and_multiline(self):
        self.sets[0]["openings"][0]["notes"] = ""
        self.sets[0]["openings"][0]["dimensions"]["leaf_widths"] = []
        extraction = self.load()
        before = self.source.read_bytes()
        result = transform(extraction, SCOPE)
        first, second = self.directory / "a", self.directory / "b"
        export_tables(result, first)
        export_tables(result, second)
        for table, columns in TABLE_COLUMNS.items():
            name = f"{table}.csv"
            self.assertEqual((first / name).read_bytes(), (second / name).read_bytes())
            with (first / name).open(encoding="utf-8", newline="") as stream:
                reader = csv.DictReader(stream)
                self.assertEqual(tuple(reader.fieldnames), columns)
                rows = list(reader)
                self.assertEqual(len(rows), len(result.tables[table]))
                if table == "openings":
                    row = rows[0]
                    self.assertEqual(row["notes"], "")
                    self.assertEqual(row["group_quantity"], NULL_TOKEN)
                    self.assertEqual(json.loads(row["dimension_leaf_widths"]), [])
                    self.assertEqual(row["source_raw_text"], self.sets[0]["openings"][0]["source"]["raw_text"])
        self.assertEqual((first / "report.md").read_bytes(), (second / "report.md").read_bytes())
        with self.assertRaisesRegex(ValueError, "already exists"):
            export_tables(result, first)
        self.assertEqual(self.source.read_bytes(), before)

    def test_unrepresentable_null_token_does_not_publish_partial_export(self):
        self.sets[0]["component_lines"][0]["notes"] = NULL_TOKEN
        result = transform(self.load(), SCOPE)
        output = self.directory / "export"
        with self.assertRaisesRegex(ValueError, "reserved CSV null marker"):
            export_tables(result, output)
        self.assertFalse(output.exists())

    def test_ddl_column_order_matches_csv(self):
        ddl = (ROOT / "tables/schema.sql").read_text(encoding="utf-8")
        for table, expected in TABLE_COLUMNS.items():
            with self.subTest(table=table):
                body = re.search(rf"CREATE TABLE IF NOT EXISTS {table} \(\n(.*?)\n\);", ddl, re.S)[1]
                columns = [line.split()[0] for line in body.splitlines()
                           if not line.lstrip().startswith(("PRIMARY", "FOREIGN", "UNIQUE"))]
                self.assertEqual(tuple(columns), expected)

    @unittest.skipUnless(PREDICTION.is_file(), "Bridgeport prediction fixture not present")
    def test_bridgeport_prediction_reconciles(self):
        result = transform(load_input(PREDICTION, 49), SCOPE)
        self.assertEqual({name: len(rows) for name, rows in result.tables.items()}, {
            "hardware_sets": 90, "openings": 452, "component_lines": 731, "components": 165,
        })
        self.assertEqual(result.reconciliation["component_statuses"],
                         {"model_backed": 6, "schedule_provisional": 107, "unresolved": 52})
        self.assertEqual(result.reconciliation["excluded_quantities"], 731)
        self.assertEqual(result.reconciliation["recurring_components"], 71)
        self.assertEqual(result.reconciliation["summed_components"], 165)
        hinge, = (
            row for row in result.tables["components"]
            if row["product_specification"] == 'TA714 4 1/2" x 4" C26D'
        )
        self.assertEqual(hinge["quantity"], Decimal(2335))


if __name__ == "__main__":
    unittest.main()
