"""Batch checkpoints are independent, immutable across inference retries, and auditable."""

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from .attempt import ARTIFACT
from .batch_attempt import ACTIVITY_PREFIX, BatchRun, PROMPT, checked
from .context import ExtractionError, digest, json_bytes
from .discovery import discover
from .gate import write_report
from .markdown_integrity import RULES_VERSION
from .provider import ProviderFailure, ProviderResult
from .storage import BATCH_COLUMNS, SnowflakeStore
from .test_batching import predicted, synthetic_source


class BatchAttemptTest(unittest.TestCase):
    def test_gate_to_mapped_batch_with_unseen_refs(self):
        raw = ("<!-- PDF page 1 -->\n# Package: A-01\nDoors: A101\n|1|Hinge|\n"
               "<!-- PDF page 2 -->\n# Set #AL 02\nDoors: B01\n|1 Hinge|BB1|\n"
               "# Set #09\nDoors: C02\n|1 Closer|X1|\n").encode()
        metadata = dict(document_id="pdf_" + "b" * 64, source_pdf_sha256="b" * 64,
                        pdf_page_count=2, source_markdown_sha256=digest(raw))
        self.store.read_markdown.return_value = metadata, raw
        report = discover(raw.decode(), 2)
        pdf = self.workspace / "sample.pdf"
        import pymupdf
        with pymupdf.open() as document:
            document.new_page()
            document.new_page()
            document.save(pdf)
        metadata["source_pdf_sha256"] = digest(pdf.read_bytes())
        report.update(conversion_id=self.conf["markdown_conversion_id"], pdf_sha256=metadata["source_pdf_sha256"],
                      integrity=dict(rules_version=RULES_VERSION, edits=[], input_sha256=digest(raw),
                                     output_sha256=digest(raw)))
        folder = self.workspace / "gate"
        write_report(folder, pdf, report, raw.decode(), raw.decode())
        with patch("semantic_extraction.gate.gate_path", return_value=folder):
            run = BatchRun("window", self.workspace)
            config = dict(self.conf, window=["AL 02", "09"])
            run.retrieve(config, "test-model", self.provider, self.store)
            mapping = run.build(self.store)
            self.assertEqual(len(mapping), 1)
            entry = run._resolved()[0]
            self.assertEqual(entry["refs"], ["AL 02", "09"])
            self.assertNotIn("A101", entry["context"])
            candidate = json.loads(predicted([entry]))
            for item in candidate["hardware_sets"]:
                item["hardware_set_label"] = f"Set #{item['hardware_set_ref']}"
            run._validated(entry, json_bytes(candidate))
            candidate["hardware_sets"].reverse()
            with self.assertRaisesRegex(ExtractionError, "order_mismatch"):
                run._validated(entry, json_bytes(candidate))
            self.provider.extract.assert_not_called()
            self.store.reserve.assert_not_called()
            (folder / "derived.md").write_bytes(raw + b"tampered")
            with self.assertRaisesRegex(ExtractionError, "unverified_schedule_discovery"):
                BatchRun("tamper", self.workspace).retrieve(config, "test-model", self.provider, self.store)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.workspace = Path(temp.name)
        self.store = Mock()
        self.store._existing.return_value = None
        self.store.read_markdown.return_value = ({
            "project_id": "bridgeport", "document_id": "bridgeport",
            "source_pdf_sha256": "b" * 64, "pdf_page_count": 49,
            "source_markdown_sha256": "c" * 64,
        }, ("<!-- PDF page 1 -->\nCover\n<!-- PDF page 2 -->\nLegend\n" + synthetic_source()).encode())
        self.provider = Mock()
        self.provider.settings.return_value = {
            "auth_mode": "chatgpt", "cli_version": "test", "reasoning_effort": "low",
            "timeout_seconds": 2400,
        }
        self.conf = {"markdown_conversion_id": "a" * 64, "batch_size": 2, "mode": "experiment"}

    def prepare(self, run_id, *, config=None):
        run = BatchRun(run_id, self.workspace)
        run.retrieve(config or self.conf, "test-model", self.provider, self.store)
        mapping = run.build(self.store)
        self.assertEqual(len(mapping), 10)
        self.assertEqual(set(mapping[0]), {"SEMANTIC_RUN_ID", "SEMANTIC_BATCH_ID"})
        return run, mapping

    def test_first_call_retry_and_resume_of_successes(self):
        first, mapping = self.prepare("first")
        entry = first._entry(mapping[0]["SEMANTIC_BATCH_ID"])
        self.provider.extract.return_value = ProviderResult(predicted([entry]), {"input_tokens": 100,
                                                                                   "output_tokens": 50})
        first.process(entry["id"], self.provider, self.store)
        self.assertEqual(first.process(entry["id"], self.provider, self.store)["status"], "succeeded")
        self.provider.extract.assert_called_once()
        self.assertEqual(first.report()["success_count"], 1)
        self.assertIsNone(first.report()["usage"]["output_tokens"])
        second_entry = first._entry(mapping[1]["SEMANTIC_BATCH_ID"])
        self.provider.extract.side_effect = ProviderFailure("codex_timeout")
        with self.assertRaisesRegex(ProviderFailure, "codex_timeout"):
            first.process(second_entry["id"], self.provider, self.store)
        with self.assertRaisesRegex(ExtractionError, "use_new_run"):
            first.process(second_entry["id"], self.provider, self.store)
        self.assertEqual(self.provider.extract.call_count, 2)

        resumed, new_mapping = self.prepare("resumed", config={**self.conf, "resume_from_run_id": "first"})
        self.provider.extract.side_effect = None
        first_entry = resumed._entry(new_mapping[0]["SEMANTIC_BATCH_ID"])
        state = resumed.process(first_entry["id"], self.provider, self.store)
        self.assertEqual(state["reused_from"], entry["id"])
        self.assertIsNone(state["usage"])
        self.assertEqual(self.provider.extract.call_count, 2)
        retry_entry = resumed._entry(new_mapping[1]["SEMANTIC_BATCH_ID"])
        self.provider.extract.return_value = ProviderResult(predicted([retry_entry]), {"output_tokens": 12})
        self.assertEqual(resumed.process(retry_entry["id"], self.provider, self.store)["status"], "succeeded")
        self.assertEqual(self.provider.extract.call_count, 3)
        text = checked(resumed._folder(retry_entry), PROMPT, retry_entry["prompt_sha256"]).decode()
        self.assertIn("Heading #43", text)
        self.assertNotIn("Heading #41", text)
        self.assertNotIn("VESTIBULE 145", text)
        self.assertNotIn("{{ schedule_markdown }}", text)
        with self.assertRaisesRegex(ExtractionError, "incomplete_batch_manifest"):
            resumed.merge()
        with self.assertRaisesRegex(ExtractionError, "incomplete_batch_run"):
            resumed.finalize()

    def test_process_emits_batch_scoped_sanitized_activity(self):
        run, mapping = self.prepare("activity")
        entry = run._entry(mapping[0]["SEMANTIC_BATCH_ID"])

        def infer(request):
            request.activity({"event": "thread.started"})
            request.activity({"event": "turn.completed", "usage": {"input_tokens": 3}})
            return ProviderResult(predicted([entry]))

        self.provider.extract.side_effect = infer
        output = io.StringIO()
        with redirect_stdout(output):
            run.process(entry["id"], self.provider, self.store)
        records = [
            json.loads(line.removeprefix(ACTIVITY_PREFIX))
            for line in output.getvalue().splitlines() if line.startswith(ACTIVITY_PREFIX)
        ]
        self.assertEqual(
            [record["kind"] for record in records],
            ["batch_started", "codex_event", "codex_event", "batch_validated"],
        )
        self.assertEqual(records[0]["setRefs"], entry["refs"])
        self.assertEqual(records[-1]["validatedSets"], 2)
        self.assertNotIn("prompt.rendered", output.getvalue())
        self.assertNotIn("component_lines", output.getvalue())

    def test_completed_turn_does_not_checkpoint_a_coverage_failure(self):
        run, mapping = self.prepare("missing-line")
        entry = run._entry(mapping[0]["SEMANTIC_BATCH_ID"])

        def infer(request):
            request.activity({"event": "turn.completed"})
            candidate = json.loads(predicted([entry]))
            candidate["hardware_sets"][0]["component_lines"].clear()
            return ProviderResult(json_bytes(candidate))

        self.provider.extract.side_effect = infer
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaisesRegex(ExtractionError, "coverage_mismatch"):
            run.process(entry["id"], self.provider, self.store)
        self.assertIn('"kind":"batch_failed"', output.getvalue())
        self.assertNotIn('"kind":"batch_validated"', output.getvalue())
        self.assertFalse((run._folder(entry) / ARTIFACT).exists())

    def test_corrupt_success_is_not_reused(self):
        first, mapping = self.prepare("first")
        entry = first._entry(mapping[0]["SEMANTIC_BATCH_ID"])
        self.provider.extract.return_value = ProviderResult(predicted([entry]))
        first.process(entry["id"], self.provider, self.store)
        (first._folder(entry) / ARTIFACT).write_bytes(b"{}")
        resumed, new_mapping = self.prepare("resumed", config={**self.conf, "resume_from_run_id": "first"})
        with self.assertRaisesRegex(ExtractionError, "batch_snapshot_hash_mismatch"):
            resumed.process(new_mapping[0]["SEMANTIC_BATCH_ID"], self.provider, self.store)
        self.provider.extract.assert_called_once()

    def test_failed_valid_candidate_can_be_revalidated_without_another_model_call(self):
        first, mapping = self.prepare("first")
        entry = first._entry(mapping[0]["SEMANTIC_BATCH_ID"])
        self.provider.extract.return_value = ProviderResult(predicted([entry]), {"output_tokens": 10})
        with unittest.mock.patch.object(first, "_validated", side_effect=ExtractionError("old_validation_bug")):
            with self.assertRaisesRegex(ExtractionError, "old_validation_bug"):
                first.process(entry["id"], self.provider, self.store)
        self.assertEqual(first._load_state(entry)["status"], "failed")
        resumed, new_mapping = self.prepare("resumed", config={**self.conf, "resume_from_run_id": "first"})
        new_entry = resumed._entry(new_mapping[0]["SEMANTIC_BATCH_ID"])
        result = resumed.process(new_entry["id"], self.provider, self.store)
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["initial_validation_error"], "old_validation_bug")
        self.assertIsNone(result["usage"])
        self.provider.extract.assert_called_once()

    def test_incompatible_manifest_and_provider_failure_gate(self):
        first, mapping = self.prepare("first")
        entry = first._entry(mapping[0]["SEMANTIC_BATCH_ID"])
        self.provider.extract.side_effect = ProviderFailure("codex_usage_limit")
        with self.assertRaisesRegex(ProviderFailure, "codex_usage_limit"):
            first.process(entry["id"], self.provider, self.store)
        with self.assertRaisesRegex(ExtractionError, "provider_shared_failure_blocked"):
            first.process(mapping[1]["SEMANTIC_BATCH_ID"], self.provider, self.store)
        self.provider.extract.assert_called_once()
        self.assertFalse((first.root / ARTIFACT).exists())
        self.store.upload.assert_not_called()
        with self.assertRaisesRegex(ExtractionError, "run_config_changed"):
            first.retrieve({**self.conf, "batch_size": 5}, "test-model", self.provider, self.store)

    def test_complete_experiment_merges_locally_without_publishing(self):
        run, mapping = self.prepare("complete")
        def infer(_request):
            entry = run._entry(mapping[self.provider.extract.call_count - 1]["SEMANTIC_BATCH_ID"])
            return ProviderResult(predicted([entry]), {"input_tokens": 3, "output_tokens": 2})

        self.provider.extract.side_effect = infer
        for item in mapping:
            run.process(item["SEMANTIC_BATCH_ID"], self.provider, self.store)
        self.assertEqual(run.merge(), 20)
        self.assertEqual(run.finalize()["hardware_sets"], 20)
        self.assertEqual(run.report()["usage"]["output_tokens"], 20)
        self.assertEqual(digest((run.root / ARTIFACT).read_bytes()), run.manifest()["artifact_sha256"])
        run.publish(self.store)
        self.store.upload.assert_not_called()
        self.store.register.assert_not_called()

    def test_complete_document_requires_all_batches_before_stage_upload(self):
        conf = {**self.conf, "mode": "document", "batch_size": 20}
        run = BatchRun("document", self.workspace)
        run.retrieve(conf, "test-model", self.provider, self.store)
        self.assertEqual(run.manifest()["batch_size_policy_version"], "bridgeport-document-v1")
        self.assertEqual(run.manifest()["batch_size_source"], "explicit")
        mapping = run.build(self.store)
        self.assertEqual(len(mapping), 5)
        self.store.reserve.assert_called_once()
        with self.assertRaisesRegex(ExtractionError, "incomplete_batch_manifest"):
            run.merge()
        self.provider.extract.side_effect = lambda request: ProviderResult(
            predicted([run._entry(next(entry["SEMANTIC_BATCH_ID"] for entry in mapping
                                      if run._entry(entry["SEMANTIC_BATCH_ID"])["prompt_sha256"]
                                      == digest(request.prompt)))])
        )
        for item in mapping:
            run.process(item["SEMANTIC_BATCH_ID"], self.provider, self.store)
        self.assertEqual(run.merge(), 90)
        self.store.upload.return_value = "@stage/bridgeport/document/hardware_schedule.json"
        self.store.verify.side_effect = lambda record: (run.root / ARTIFACT).read_bytes()
        run.publish(self.store)
        run.publish(self.store)
        self.assertEqual(run.finalize(self.store)["hardware_sets"], 90)
        self.assertEqual(self.provider.extract.call_count, 5)
        self.assertEqual(self.store.register.call_count, 2)
        self.assertTrue(all(call.args[1] is True for call in self.store.register.call_args_list))

    def test_document_default_is_pinned_and_explicit_override_cannot_drift(self):
        conf = {"markdown_conversion_id": "a" * 64, "mode": "document"}
        run = BatchRun("document_default", self.workspace)
        run.retrieve(conf, "test-model", self.provider, self.store)
        self.assertEqual(run.manifest()["batch_size"], 20)
        self.assertEqual(run.manifest()["batch_size_source"], "document_default")
        self.assertEqual(len(run.build(self.store)), 5)
        run.retrieve(conf, "test-model", self.provider, self.store)
        with self.assertRaisesRegex(ExtractionError, "run_config_changed"):
            run.retrieve({**conf, "batch_size": 20}, "test-model", self.provider, self.store)
        with self.assertRaisesRegex(ExtractionError, "run_config_changed"):
            run.retrieve({**conf, "batch_size": 10}, "test-model", self.provider, self.store)
        override = BatchRun("document_override", self.workspace)
        override.retrieve({**conf, "batch_size": 10}, "test-model", self.provider, self.store)
        self.assertEqual(len(override.build(self.store)), 9)


