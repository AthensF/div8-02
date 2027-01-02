import unittest
from pathlib import Path
from unittest.mock import Mock

from .discovery import discover, inspect_pdf
from .markdown_integrity import repair

HEADING = "Hardware Group No. 005B"
LEAD = "Provide each PR door(s) with the following:"
ROW = "|Hardw|are Gr|NOTE:<br>oup No. 005B|Retain seal|"
FOLLOWING = "|Provid|e each|PR door(s) with the following:|"


def check(rows, native):
    source = f"<!-- PDF page 1 -->\n# Set #04\n1 Lock\n{rows}\n|1|Closer|\n"
    report = discover(source, 1, text_headings={1: {HEADING}})
    return source, repair(source, {1: native}, report)


class MarkdownIntegrity(unittest.TestCase):
    def test_header_requires_matching_format_and_legend_evidence(self):
        preamble = ("<!-- PDF page 1 -->\n# B. Finish List\n\n|Code|Description|\n|---|---|\n|F|Silver|\n"
                    "# C. Manufacturer List\n\n|Code|Name|\n|---|---|\n|M|Maker|\n")
        table = "|1 Lock|ABC|F|M|\n|---|---|---|---|\n|2 Stops|DEF|F|M|\n"
        source = preamble + "# Set #12\n" + table
        for text in (source.replace("Set #12", "Heading #12"),
                     source.replace("Set #12", "Hardware Group No. 12"),
                     source.replace("|F|M|", "|M|F|"),
                     source.replace("|M|Maker|", "|X|Other|"),
                     source.replace("|2 Stops|", "|2|Stops|"),
                     source.replace(table, "|Qty Description|Catalog|Finish|Mfr|\n|---|---|---|---|\n"
                                    "|1 Lock|ABC|F|M|\n|2 Stops|DEF|F|M|\n")):
            with self.subTest(text=text):
                self.assertEqual(repair(text, {}, discover(text, 1), [Mock()])[0], text)
        derived, audit = repair(source, {}, discover(source, 1), [Mock()])
        self.assertIn("|Quantity and Description|Catalog Number|Finish|Manufacturer|\n"
                      "|---|---|---|---|\n|1 Lock|ABC|F|M|\n|2 Stops|DEF|F|M|", derived)
        self.assertEqual(audit["edits"][0]["annotation"]["ref"], "12")

    def test_unverified_set_boundary_cannot_borrow_another_sets_table(self):
        source = ("<!-- PDF page 1 -->\n# Set #06\n1 Lock A 2 Pull B 3 Stop C\n"
                  "# Set #07\n|1|Latch|D|||\n")
        page = Mock()
        page.search_for.side_effect = [[Mock(y1=20)], []]
        result, audit = repair(source, {}, discover(source, 1), [page])
        self.assertEqual(result, source)
        self.assertEqual([t["decision"] for t in audit["tables"]], ["REVIEW", "KEEP"])
        page.find_tables.assert_not_called()

    def test_native_tables_preserve_set_boundaries_and_empty_cells(self):
        pdf = next((Path(__file__).resolve().parents[1] / "eval_set/gerrard").glob("*.pdf"), None)
        if pdf is None:
            self.skipTest("Gerrard PDF unavailable")
        report, original, derived = inspect_pdf(pdf)
        self.assertEqual(report["status"], "READY")
        decisions = {t["ref"]: t for t in report["integrity"]["tables"]}
        self.assertEqual(decisions["AL 01"]["decision"], "KEEP")
        for ref, count, order in (("06", 17, "ordered"), ("07", 8, "ordered"), ("13", 12, "detached")):
            table = decisions[ref]
            self.assertEqual((table["decision"], table["native_rows"], table["reason"]),
                             ("RECOVER", count, order))
        self.assertIn('|4|Hinge(s)|BB1199 5" x 4" NRP|US32D|HA|', derived)
        annotations = {e["annotation"]["ref"]: e["annotation"]["header"]
                       for e in report["integrity"]["edits"] if "annotation" in e}
        self.assertEqual(annotations["13"], "|Quantity|Description|Catalog Number|Finish|Manufacturer|")
        self.assertIn(annotations["13"] + '\n|---|---|---|---|---|\n|2|Hinge(s)|BB1279 4 1/2" x 4" NRP|US32D|HA|',
                      derived)
        for ref, door in (("28", "D161"), ("29", "D168")):
            self.assertIn(f"# Set #{ref}\n\nDoors: {door}\n\n{annotations[ref]}\n|---|---|---|---|\n"
                          "|3 Hinge(s)|", derived)
        mismatch = original.replace("Set #29<br>Doors: D168", "Set #29<br>Doors: WRONG")
        self.assertIn("|Set #29<br>Doors: WRONG||||", inspect_pdf(pdf, mismatch)[2])
        self.assertIn("|1|Door Position Switch(es)|2-679-0626||HA|", derived)
        self.assertIn("|1|Wiring Diagrams|Wiring Diagrams|||\n\nOperational description:", derived)
        self.assertEqual(original.count("Operational Description:"), derived.count("Operational Description:"))
        self.assertEqual(inspect_pdf(pdf, derived)[2], derived)

        wrong = original.replace('4 Hinge(s) BB1199 5"', '4 Hinge(s) MISMATCH 5"', 1)
        held, _, result = inspect_pdf(pdf, wrong)
        self.assertEqual(held["status"], "NEEDS_REVIEW")
        self.assertIn("MISMATCH", result)
        self.assertTrue(any(i.get("decision") == "REVIEW" and i["ref"] == "06" for i in held["issues"]))

    def test_note_stays_with_previous_set_and_replay_is_idempotent(self):
        native = ["NOTE: Retain seal", HEADING, LEAD]
        source, (derived, audit) = check(ROW + "\n" + FOLLOWING, native)
        self.assertEqual(len(audit["edits"]), 1)
        edit = audit["edits"][0]
        self.assertEqual(source.encode()[edit["start"]:edit["end"]], edit["before"].encode())
        report = discover(derived, 1, text_headings={1: {HEADING}})
        self.assertEqual(report["status"], "READY")
        boundary = report["sets"][1]["start"]
        self.assertIn(b"Retain seal", derived.encode()[:boundary])
        self.assertTrue(derived.encode()[boundary:].startswith(HEADING.encode()))
        replay, second = repair(derived, {1: native}, report)
        self.assertEqual(replay, derived)
        self.assertEqual(second["edits"], [])
        with self.assertRaisesRegex(ValueError, "integrity_source_changed"):
            repair(source, {1: native}, report)

    def test_interleaved_columns_use_native_line_order(self):
        for tail in ("<br>g:", "g:<br>"):
            row = f"|Hardw<br>Provid|are Gro<br>e each|up No. 005B<br>PR door(s) with the followin|{tail}|"
            _, (derived, audit) = check(row, [HEADING, LEAD])
            self.assertIn(HEADING + "\n\n" + LEAD, derived)
            self.assertEqual(len(audit["edits"]), 1)

    def test_ambiguous_or_missing_evidence_never_changes_source(self):
        for native in (["NOTE: Something else", HEADING, LEAD],
                       ["NOTE: Retain seal", HEADING, LEAD.replace("PR", "SGL")],
                       ["NOTE: Retain seal", HEADING, LEAD, HEADING, LEAD],
                       [HEADING], []):
            with self.subTest(native=native):
                source, (derived, audit) = check(ROW + "\n" + FOLLOWING, native)
                self.assertEqual(source, derived)
                self.assertEqual(audit["edits"], [])
