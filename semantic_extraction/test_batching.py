"""Boundary and merge behavior without invoking a model or the gold annotations."""

import json
import unittest

from .batching import discovered_batches, make_batches, merge_batches, parse_batch_conf, split_sets
from .discovery import discover
from .context import ExtractionError, digest, json_bytes
from .schemas.v1 import HardwareSchedule
from .validation import validate_schedule


def synthetic_source():
    lines = []
    current_page = None
    for number in range(1, 91):
        page = (3 + (number - 1) // 2) if number <= 54 else (
            30 if number == 55 else 31 + (number - 56) // 2
        )
        if number == 56:
            lines.extend(("<!-- PDF page 31 -->\n", '<mark>CT-65 x 38"</mark>\n',
                          "<mark>483 Threshold</mark>\n"))
        elif page != current_page:
            lines.append(f"<!-- PDF page {page} -->\n")
        current_page = page
        if number == 42:
            lines.append(f"|Item #117||Heading #{number}<br>1 Single door D-42, Lobby||\n")
        elif number == 87:
            lines.append(f"|||<br>Heading #{number}|||\n")
        else:
            lines.append(f"||Heading #{number}|||\n")
        if number == 54:
            lines.append("|Item #123||5 Single doors 1-5, Hall|LH|\n")
        lines.append("|1|Standard Hinge|Model 1|626|\n")
    lines.extend(("<!-- PDF page 49 -->\n", "<mark>End of schedule</mark>\n"))
    return "".join(lines)


def predicted(entries):
    sets = []
    for entry in entries:
        for ref in entry["refs"]:
            evidence = entry["evidence"][ref]
            pages = evidence["required_pages"]
            sets.append({
                "hardware_set_ref": ref, "hardware_set_label": f"Heading #{ref}",
                "description": None, "fire_rating_raw": None, "quantity_basis": None,
                "operational_description": None, "notes": None,
                "source": {"page_numbers": pages, "raw_text": f"Heading #{ref}"},
                "openings": [{
                    "opening_tag": tag, "hardware_set_refs": [ref], "description": None,
                    "opening_type": None, "handing": None, "dimensions": None,
                    "door_material": None, "frame_material": None, "notes": None,
                    "source": {"page_numbers": [evidence["heading_page"]], "raw_text": tag},
                } for tag in evidence["opening_tags"]],
                "opening_groups": [{
                    "item_ref": item, "quantity": 5, "group_type": "Single doors",
                    "range_raw": "1-5", "description": None, "handing": None,
                    "dimensions": None, "door_material": None, "frame_material": None,
                    "source": {"page_numbers": [evidence["heading_page"]], "raw_text": item},
                } for item in evidence["group_item_refs"]],
                "component_lines": [{
                    "hardware_set_ref": ref, "quantity": 1, "quantity_unit": None,
                    "component_description": "Standard Hinge", "manufacturer": None,
                    "product_code": None, "product_specification": "Model 1",
                    "size": None, "finish": "626", "provided_by": None, "notes": None,
                    "source": {"page_numbers": [evidence["heading_page"]], "raw_text": "Standard Hinge"},
                } for _ in range(evidence["quantified_rows"])] + [{
                    "hardware_set_ref": ref, "quantity": quantity, "quantity_unit": None,
                    "component_description": label, "manufacturer": None, "product_code": None,
                    "product_specification": detail or None, "size": None, "finish": None,
                    "provided_by": None, "notes": None,
                    "source": {"page_numbers": [page], "raw_text": f"{quantity} {label}"},
                } for page, quantity, label, detail in evidence["standalone"]],
            })
    return json_bytes({"hardware_sets": sets})


