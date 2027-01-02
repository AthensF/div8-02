"""Tests for V1 JSON canonicalization independent of extraction and scoring."""

import json
import unittest

from .v1 import LATEST_RULES_VERSION, NormalizationCollision, NormalizationError, normalize_v1


def schedule(*ids):
    return json.dumps({"hardware_sets": [{
        "hardware_set_ref": "55", "hardware_set_label": "Heading #55",
        "description": None, "fire_rating_raw": None, "quantity_basis": None,
        "operational_description": None, "notes": None,
        "source": {"page_numbers": [30], "raw_text": "Heading #55"},
        "openings": [], "component_lines": [],
        "opening_groups": [{
            "item_ref": ref, "quantity": 3, "group_type": "SINGLE_DOORS",
            "range_raw": None, "description": None, "handing": None,
            "dimensions": None, "door_material": None, "frame_material": None,
            "source": {"page_numbers": [30], "raw_text": f"Item #{ref}"},
        } for ref in ids],
    }]}, separators=(",", ":")).encode()


class NormalizeV1Tests(unittest.TestCase):
    def test_bare_hash_is_versioned_and_does_not_coerce_digits(self):
        self.assertEqual(normalize_v1(schedule("#038")).audit["transformations"], [])
        result = normalize_v1(schedule("#038", "38", "Item #51\nItem #52"), rules_version=LATEST_RULES_VERSION)
        groups = json.loads(result.canonical_bytes)["hardware_sets"][0]["opening_groups"]
        self.assertEqual([group["item_ref"] for group in groups], ["038", "38", "Item #51\nItem #52"])
        self.assertEqual(result.canonical_bytes,
                         normalize_v1(result.canonical_bytes, rules_version=LATEST_RULES_VERSION).canonical_bytes)
        with self.assertRaises(NormalizationCollision):
            normalize_v1(schedule("Item #38", "#38"), rules_version=LATEST_RULES_VERSION)

    def test_symmetric_rule_and_byte_idempotence(self):
        for printed in ("Item #0150", "item#0150", "ITEM  # 0150"):
            raw = schedule(printed)
            result = normalize_v1(raw)
            group = json.loads(result.canonical_bytes)["hardware_sets"][0]["opening_groups"][0]
            self.assertEqual(group["item_ref"], "0150")
            self.assertEqual(group["source"]["raw_text"], f"Item #{printed}")
            self.assertEqual(len(result.audit["transformations"]), 1)
            self.assertEqual(result.audit["candidates"][0]["status"], "transformed")
            self.assertEqual(raw, schedule(printed))
            self.assertEqual(result, normalize_v1(raw))
            second = normalize_v1(result.canonical_bytes)
            self.assertEqual(second.canonical_bytes, result.canonical_bytes)
            self.assertEqual(second.audit["transformations"], [])
        self.assertEqual(json.loads(normalize_v1(schedule("0150")).canonical_bytes)["hardware_sets"][0]
                         ["opening_groups"][0]["item_ref"], "0150")

    def test_unrecognized_is_flagged_without_guessing(self):
        result = normalize_v1(schedule("Item #ABC"))
        self.assertEqual(result.audit["transformations"], [])
        self.assertEqual(result.audit["candidates"][0]["status"], "unrecognized")
        self.assertEqual(json.loads(result.canonical_bytes)["hardware_sets"][0]
                         ["opening_groups"][0]["item_ref"], "Item #ABC")

    def test_collision_preserves_original_paths(self):
        with self.assertRaises(NormalizationCollision) as caught:
            normalize_v1(schedule("150", "Item #150"))
        self.assertEqual(caught.exception.collisions[0]["original_values"], ["150", "Item #150"])
        self.assertEqual(caught.exception.collisions[0]["json_paths"],
                         ["/hardware_sets/0/opening_groups/0/item_ref",
                          "/hardware_sets/0/opening_groups/1/item_ref"])
        doc = json.loads(schedule("150"))
        second = json.loads(schedule("Item #150"))["hardware_sets"][0]
        second["hardware_set_ref"] = "56"
        second["hardware_set_label"] = "Heading #56"
        doc["hardware_sets"].append(second)
        self.assertEqual(len(normalize_v1(json.dumps(doc).encode()).audit["transformations"]), 1)

    def test_rejects_invalid_input_and_version(self):
        for raw in (b'{"hardware_sets":[],"hardware_sets":[]}', b'{"hardware_sets":[{}]}', b'{'):
            with self.assertRaises(NormalizationError):
                normalize_v1(raw)
        with self.assertRaisesRegex(NormalizationError, "unsupported_normalization_rules_version"):
            normalize_v1(schedule("150"), rules_version="2.0.0")


if __name__ == "__main__":
    unittest.main()
