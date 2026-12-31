import unittest
from types import SimpleNamespace

import duckdb

from marts.config import RAW, SCHEMA, TABLE, activate, current_revision
from marts.project import MartError

ARTIFACT = "bridgeport_canonical"


class Cursor:
    def __init__(self):
        self.db = duckdb.connect(":memory:")
        self.db.execute("attach ':memory:' as BOOTCAMP")
        self.db.execute(f"create schema BOOTCAMP.{SCHEMA}")
        self.db.execute(f"create schema {RAW}")
        self.db.execute(
            f"""create table {TABLE} (
            artifact_id varchar,config_revision_id varchar,revision_number bigint,scope_key varchar,
            quantity_basis_override varchar,quantity_unit_override varchar,reason varchar,
            configured_by varchar,configured_at timestamptz,activated_at timestamptz,
            revision_sha256 varchar)"""
        )
        self.db.execute(
            f"create table {RAW}.EXTRACTION_ARTIFACT_REGISTRY ("
            "artifact_id varchar,artifact_sha256 varchar,artifact_kind varchar,source_kind varchar,"
            "parent_artifact_id varchar,canonical_derivation_id varchar,raw_artifact_sha256 varchar)"
        )
        for name in ("RAW_HW_SETS", "RAW_OPENINGS", "RAW_OPENING_GROUPS", "RAW_COMPONENT_LINES"):
            self.db.execute(
                f"create table {RAW}.{name} (artifact_id varchar,source_json_path varchar,"
                "run_id varchar,artifact_sha256 varchar)"
            )
        self.db.execute(
            f"create table {RAW}.RELATIONALISATION_RUN ("
            "artifact_id varchar,artifact_sha256 varchar,run_id varchar,status varchar,"
            "finished_at timestamp,input_hw_set_count bigint,input_opening_count bigint,"
            "input_opening_group_count bigint,input_component_line_count bigint,"
            "output_hw_set_rows bigint,output_opening_rows bigint,"
            "output_opening_group_rows bigint,output_component_line_rows bigint)"
        )
        sha = "a" * 64
        self.db.execute(
            f"insert into {RAW}.EXTRACTION_ARTIFACT_REGISTRY values (?,?,?,?,?,?,?)",
            ["raw_parent", sha, "raw", "document", None, None, None],
        )
        self.db.execute(
            f"insert into {RAW}.EXTRACTION_ARTIFACT_REGISTRY values (?,?,?,?,?,?,?)",
            [ARTIFACT, sha, "canonical", "document", "raw_parent", "derivation", sha],
        )
        paths = {
            "RAW_HW_SETS": "/hardware_sets/0",
            "RAW_OPENINGS": "/hardware_sets/0/openings/0",
            "RAW_OPENING_GROUPS": "/hardware_sets/0/opening_groups/0",
            "RAW_COMPONENT_LINES": "/hardware_sets/0/component_lines/0",
        }
        for name, path in paths.items():
            self.db.execute(
                f"insert into {RAW}.{name} values (?,?,?,?)",
                [ARTIFACT, path, "A" * 32, sha],
            )
        self.db.execute(
            f"insert into {RAW}.RELATIONALISATION_RUN values (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [ARTIFACT, sha, "A" * 32, "succeeded", "2024-01-01", 1, 1, 1, 1, 1, 1, 1, 1],
        )
        self.fail_scope = None

    def execute(self, sql, params=()):
        if sql.lstrip().startswith(f"insert into {TABLE}") and self.fail_scope == params[3]:
            raise duckdb.ConstraintException("forced config insert failure")
        self.db.execute(sql.replace("%s", "?"), params)
        self.description = [SimpleNamespace(name=item[0]) for item in self.db.description]

    def fetchall(self):
        return self.db.fetchall()

    def fetchone(self):
        return self.db.fetchone()


def entry(basis, unit=None):
    return {
        "quantity_basis_override": basis, "quantity_unit_override": unit,
        "reason": "User verified against printed schedule", "configured_by": "project_owner",
    }


class Revisions(unittest.TestCase):
    def setUp(self):
        self.cursor = Cursor()
        self.addCleanup(self.cursor.db.close)

    def test_activation_immutability_and_idempotent_replay(self):
        first = activate(self.cursor, ARTIFACT, {"ARTIFACT": entry("PER_SET")})
        self.assertEqual(first["revision_number"], 1)
        self.assertEqual(current_revision(self.cursor, ARTIFACT)["revision_sha256"],
                         first["revision_sha256"])
        self.assertEqual(
            activate(self.cursor, ARTIFACT, {"ARTIFACT": entry("PER_SET")})["revision_number"], 1
        )
        second = activate(self.cursor, ARTIFACT, {
            "ARTIFACT": entry("PER_SET"),
            "/hardware_sets/0": entry(None, "EA"),
        })
        self.assertEqual(second["revision_number"], 2)
        self.assertEqual(current_revision(self.cursor, ARTIFACT)["revision_sha256"],
                         second["revision_sha256"])
        self.cursor.execute(f"select count(*) from {TABLE} where artifact_id=%s", (ARTIFACT,))
        self.assertEqual(self.cursor.fetchone()[0], 3)
        with self.assertRaisesRegex(MartError, "config_scope_not_published"):
            activate(self.cursor, ARTIFACT, {
                "ARTIFACT": entry("PER_SET"), "/hardware_sets/999": entry(None, "EA")
            })
        self.assertEqual(current_revision(self.cursor, ARTIFACT)["revision_number"], 2)
        self.cursor.fail_scope = "/hardware_sets/0"
        with self.assertRaises(duckdb.ConstraintException):
            activate(self.cursor, ARTIFACT, {
                "ARTIFACT": entry("PER_OPENING"),
                "/hardware_sets/0": entry("PER_SET", "SET"),
            })
        self.assertEqual(current_revision(self.cursor, ARTIFACT)["revision_number"], 2)

    def test_activation_requires_current_complete_raw_owner(self):
        self.cursor.execute(
            f"update {RAW}.RAW_COMPONENT_LINES set run_id=%s", ("B" * 32,)
        )
        with self.assertRaisesRegex(MartError, "config_requires_published_artifact"):
            activate(self.cursor, ARTIFACT, {"ARTIFACT": entry("PER_SET")})


if __name__ == "__main__":
    unittest.main()