class BatchRegistryTest(unittest.TestCase):
    @patch("semantic_extraction.storage.assert_target_session")
    def test_only_metadata_is_merged_and_succeeded_batch_is_immutable(self, _):
        cursor = Mock()
        cursor.fetchall.return_value = []
        store = SnowflakeStore(cursor)
        record = {
            "extraction_id": "a" * 64, "airflow_run_id": "run", "markdown_conversion_id": "b" * 64,
            "mode": "experiment", "batch_size": 2, "prompt_version": "1.0.0",
            "prompt_template_sha256": "c" * 64, "schema_version": "1.0.0",
            "schema_sha256": "d" * 64, "provider": "codex_cli", "model": "test",
            "provider_settings": {"cli": {"auth_mode": "chatgpt"}},
        }
        entry = {"id": "e" * 64, "ordinal": 1, "refs": ["41", "42"], "fingerprint": "f" * 64,
                 "context_sha256": "a" * 64, "prompt_sha256": "b" * 64,
                 "provider_schema_sha256": "c" * 64, "expected": {"hardware_sets": 2}}
        state = {"status": "succeeded", "artifact_sha256": "d" * 64,
                 "observed": {"hardware_sets": 2}, "usage": {"input_tokens": 14},
                 "raw_json_bytes": 200, "validated_json_bytes": 199}
        with patch.object(store, "batch_preflight"):
            store.batch_upsert(record, entry, state)
            sql, params = cursor.execute.call_args.args
            values = dict(zip(BATCH_COLUMNS, params, strict=True))
            self.assertIn("merge into", sql)
            self.assertIsNone(values["extraction_id"])
            self.assertIsNone(values["output_tokens"])
            self.assertEqual(values["input_tokens"], 14)
            self.assertNotIn("raw_text", str(values))
            cursor.fetchall.return_value = [(entry["fingerprint"], "succeeded", state["artifact_sha256"])]
            cursor.execute.reset_mock()
            store.batch_upsert(record, entry, state)
            self.assertEqual(cursor.execute.call_count, 1)
            with self.assertRaisesRegex(ExtractionError, "batch_registry_artifact_mismatch"):
                store.batch_upsert(record, entry, {**state, "artifact_sha256": "0" * 64})


if __name__ == "__main__":
    unittest.main()
