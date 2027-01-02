import unittest

from .markdown_cleanup import cleanup

OCCURRENCES = [
    {"page": 1, "codepoint": "U+F09D", "font": "Symbol", "color": 1, "bbox": [1, 2, 3, 4], "row_text": "1 EA LOCK X \uf09d 626 SCH"},
    {"page": 1, "codepoint": "U+F07E", "font": "Symbol", "color": 0, "bbox": [4, 2, 5, 4], "row_text": "1 EA LOCK X \uf09d \uf07e 626 SCH"},
]


class MarkdownCleanup(unittest.TestCase):
    def test_table_cells_remove_glyphs_without_removing_finish_or_columns(self):
        source = "<!-- PDF page 1 -->\n|1|EA|LOCK|X|\uf09d<br>\uf07e626|SCH|\n|2|EA|CLOSER|Y|\uf09d|689|LCN|\n"
        occurrences = OCCURRENCES + [dict(OCCURRENCES[0], bbox=[7, 8, 9, 10])]
        cleaned, audit = cleanup(source, occurrences)
        self.assertIn("|1|EA|LOCK|X|626|SCH|", cleaned)
        self.assertIn("|2|EA|CLOSER|Y||689|LCN|", cleaned)
        self.assertEqual(audit["counts"]["markdown_after"], 0)
        self.assertEqual(audit["counts"]["removed"], 3)
        self.assertEqual(audit["occurrences"], occurrences)

    def test_text_symbols_are_removed_but_surrounding_words_stay(self):
        source = "<!-- PDF page 1 -->\n\uf09dLink to catalog cut sheet\n- \uf07eElectrified Opening\n"
        cleaned, _ = cleanup(source, OCCURRENCES)
        self.assertIn("Link to catalog cut sheet", cleaned)
        self.assertIn("- Electrified Opening", cleaned)

    def test_unverified_extra_glyph_is_never_removed(self):
        source = "<!-- PDF page 1 -->\n|1|EA|LOCK|X|\uf09d\uf09d|SCH|\n"
        cleaned, audit = cleanup(source, OCCURRENCES[:1])
        self.assertEqual(source, cleaned)
        self.assertEqual(audit["counts"]["markdown_after"], 2)
        self.assertEqual(audit["discrepancies"][0]["code"], "private_use_glyph_count_mismatch")

    def test_missing_native_glyph_is_reported_but_does_not_block_cleanup(self):
        occurrences = OCCURRENCES + [dict(OCCURRENCES[1], bbox=[6, 2, 7, 4])]
        source = "<!-- PDF page 1 -->\n|1|EA|LOCK|X|\uf09d\uf07e|SCH|\n"
        cleaned, audit = cleanup(source, occurrences)
        self.assertEqual(audit["counts"]["markdown_after"], 0)
        self.assertEqual(len(audit["discrepancies"]), 1)
        self.assertNotIn("\uf09d", cleaned)


if __name__ == "__main__":
    unittest.main()
