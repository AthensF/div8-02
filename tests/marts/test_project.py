import json
import unittest

from marts.config import make_revision
from marts.project import MartError, identity, project
from marts.review import profile
from relationalisation.project import project_document
from relationalisation.settings import ROOT

ARTIFACT = "canonical"
RUN = "A" * 32
SHA = "b" * 64
BRIDGEPORT = ROOT / "eval_run/bridgeport_full_90/artifacts/pred_full.json"


def source_rows(document):
    rows = project_document(document, ARTIFACT, RUN, SHA)
    return rows["RAW_HW_SETS"], rows["RAW_OPENINGS"], rows["RAW_COMPONENT_LINES"]


def config(basis=None, unit=None, extra=None):
    entries = {
        "ARTIFACT": {
            "quantity_basis_override": basis,
            "quantity_unit_override": unit,
            "reason": "Approved schedule interpretation",
            "configured_by": "test",
        },
        **(extra or {}),
    }
    return make_revision(ARTIFACT, entries)


class MartProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = json.loads(BRIDGEPORT.read_text())

    def test_bridgeport_inventory_and_unresolved_units(self):
        sets, openings, lines = source_rows(self.document)
        dims, fact = project(ARTIFACT, RUN, SHA, sets, openings, lines, config("PER_SET"))
        self.assertEqual((len(dims), len(fact)), (172, 172))
        self.assertEqual(sum(row["component_line_count"] for row in fact), 731)
        self.assertEqual(sum(row["identity_status"] == "PROVISIONAL" for row in dims), 120)
        self.assertEqual(sum(row["identity_status"] == "UNRESOLVED" for row in dims), 52)
        self.assertTrue(all(row["quantity_status"] == "UNKNOWN" and
                            row["takeoff_quantity"] is None for row in fact))
        self.assertTrue(all(row["quantity_unit"] is None for row in fact))
        self.assertTrue(all(s["quantity_basis"] is None for s in sets))
        self.assertTrue(all(line["quantity"] is not None for line in lines))
        self.assertEqual(project(ARTIFACT, RUN, SHA, sets, openings, lines)[0], dims)
        # Overrides affect quantity interpretation, never component identity.
        self.assertEqual(project(ARTIFACT, RUN, SHA, sets, openings, lines, config("PER_SET", "EA"))[0],
                         dims)


    def test_bridgeport_identity_review_profile(self):
        lines = [line for hardware_set in self.document["hardware_sets"]
                 for line in hardware_set["component_lines"]]
        self.assertEqual(profile(lines), {
            "coded_lines": 679,
            "coded_identities": 120,
            "coded_singletons": 48,
            "uncoded_occurrences": 52,
            "multiply_varied_codes": 22,
            "same_code_pairs": 95,
            "one_field_pairs": 38,
            "one_field_singleton_pairs": 23,
            "uncoded_repeated_lines": 50,
            "uncoded_repeated_tuples": 8,
        })

    def test_partial_and_positional_openings(self):
        document = json.loads(BRIDGEPORT.read_text())
        document["hardware_sets"] = document["hardware_sets"][:1]
        sets, openings, lines = source_rows(document)
        lines[:] = lines[:2]
        lines[1]["product_code"] = lines[0]["product_code"]
        for field in ("component_description", "manufacturer", "product_specification", "size", "finish"):
            lines[1][field] = lines[0][field]
        lines[1]["quantity"] = None
        dimension, fact = project(ARTIFACT, RUN, SHA, sets, openings, lines, config("PER_SET", "EA"))
        self.assertEqual(len(dimension), 1)
        self.assertEqual((fact[0]["takeoff_quantity"], fact[0]["quantity_status"],
                          fact[0]["component_line_count"]), (3, "PARTIAL", 2))
        lines[1]["quantity"] = 2
        _, fact = project(ARTIFACT, RUN, SHA, sets, openings, lines, config("PER_OPENING", "EA"))
        self.assertEqual(fact[0]["takeoff_quantity"], (3 + 2) * len(openings))
        self.assertEqual(fact[0]["quantity_status"], "COMPLETE")
        self.assertEqual(fact[0]["hardware_set_count"], 1)
        _, fact = project(ARTIFACT, RUN, SHA, sets, [], lines, config("PER_OPENING", "EA"))
        self.assertEqual((fact[0]["takeoff_quantity"], fact[0]["quantity_status"]),
                         (None, "UNKNOWN"))

    def test_precedence_conflicts_units_and_no_code(self):
        sets, openings, lines = source_rows(self.document)
        sets, openings, lines = sets[:1], [], lines[:2]
        sets[0]["quantity_basis"] = "PER_OPENING"
        lines[1]["product_code"] = None
        lines[0]["quantity_unit"] = "SET"
        path = sets[0]["source_json_path"]
        revision = config("PER_SET", "EA", {
            path: {
                "quantity_basis_override": "PER_OPENING",
                "quantity_unit_override": "SET",
                "reason": "Explicit set-specific approval",
                "configured_by": "test",
            }
        })
        dims, fact = project(ARTIFACT, RUN, SHA, sets, openings, lines, revision)
        self.assertEqual(len(dims), 2)
        self.assertTrue(any(row["identity_status"] == "UNRESOLVED" for row in dims))
        self.assertGreater(sum(row["override_conflict_count"] for row in fact), 0)
        self.assertEqual({row["quantity_unit"] for row in fact}, {"SET"})
        self.assertTrue(all(row["quantity_status"] == "UNKNOWN" for row in fact))
        self.assertNotEqual(identity(ARTIFACT, lines[0])[0], identity(ARTIFACT, lines[1])[0])
        with self.assertRaisesRegex(MartError, "config_scope_mismatch"):
            project(ARTIFACT, RUN, SHA, sets, openings, lines, config(extra={
                "/hardware_sets/999": {
                    "quantity_basis_override": "PER_SET", "quantity_unit_override": "EA",
                    "reason": "wrong", "configured_by": "test"
                }
            }))

    def test_unknown_unit_keeps_known_unit_subtotal_partial(self):
        document = json.loads(BRIDGEPORT.read_text())
        document["hardware_sets"] = document["hardware_sets"][:1]
        sets, openings, lines = source_rows(document)
        lines[:] = lines[:2]
        for field in ("component_description", "manufacturer", "product_code",
                      "product_specification", "size", "finish"):
            lines[1][field] = lines[0][field]
        lines[0]["quantity_unit"] = "EA"
        _, fact = project(ARTIFACT, RUN, SHA, sets, openings, lines, config("PER_SET"))
        self.assertEqual(len(fact), 2)
        known = next(row for row in fact if row["quantity_unit"] == "EA")
        unknown = next(row for row in fact if row["quantity_unit"] is None)
        self.assertEqual((known["takeoff_quantity"], known["quantity_status"]), (3, "PARTIAL"))
        self.assertEqual((unknown["takeoff_quantity"], unknown["quantity_status"]), (None, "UNKNOWN"))


    def test_unsupported_extracted_basis_never_counts_as_per_set(self):
        sets, openings, lines = source_rows(self.document)
        sets, openings, lines = sets[:1], [], lines[:1]
        sets[0]["quantity_basis"] = "PER_OCCURRENCE"
        lines[0]["quantity_unit"] = "EA"
        _, fact = project(ARTIFACT, RUN, SHA, sets, openings, lines)
        self.assertEqual((fact[0]["takeoff_quantity"], fact[0]["quantity_status"],
                          fact[0]["quantity_reason"]), (None, "UNKNOWN", "unknown_basis"))

    def test_config_revision_is_deterministic_and_validated(self):
        a = config("PER_SET")
        self.assertEqual(a, config("PER_SET"))
        self.assertNotEqual(a["revision_sha256"], config("PER_SET", "EA")["revision_sha256"])
        with self.assertRaisesRegex(MartError, "invalid_basis"):
            config("MAYBE")
        with self.assertRaisesRegex(MartError, "invalid_unit"):
            config("PER_SET", " ")


if __name__ == "__main__":
    unittest.main()
