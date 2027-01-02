import unittest
from collections import Counter

from .discovery import _check_text_headings, discover


def markdown(*pages):
    return "".join(f"<!-- PDF page {page} -->\n\n{text}\n" for page, text in enumerate(pages, 1))


class Discovery(unittest.TestCase):
    def test_unseen_heading_and_continuation(self):
        source = markdown(
            "Project specifications\n\n8.1 EXAMPLES",
            "# Package: E-01\n\nApplicable Openings: A101\n\n|3|Hinge|",
            "|1|Closer|\n\n# Package: E-05B\n\nDoors: A102\n\n1 Sweep\n\n8.2 WARRANTY",
        )
        result = discover(source, 3)
        self.assertEqual(result["status"], "READY")
        self.assertEqual([(s["ref"], s["heading_page"], s["pages_with_quantity_evidence"])
                          for s in result["sets"]], [("E-01", 2, [2, 3]), ("E-05B", 3, [3])])
        first, second = result["sets"]
        self.assertEqual(first["end"], second["start"])
        self.assertNotIn(b"WARRANTY", source.encode()[second["start"]:second["end"]])

    def test_needs_review_for_empty_pages_and_conflicting_boundaries(self):
        result = discover(markdown("# Set #01\n1 Hinge\n# Set #01\n1 Closer", ""), 2)
        self.assertEqual(result["status"], "NEEDS_REVIEW")
        self.assertEqual({issue["code"] for issue in result["issues"]},
                         {"no_readable_text", "duplicate_set_ref"})

    def test_group_item_in_other_table_cell_is_not_a_set(self):
        source = markdown("|Item #88||Heading #003<br>1 Single door 101, Lobby|\n|3|Hinge|")
        result = discover(source, 1)
        self.assertEqual(result["status"], "READY")
        self.assertEqual([(s["label"], s["ref"]) for s in result["sets"]], [("Heading #003", "003")])

    def test_table_of_contents_without_sets(self):
        result = discover(markdown("# Contents\n3.08 Door Hardware Schedule .... 49"), 1)
        self.assertEqual(result["status"], "NO_SCHEDULE_FOUND")

    def test_independent_text_heading_can_disprove_ready(self):
        result = discover(markdown("# Set #01\n1 Hinge"), 1)
        self.assertEqual(result["status"], "READY")
        _check_text_headings(result, Counter({(1, "01"): 1, (1, "02"): 1}))
        self.assertEqual(result["status"], "NEEDS_REVIEW")
        self.assertEqual(result["issues"][0]["ref"], "02")

    def test_heading_with_revision_suffix(self):
        result = discover(markdown("# Hardware Group No.003 [ADDENDUM A]\n1 Hinge"), 1)
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["sets"][0]["ref"], "003")
        self.assertEqual(result["sets"][0]["label"], "Hardware Group No.003 [ADDENDUM A]")

    def test_door_index_does_not_extend_last_set(self):
        source = markdown("# Set #01\n1 Hinge\n|Door #|HwSet #|\n|D001|01|")
        result = discover(source, 1)
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["sets"][0]["end"], source.encode().index(b"|Door #|"))

    def test_split_heading_requires_text_corroboration_and_review(self):
        for row in ("|Hardw|are Gr|NOTE:|oup No. 004|",
                    "|Hardw<br>Provid|are Gro<br>e each|up No. 004<br>door with following|"):
            with self.subTest(row=row):
                source = markdown(row + "\n|**3**|**EA**|**Hinge**|")
                result = discover(source, 1, text_headings={1: {"Hardware Group No. 004"}})
                self.assertEqual(result["status"], "NEEDS_REVIEW")
                self.assertEqual(result["sets"][0]["ref"], "004")
                self.assertEqual(result["sets"][0]["quantity_row_candidates"], 1)
                self.assertEqual(result["issues"][0]["code"], "heading_recovered_from_split_table_row")
                self.assertFalse(discover(source, 1)["sets"])

    def test_supplier_only_is_evidence_not_a_quantity(self):
        result = discover(markdown("# Set #01\n||EA|ALL HARDWARE|BY DOOR MANUFACTURER|"), 1)
        self.assertEqual(result["status"], "READY")
        self.assertEqual(result["sets"][0]["supplier_requirement_candidates"], 1)
        self.assertEqual(result["sets"][0]["quantity_row_candidates"], 0)
