import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from marts.contract import load_mart_contract
from marts.setup import DDL, ROOT, setup_sql


class Setup(unittest.TestCase):
    def test_setup_matches_versioned_ddl(self):
        self.assertEqual([path.name for path in DDL], [
            "00_takeoff_config.sql", "01_dim_components.sql", "02_fct_component_summary.sql",
        ])
        self.assertEqual((ROOT / "sql/marts/01_setup.sql").read_text(), setup_sql())
        contract = load_mart_contract()
        self.assertEqual(
            contract["FCT_COMPONENT_SUMMARY"].primary_key,
            ("artifact_id", "component_id", "unit_bucket"),
        )
        self.assertIn(("ARTIFACT_ID", "EXTRACTION_ARTIFACT_REGISTRY", "ARTIFACT_ID"),
                      contract["FCT_COMPONENT_SUMMARY"].foreign_keys)

    @unittest.skipUnless(shutil.which("dbt"), "requires installed dbt")
    def test_offline_mart_compile_and_guard(self):
        with tempfile.TemporaryDirectory() as directory:
            shutil.copy(ROOT / "dbt/profiles.example.yml", Path(directory) / "profiles.yml")
            env = {
                "SNOWFLAKE_ACCOUNT": "offline", "SNOWFLAKE_USER": "offline",
                "SNOWFLAKE_WAREHOUSE": "offline", "SNOWFLAKE_PRIVATE_KEY_PATH": "/nonexistent",
                "DIV8_MART_ROLE": "offline",
            }
            variables = {
                "mart_run_id": "B" * 32, "mart_artifact_id": "canonical",
                "mart_artifact_sha256": "a" * 64, "mart_source_run_id": "A" * 32,
                "mart_config_revision_id": "NO_CONFIG", "mart_config_sha256": "NO_CONFIG",
            }
            cmd = [
                shutil.which("dbt"), "compile", "--project-dir", str(ROOT / "dbt"),
                "--profiles-dir", directory, "--target", "marts_dev",
                "--select", "dim_components", "fct_component_summary", "path:tests/marts",
                "--vars", json.dumps(variables),
                "--target-path", str(Path(directory) / "target"),
                "--log-path", str(Path(directory) / "logs"),
            ]
            with patch.dict(os.environ, env):
                result = subprocess.run(cmd, capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, 0, (result.stdout + result.stderr)[-1600:])
                manifest = json.loads((Path(directory) / "target/manifest.json").read_text())
                self.assertEqual(
                    sum(key.startswith("model.div8.") for key in manifest["nodes"]), 2
                )
                self.assertEqual(
                    sum(key.startswith("test.div8.assert_mart_") for key in manifest["nodes"]), 4
                )
                bad = dict(variables, mart_config_revision_id="bad SQL")
                failed = subprocess.run(
                    [*cmd[:cmd.index("--vars") + 1], json.dumps(bad),
                     *cmd[cmd.index("--target-path"):]],
                    capture_output=True, text=True, check=False,
                )
                self.assertNotEqual(failed.returncode, 0)


if __name__ == "__main__":
    unittest.main()