class BatchBoundaryTest(unittest.TestCase):
    def test_discovered_lists_and_continuations_stay_in_scope(self):
        source = ("<!-- PDF page 1 -->\n# Hardware Group No. 01A\n|For use|on Do|or #(s):|\n"
                  "|---|---|---|\n|001|012<br>015A||\n|Each to|have:||\n|3|EA|HINGE|\n"
                  "<!-- PDF page 2 -->\n|1|EA|LOCK|\n# Set #AL 02\nDoors: D001\n"
                  "|1 Exit Device|AA|\nShared with D99\n|Door#|HwSet#|\n|D20|01|\n")
        report = discover(source, 2)
        first, second = discovered_batches(source, report, 1)
        self.assertEqual(first["evidence"]["01A"]["opening_tags"], ["001", "012", "015A"])
        self.assertEqual(first["evidence"]["01A"]["required_pages"], [1, 2])
        self.assertNotIn("AL 02", first["context"])
        self.assertNotIn("D20", second["context"])
        self.assertEqual(second["evidence"]["AL 02"]["opening_tags"], ["D001"])
        with self.assertRaisesRegex(ExtractionError, "invalid_experiment_window"):
            discovered_batches(source, report, 2, ["AL 02", "01A"])
        with self.assertRaisesRegex(ExtractionError, "unverified_schedule_discovery"):
            discovered_batches(source, dict(report, status="NEEDS_REVIEW"), 2)

    def setUp(self):
        self.source = synthetic_source()
        self.spans = split_sets(self.source)

    def test_partition_keeps_physical_continuations_and_order(self):
        self.assertEqual(len(self.spans), 90)
        self.assertEqual(self.spans[40]["pages"], [23])
        self.assertEqual(self.spans[54]["pages"], [30, 31])
        for size, count in ((2, 10), (5, 4), (10, 2), (20, 1)):
            with self.subTest(size=size):
                entries = make_batches(self.spans, size, "experiment")
                self.assertEqual(len(entries), count)
                self.assertEqual([r for entry in entries for r in entry["refs"]],
                                 [str(n) for n in range(41, 61)])
                self.assertEqual(next(e for e in entries if "55" in e["refs"])["evidence"]["55"]["required_pages"],
                                 [30, 31])
                self.assertIn("483 Threshold", next(e for e in entries if "55" in e["refs"])["context"])
                if size == 5:
                    self.assertNotIn("Heading #56", next(e for e in entries if e["refs"][-1] == "55")["context"])

    def test_merge_validates_all_sets_and_citations(self):
        entries = make_batches(self.spans, 5, "document")
        merged = merge_batches(entries, [predicted([entry]) for entry in entries],
                               HardwareSchedule, self.source, mode="document")
        self.assertEqual(len(json.loads(merged)["hardware_sets"]), 90)
        self.assertEqual(digest(merged), digest(merge_batches(entries, [predicted([e]) for e in entries],
                                                              HardwareSchedule, self.source, mode="document")))
        bad = json.loads(predicted([entries[10]]))
        bad["hardware_sets"][0]["source"]["page_numbers"] = [3]
        with self.assertRaisesRegex(ExtractionError, "source_page"):
            validate_schedule(json_bytes(bad), HardwareSchedule, entries[10]["context"],
                              evidence=entries[10]["evidence"], expected_refs=entries[10]["refs"])

    def test_wrong_order_missing_records_and_cross_batch_refs(self):
        entry = make_batches(self.spans, 2, "experiment")[0]
        sample = json.loads(predicted([entry]))
        sample["hardware_sets"].reverse()
        with self.assertRaisesRegex(ExtractionError, "order_mismatch"):
            merge_batches([entry], [json_bytes(sample)], HardwareSchedule, self.source, mode="experiment")
        sample["hardware_sets"].reverse()
        sample["hardware_sets"][1]["component_lines"] = []
        with self.assertRaisesRegex(ExtractionError, "component_lines"):
            merge_batches([entry], [json_bytes(sample)], HardwareSchedule, self.source, mode="experiment")
        sample = json.loads(predicted([entry]))
        opening = sample["hardware_sets"][1]["openings"][0]
        opening["hardware_set_refs"].append("90")
        self.assertEqual(len(json.loads(merge_batches([entry], [json_bytes(sample)],
                                                      HardwareSchedule, self.source,
                                                      mode="experiment"))["hardware_sets"]), 2)
        opening["hardware_set_refs"][-1] = "91"
        with self.assertRaisesRegex(ExtractionError, "invalid_opening_set_references"):
            merge_batches([entry], [json_bytes(sample)], HardwareSchedule, self.source, mode="experiment")

    def test_printed_group_item_reference_is_accepted_without_normalizing_output(self):
        entry = next(e for e in make_batches(self.spans, 5, "experiment") if "54" in e["refs"])
        sample = json.loads(predicted([entry]))
        group = next(s for s in sample["hardware_sets"] if s["hardware_set_ref"] == "54")["opening_groups"][0]
        group["item_ref"] = "Item #123"
        raw = merge_batches([entry], [json_bytes(sample)], HardwareSchedule, self.source, mode="experiment")
        item = next(s for s in json.loads(raw)["hardware_sets"] if s["hardware_set_ref"] == "54")
        self.assertEqual(item["opening_groups"][0]["item_ref"], "Item #123")

    def test_merge_rejects_shuffled_results_truncation_and_duplicate_keys(self):
        entries = make_batches(self.spans, 2, "experiment")[:2]
        results = [predicted([entry]) for entry in entries]
        with self.assertRaisesRegex(ExtractionError, "hardware_set_coverage_mismatch"):
            merge_batches(entries, list(reversed(results)), HardwareSchedule, self.source, mode="experiment")
        for corrupt, code in ((b'{"hardware_sets":[', "invalid_or_incomplete_json"),
                              (b'{"hardware_sets":[],"hardware_sets":[]}', "duplicate_json_key")):
            with self.subTest(code=code), self.assertRaisesRegex(ExtractionError, code):
                merge_batches(entries, [corrupt, results[1]], HardwareSchedule,
                              self.source, mode="experiment")

    def test_strict_configuration(self):
        base = {"markdown_conversion_id": "a" * 64, "batch_size": 5, "mode": "experiment"}
        self.assertEqual(parse_batch_conf(base)["batch_size"], 5)
        with self.assertRaisesRegex(ExtractionError, "invalid_batch_size"):
            parse_batch_conf({"markdown_conversion_id": "a" * 64, "mode": "experiment"})
        for mutation in ({"batch_size": True}, {"batch_size": 0}, {"batch_size": "5"},
                         {"mode": "partial"}, {"gold": True}, {"resume_from_run_id": ""}):
            with self.subTest(mutation=mutation), self.assertRaises(ExtractionError):
                parse_batch_conf({**base, **mutation})

    def test_document_default_and_explicit_override_are_frozen(self):
        base = {"markdown_conversion_id": "a" * 64, "mode": "document"}
        default = parse_batch_conf(base)
        self.assertEqual(default["batch_size"], 20)
        self.assertEqual(default["batch_size_source"], "document_default")
        self.assertEqual(default["batch_size_policy_version"], "bridgeport-document-v1")
        override = parse_batch_conf({**base, "batch_size": 10})
        self.assertEqual(override["batch_size"], 10)
        self.assertEqual(override["batch_size_source"], "explicit")
        self.assertEqual(parse_batch_conf({**base, "batch_size": 20})["batch_size"], 20)

    def test_rejects_missing_or_ambiguous_headings(self):
        for damaged in (self.source.replace("Heading #55", "Heading #55 Heading #56"),
                        self.source.replace("Heading #55", "Not a heading"),
                        self.source.replace("Heading #55", "Heading #55", 1).replace(
                            "Heading #54", "Heading #55")):
            with self.assertRaises(ExtractionError):
                split_sets(damaged)

    def test_continuation_dimension_is_not_a_hardware_line(self):
        source = self.source.replace("<!-- PDF page 31 -->\n",
                                     "<!-- PDF page 31 -->\n<mark>965 x 2134 x 44 - HM DR x HM FR</mark>\n")
        spans = split_sets(source)
        self.assertEqual(spans[54]["standalone"], [[31, 483, "Threshold", 'CT-65 x 38"']])
        self.assertFalse(spans[55]["standalone"])
