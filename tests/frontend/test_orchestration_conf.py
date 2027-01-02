"""Validation tests for the thin frontend orchestration contract."""

import importlib.util
import unittest
from pathlib import Path

try:
    from airflow.providers.standard.operators.python import PythonOperator  # noqa: F401
    AIRFLOW_AVAILABLE = True
except ImportError:
    AIRFLOW_AVAILABLE = False

ROOT = Path(__file__).resolve().parents[2]
DAG_FILE = ROOT / "airflow/dags/div8_frontend_takeoff.py"


def load_module():
    spec = importlib.util.spec_from_file_location("div8_frontend_takeoff", DAG_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(AIRFLOW_AVAILABLE, "Airflow is not installed in the project test environment")
class FrontendOrchestrationConfTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_module()

    def valid_conf(self):
        event = "0" * 32
        entry = {
            "quantity_basis_override": "PER_SET",
            "quantity_unit_override": "EA",
            "reason": "test attestation",
            "configured_by": "frontend_user",
        }
        return {
            "event_id": event,
            "pdf_path": f"{event}/document.pdf",
            "project_name": "Synthetic validation",
            "orchestration_token": "a" * 12,
            "takeoff_entries": {"ARTIFACT": entry},
            "child_run_ids": {"markdown": "m", "extraction": "e", "relationalisation": "r"},
            "resume_from_run_id": None,
            "quantity_attestation": True,
        }

    def validate(self, conf):
        class Run:
            pass
        run = Run()
        run.conf = conf
        return self.module.pipeline_conf({"dag_run": run})

    def test_valid_conf_is_accepted(self):
        self.assertEqual(self.validate(self.valid_conf())["project_name"], "Synthetic validation")

    def test_attestation_is_mandatory(self):
        conf = self.valid_conf()
        conf["quantity_attestation"] = False
        with self.assertRaisesRegex(ValueError, "quantity_attestation_required"):
            self.validate(conf)

    def test_exact_conf_keys_are_required(self):
        conf = self.valid_conf()
        conf["unexpected"] = True
        with self.assertRaisesRegex(ValueError, "invalid_frontend_pipeline_conf"):
            self.validate(conf)

    def test_pdf_path_cannot_escape_event_inbox(self):
        conf = self.valid_conf()
        conf["pdf_path"] = conf["event_id"] + "/../document.pdf"
        with self.assertRaisesRegex(ValueError, "invalid_frontend_pdf_path"):
            self.validate(conf)

    def test_set_override_may_override_only_unit(self):
        conf = self.valid_conf()
        conf["takeoff_entries"]["/hardware_sets/0"] = {
            "quantity_basis_override": None,
            "quantity_unit_override": "SET",
            "reason": "scoped unit attestation",
            "configured_by": "frontend_user",
        }
        self.assertEqual(self.validate(conf)["takeoff_entries"]["/hardware_sets/0"]["quantity_unit_override"], "SET")

    def test_artifact_basis_remains_mandatory(self):
        conf = self.valid_conf()
        conf["takeoff_entries"]["ARTIFACT"]["quantity_basis_override"] = None
        with self.assertRaisesRegex(ValueError, "missing_artifact_takeoff_basis"):
            self.validate(conf)

    def test_extraction_trigger_preserves_null_resume_value(self):
        module = self.module
        with module.DAG(
            dag_id="frontend_render_test",
            schedule=None,
            start_date=module.START,
            render_template_as_native_obj=True,
        ):
            operator = module.child_trigger(
                "trigger_extraction",
                "semantic_extraction_batched",
                "{{ dag_run.conf['child_run_ids']['extraction'] }}",
                {
                    "markdown_conversion_id": "{{ ti.xcom_pull(task_ids='resolve_markdown_conversion') }}",
                    "mode": "document",
                    "prompt_version": "1.4.0",
                    "schema_version": "1.0.0",
                    "resume_from_run_id": "{{ dag_run.conf['resume_from_run_id'] }}",
                },
                240,
            )

        class Run:
            conf = {"child_run_ids": {"extraction": "semantic_document__test"}, "resume_from_run_id": None}

        class Task:
            @staticmethod
            def xcom_pull(**_kwargs):
                return "abcdef" + "0" * 58

        operator.render_template_fields({"dag_run": Run(), "ti": Task()})
        self.assertIsNone(operator.conf["resume_from_run_id"])
        self.assertEqual(operator.conf["markdown_conversion_id"], "abcdef" + "0" * 58)

    def test_mart_event_id_matches_existing_contract_shape(self):
        value = self.module.mart_event_id("a" * 64, "A" * 32, "B" * 32)
        self.assertRegex(value, r"\Acomponent_marts__[0-9a-f]{32}\Z")


if __name__ == "__main__":
    unittest.main()
