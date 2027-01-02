import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ingestion.arrival import ROOT
from ingestion.pdf_to_markdown import MARKDOWN, artifacts

from .attempt import ARTIFACT, CANDIDATE, CONTEXT, PROMPT, PROVIDER_SCHEMA, SCHEMA, TEMPLATE, Attempt
from .context import (
    PILOT_PAGES, PROMPT_FILES, SCHEMAS, ExtractionError, assemble_bridgeport, digest, json_bytes,
    marked_pages, parse_run_conf, render_prompt,
)
from .provider import CodexProvider, ProviderFailure, ProviderRequest, ProviderResult, _event_activity
from .schemas.v1 import HardwareSchedule
from .storage import REGISTRY_COLUMNS, SnowflakeStore, artifact_path
from .validation import source_coverage, structured_schema, validate_schedule, validate_shape

TEMPLATE_FILE = ROOT / "eval_set/schemas/v1.0_hardware_sets.example.json"
CONVERSION_ID = "a" * 64
CONF = {"markdown_conversion_id": CONVERSION_ID}


def bridgeport_fixture():
    text = {3: "Heading #001\n1 Single door D-001, Lobby.\n", 4: "| 2 | Sample hinge. |\n"}
    count = 49
    chunks = [{"metadata": {"page_number": n}, "text": text.get(n, f"Test page {n}\n")} for n in range(1, count + 1)]
    pdf_sha = "b" * 64
    markdown = artifacts("Test reference.pdf", pdf_sha, "2.3", count, chunks)[1][MARKDOWN]
    return {"project_id": "bridgeport", "document_id": "bridgeport", "pdf_page_count": count,
            "source_pdf_sha256": pdf_sha}, markdown


def synthetic_result():
    item_source = {"page_numbers": [4], "raw_text": "2 Sample hinge."}
    opening_source = {"page_numbers": [3], "raw_text": "Door D-001."}
    return {"hardware_sets": [{
        "hardware_set_ref": "001", "hardware_set_label": "Heading #001",
        "description": None, "fire_rating_raw": None, "quantity_basis": None,
        "operational_description": None, "notes": None,
        "source": {"page_numbers": [3, 4], "raw_text": "Heading #001\n2 Sample hinge."},
        "openings": [{
            "opening_tag": "D-001", "hardware_set_refs": ["001"], "description": None,
            "opening_type": None, "handing": None, "dimensions": None, "door_material": None,
            "frame_material": None, "notes": None, "source": opening_source,
        }],
        "opening_groups": [],
        "component_lines": [{
            "hardware_set_ref": "001", "quantity": 2, "quantity_unit": None,
            "component_description": "Sample hinge", "manufacturer": None, "product_code": None,
            "product_specification": None, "size": None, "finish": None, "provided_by": None,
            "notes": None, "source": item_source,
        }],
    }]}


class SchemaAndContextTest(unittest.TestCase):
    def test_contract_round_trips_the_example(self):
        original = TEMPLATE_FILE.read_bytes()
        self.assertEqual(validate_shape(original, HardwareSchedule).model_dump(mode="json"), json.loads(original))
        schema = SCHEMAS["1.0.0"].model_json_schema()
        for node in (schema, *schema["$defs"].values()):
            self.assertIs(node["additionalProperties"], False)
            self.assertEqual(set(node["properties"]), set(node["required"]))

    def test_nullable_keys_are_required_and_identifiers_are_strings(self):
        for name, mutate in {
            "missing": lambda x: x.pop("notes"),
            "string_type": lambda x: x.update(hardware_set_ref=1),
            "extra_forbidden": lambda x: x.update(estimated_quantity=2),
        }.items():
            with self.subTest(name=name), self.assertRaisesRegex(ExtractionError, name):
                sample = synthetic_result()
                mutate(sample["hardware_sets"][0])
                validate_shape(json_bytes(sample), HardwareSchedule)

    def test_prompt_keeps_page_markers_and_continuation_without_example(self):
        metadata, markdown = bridgeport_fixture()
        schedule = assemble_bridgeport(markdown.decode(), metadata["pdf_page_count"])
        template = PROMPT_FILES["1.0.0"].read_text()
        rendered = render_prompt(template, schedule)
        self.assertEqual(tuple(marked_pages(schedule)), PILOT_PAGES)
        self.assertIn("D-001, Lobby.\n\n\n<!-- PDF page 4 -->\n\n| 2 | Sample hinge. |", rendered)
        self.assertNotIn("VESTIBULE 145", rendered)
        self.assertNotIn("{{ schedule_markdown }}", rendered)
        self.assertNotIn("PDF page 2 -->", rendered)
        self.assertEqual(len(validate_schedule(json_bytes(synthetic_result()), HardwareSchedule, schedule).hardware_sets), 1)

    def test_incomplete_markdown_and_bad_conversion_selectors_fail(self):
        _, markdown = bridgeport_fixture()
        for damaged in (markdown.replace(b"PDF page 49", b"PDF page 50"), markdown.split(b"<!-- PDF page 40 -->")[0]):
            with self.assertRaisesRegex(ExtractionError, "page_sequence"):
                assemble_bridgeport(damaged.decode(), 49)
        for conf in ({"markdown_conversion_id": "../x"}, {**CONF, "prompt_version": "../x"}, {**CONF, "model": "x"}):
            with self.assertRaises(ExtractionError):
                parse_run_conf(conf)

    def test_missing_set_wrong_parent_and_out_of_range_citation_fail(self):
        _, full = bridgeport_fixture()
        schedule = assemble_bridgeport(full.decode(), 49)
        self.assertIn("Heading #001", schedule)
        for code, mutate in {
            "hardware_set_coverage_mismatch": lambda x: x["hardware_sets"].clear(),
            "component_set_reference_mismatch": lambda x: x["hardware_sets"][0]["component_lines"][0].update(hardware_set_ref="2"),
            "invalid_source_page_references": lambda x: x["hardware_sets"][0]["openings"][0]["source"].update(page_numbers=[2]),
            "set_heading_citation_mismatch": lambda x: x["hardware_sets"][0].update(hardware_set_label="Heading #2"),
        }.items():
            with self.subTest(code=code), self.assertRaisesRegex(ExtractionError, code):
                sample = synthetic_result()
                mutate(sample)
                validate_schedule(json_bytes(sample), HardwareSchedule, schedule)
        for data in (b'{"hardware_sets":[', b'{"hardware_sets":[],"hardware_sets":[]}'):
            with self.assertRaises(ExtractionError):
                validate_schedule(data, HardwareSchedule, schedule)

    def test_provider_schema_counts_source_headings_not_pages_or_fixture_sets(self):
        markdown = (
            "<!-- PDF page 3 -->\nHeading #001\n| 1 | Sample hinge |\n<!-- PDF page 4 -->\n"
            "| 1 | Sample plate |\nHeading #001\nHeading #9\n| 2 | Sample closer |"
        )
        canonical = json_bytes(HardwareSchedule.model_json_schema())
        projected = json.loads(structured_schema(canonical, markdown))
        self.assertEqual(projected["properties"]["hardware_sets"]["minItems"], 2)
        self.assertEqual(projected["properties"]["hardware_sets"]["maxItems"], 2)
        self.assertNotIn("minItems", json.loads(canonical)["properties"]["hardware_sets"])
        self.assertEqual(projected["$defs"]["HardwareSet"]["properties"]["component_lines"]["minItems"], 1)

    def test_heading_only_or_wrong_opening_candidates_do_not_pass_coverage(self):
        _, full = bridgeport_fixture()
        schedule = assemble_bridgeport(full.decode(), 49)
        tests = {
            "component_lines": lambda item: item["component_lines"].clear(),
            "openings": lambda item: item["openings"][0].update(opening_tag="D-002"),
        }
        for kind, mutate in tests.items():
            with self.subTest(kind=kind), self.assertRaisesRegex(ExtractionError, f"coverage_mismatch:{kind}"):
                result = synthetic_result()
                mutate(result["hardware_sets"][0])
                validate_schedule(json_bytes(result), HardwareSchedule, schedule)
        group = "|Item #42|| 5 Single doors 1-5, Sample corridor | LH |\n"
        schedule = schedule.replace("<!-- PDF page 4 -->", group + "<!-- PDF page 4 -->")
        evidence = source_coverage(marked_pages(schedule))["001"]
        self.assertEqual((evidence.quantified_rows, evidence.opening_tags, evidence.group_item_refs),
                         (1, {"D-001"}, {"42"}))
        with self.assertRaisesRegex(ExtractionError, "coverage_mismatch:opening_groups"):
            validate_schedule(json_bytes(synthetic_result()), HardwareSchedule, schedule)


class CodexTest(unittest.TestCase):
    @patch("semantic_extraction.provider.shutil.which", return_value="/opt/bin/codex")
    def test_uses_chatgpt_structured_output_and_does_not_inherit_secrets(self, _):
        expected = json_bytes(synthetic_result())
        adapter = CodexProvider(30)

        def run(argv, **kwargs):
            for secret in ("CODEX_API_KEY", "OPENAI_API_KEY", "SNOWFLAKE_ACCOUNT"):
                self.assertNotIn(secret, kwargs["env"])
            if "login" in argv:
                return SimpleNamespace(stdout=b"Logged in using ChatGPT", stderr=b"", returncode=0)
            self.assertEqual(kwargs["input"], b"Synthetic prompt")
            self.assertIn("--ignore-user-config", argv)
            self.assertIn('--no-subagents', argv)
            self.assertIn('forced_login_method="chatgpt"', argv)
            self.assertIn("shell_tool", argv)
            self.assertEqual(Path(argv[argv.index("--output-schema") + 1]).read_bytes(), b"{}")
            Path(argv[argv.index("--output-last-message") + 1]).write_bytes(expected)
            return SimpleNamespace(
                stdout=b'{"type":"turn.completed","usage":{"input_tokens":42,"output_tokens":4}}\n',
                stderr=b"", returncode=0,
            )

        with patch.dict(os.environ, dict(CODEX_API_KEY="fake", OPENAI_API_KEY="fake", SNOWFLAKE_ACCOUNT="fake")):
            with patch("semantic_extraction.provider.subprocess.run", side_effect=run) as invoked:
                result = adapter.extract(ProviderRequest("test-model", b"Synthetic prompt", b"{}"))
        self.assertEqual(invoked.call_count, 2)
        self.assertEqual(result, ProviderResult(expected, {"input_tokens": 42, "output_tokens": 4}))

    def test_activity_projection_is_sanitized(self):
        error = _event_activity(json_bytes({"type": "error", "message": "prompt and response details"}))
        self.assertEqual(error, {"event": "error"})
        tool = _event_activity(json_bytes({"type": "item.started", "item": {"type": "command_execution", "command": "cat secret"}}))
        self.assertEqual(tool, {"event": "item.started", "itemType": "other"})
        usage = _event_activity(json_bytes({
            "type": "turn.completed",
            "usage": {"input_tokens": 5, "output_tokens": 2, "unexpected": 99, "negative": -1},
        }))
        self.assertEqual(usage, {"event": "turn.completed", "usage": {"input_tokens": 5, "output_tokens": 2}})

    def test_streaming_stdout_reaches_observer_before_process_exit(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            sentinel = folder / "observer-acknowledged"
            executable = folder / "codex"
            executable.write_text("""#!/usr/bin/env python3
import json
import sys
import time
from pathlib import Path

sys.stderr.buffer.write(b"x" * 200000)
sys.stderr.buffer.flush()
assert len(sys.stdin.buffer.read()) == 1200000
sys.stdout.write('{"type":')
sys.stdout.flush()
print('"thread.started"}', flush=True)
sentinel = Path(sys.argv[1])
deadline = time.time() + 3
while not sentinel.exists() and time.time() < deadline:
    time.sleep(0.01)
if not sentinel.exists():
    sys.exit(3)
print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1}}), flush=True)
""")
            executable.chmod(0o700)
            with patch("semantic_extraction.provider.shutil.which", return_value=str(executable)):
                adapter = CodexProvider(5)
            observed = []

            def observe(line):
                observed.append(line)
                sentinel.write_text("seen")

            result = adapter._run(
                [str(sentinel)], folder, timeout=5, input=b"prompt" * 200000, observe=observe,
            )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(observed), 2)
        self.assertIn(b'"turn.completed"', result.stdout)
        self.assertEqual(len(result.stderr), 200000)

    def test_extract_projects_only_sanitized_live_events(self):
        expected = b'{"hardware_sets":[]}'
        with TemporaryDirectory() as temp:
            executable = Path(temp) / "codex"
            executable.write_text("""#!/usr/bin/env python3
import json
import sys
from pathlib import Path

args = sys.argv[1:]
if "login" in args:
    print("Logged in using ChatGPT")
    raise SystemExit(0)
sys.stdin.buffer.read()
print(json.dumps({"type": "thread.started", "thread_id": "sensitive-session-id"}), flush=True)
Path(args[args.index("--output-last-message") + 1]).write_bytes(b'{"hardware_sets":[]}')
print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 7, "output_tokens": 3}}), flush=True)
""")
            executable.chmod(0o700)
            with patch("semantic_extraction.provider.shutil.which", return_value=str(executable)):
                adapter = CodexProvider(5)
            events = []
            result = adapter.extract(ProviderRequest("test-model", b"prompt", b"{}", activity=events.append))
        self.assertEqual(result.final_json, expected)
        self.assertEqual(events, [
            {"event": "thread.started"},
            {"event": "turn.completed", "usage": {"input_tokens": 7, "output_tokens": 3}},
        ])
        self.assertNotIn("sensitive-session-id", repr(events))

    def test_streaming_timeout_terminates_the_child_process(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            pid_file = folder / "child.pid"
            executable = folder / "codex"
            executable.write_text("""#!/usr/bin/env python3
import os
import sys
import time
from pathlib import Path

Path(sys.argv[1]).write_text(str(os.getpid()))
time.sleep(30)
""")
            executable.chmod(0o700)
            with patch("semantic_extraction.provider.shutil.which", return_value=str(executable)):
                adapter = CodexProvider(1)
            with self.assertRaisesRegex(ProviderFailure, "codex_timeout"):
                adapter._run([str(pid_file)], folder, timeout=1, input=b"", observe=lambda _line: None)
            with self.assertRaises(ProcessLookupError):
                os.kill(int(pid_file.read_text()), 0)

    @patch("semantic_extraction.provider.shutil.which", return_value="/opt/bin/codex")
    def test_no_inference_when_signed_in_with_api_key(self, _):
        adapter = CodexProvider(30)
        status = SimpleNamespace(stdout=b"Logged in using an API key", stderr=b"", returncode=0)
        with patch.object(adapter, "_run", return_value=status) as run:
            with self.assertRaisesRegex(ProviderFailure, "chatgpt_sign_in_required"):
                adapter.extract(ProviderRequest("test-model", b"unsent", b"{}"))
        self.assertEqual(run.call_count, 1)

    @patch("semantic_extraction.provider.shutil.which", return_value="/opt/bin/codex")
    def test_rejects_incomplete_turn_distinct_from_a_refusal_payload(self, _):
        adapter = CodexProvider(30)
        auth = SimpleNamespace(stdout=b"Logged in using ChatGPT", stderr=b"", returncode=0)
        failed = SimpleNamespace(
            stdout=b'{"type":"turn.failed","error":{"message":"max_output_tokens"}}', stderr=b"", returncode=1,
        )
        with patch.object(adapter, "_run", side_effect=[auth, failed]):
            with self.assertRaisesRegex(ProviderFailure, "codex_output_incomplete"):
                adapter.extract(ProviderRequest("test-model", b"test", b"{}"))
        with self.assertRaisesRegex(ExtractionError, "invalid_or_incomplete_json"):
            validate_shape(b"I cannot fulfill that request.", HardwareSchedule)


class AttemptTest(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.attempt = Attempt("manual__first", Path(workspace.name))
        self.provider = Mock()
        self.provider.settings.return_value = {"auth_mode": "chatgpt"}
        self.provider.extract.return_value = ProviderResult(json_bytes(synthetic_result()), {"output_tokens": 200})
        self.store = Mock()
        self.store.read_markdown.return_value = bridgeport_fixture()
        self.store.upload.return_value = "@stage/example/hardware_schedule.json"

    def prepare(self):
        self.attempt.retrieve(CONF, "test-model", self.provider, self.store)

    def test_identical_retrieval_and_replay_keep_provenance_without_rerunning(self):
        self.prepare()
        self.prepare()
        self.store.read_markdown.assert_called_once_with(CONVERSION_ID)
        self.attempt.extract(self.provider, self.store)
        self.attempt.extract(self.provider, self.store)
        self.assertEqual(self.attempt.validate(), 1)
        self.attempt.upload(self.store)
        self.attempt.register(self.store, self.attempt.id)
        self.provider.extract.assert_called_once()
        record = self.attempt.manifest()
        for name, key in ((CONTEXT, "markdown_sha256"), (PROMPT, "prompt_sha256"),
                          (TEMPLATE, "prompt_template_sha256"), (SCHEMA, "schema_sha256"),
                          (PROVIDER_SCHEMA, "provider_schema_sha256"),
                          (ARTIFACT, "artifact_sha256")):
            self.assertEqual(record[key], digest((self.attempt.root / name).read_bytes()))
        self.assertEqual(digest(self.provider.extract.call_args.args[0].schema), record["provider_schema_sha256"])
        self.assertIsNone(record["cost_usd"])
        self.assertEqual(record["usage"]["output_tokens"], 200)
        self.store.register.assert_called_once_with(record, True)
        self.assertNotEqual(Attempt("manual__second").id, self.attempt.id)

    def test_inference_failure_cannot_be_replayed_and_has_no_published_payload(self):
        self.prepare()
        self.provider.extract.side_effect = ProviderFailure("codex_timeout")
        with self.assertRaisesRegex(ProviderFailure, "codex_timeout"):
            self.attempt.extract(self.provider, self.store)
        self.attempt.note_failure("codex_timeout")
        with self.assertRaisesRegex(ExtractionError, "already_reserved"):
            self.attempt.extract(self.provider, self.store)
        self.provider.extract.assert_called_once()
        with self.assertRaisesRegex(ExtractionError, "codex_timeout"):
            self.attempt.register(self.store, "")
        self.store.register.assert_called_once_with(self.attempt.manifest(), False)
        self.store.upload.assert_not_called()

    def test_corrupt_candidate_cannot_be_validated_or_uploaded(self):
        self.prepare()
        self.attempt.extract(self.provider, self.store)
        (self.attempt.root / CANDIDATE).write_bytes(b"{}")
        with self.assertRaisesRegex(ExtractionError, "snapshot_hash_mismatch"):
            self.attempt.validate()
        with self.assertRaisesRegex(ExtractionError, "not_validated"):
            self.attempt.upload(self.store)
        self.store.upload.assert_not_called()


class StorageTest(unittest.TestCase):
    @patch("semantic_extraction.storage.assert_target_session")
    def test_skipped_upload_is_only_accepted_if_stage_bytes_match(self, _):
        cursor = Mock()
        store = SnowflakeStore(cursor)
        record = {
            "extraction_id": "b" * 64, "markdown_conversion_id": CONVERSION_ID,
            "prompt_version": "1.0.0", "schema_version": "1.0.0",
            "document_id": "bridgeport", "artifact_sha256": digest(b"Validated artifact"),
        }
        with TemporaryDirectory() as temp:
            path = Path(temp) / ARTIFACT
            path.write_bytes(b"Validated artifact")
            with patch.object(store, "preflight"), patch.object(store, "_existing", return_value=("running", None, None)):
                with patch("semantic_extraction.storage._rows", return_value=[{"status": "SKIPPED"}]):
                    cursor.fetchall.return_value = [("one staged file",)]
                    with patch("semantic_extraction.storage._get_file", return_value=b"Validated artifact"):
                        self.assertTrue(store.upload(record, path).endswith(f"/{ARTIFACT}"))
                    with patch("semantic_extraction.storage._get_file", return_value=b"Different content"):
                        with self.assertRaisesRegex(ExtractionError, "staged_artifact_hash_mismatch"):
                            store.upload(record, path)
            put_calls = [call.args[0] for call in cursor.execute.call_args_list if call.args[0].startswith("put ")]
            self.assertEqual(len(put_calls), 2)
            self.assertTrue(all("overwrite=false" in call for call in put_calls))

    @patch("semantic_extraction.storage.assert_target_session")
    def test_registered_failure_does_not_expose_an_artifact_path_or_charge(self, _):
        cursor = Mock()
        store = SnowflakeStore(cursor)
        record = {"extraction_id": "a" * 64, "stage_path": "@stage/file.json", "provider_schema_sha256": "c" * 64,
                  "artifact_sha256": "b" * 64, "error_code": "codex_timeout",
                  "usage": {"input_tokens": 42, "unexpected": 100}}
        with patch.object(store, "preflight"):
            store.register(record, False)
        statement, parameters = cursor.execute.call_args.args
        values = dict(zip(REGISTRY_COLUMNS, parameters, strict=True))
        self.assertIn("registry.status not in ('succeeded', 'incomplete')", statement)
        self.assertEqual(values["status"], "failed")
        self.assertEqual(values["input_tokens"], 42)
        self.assertIsNone(values["stage_path"])
        self.assertIsNone(values["artifact_sha256"])
        self.assertIsNone(values["cost_usd"])
        self.assertEqual(json.loads(values["provider_settings"])["output_schema_sha256"], "c" * 64)
        self.assertNotIn("unexpected", statement)

    @patch("semantic_extraction.storage.assert_target_session")
    def test_historical_incomplete_artifact_cannot_be_verified_or_republished(self, _):
        cursor = Mock()
        store = SnowflakeStore(cursor)
        record = {
            "extraction_id": "b" * 64, "markdown_conversion_id": CONVERSION_ID,
            "prompt_version": "1.0.0", "schema_version": "1.0.0",
            "document_id": "bridgeport", "artifact_sha256": digest(b"Historical artifact"),
        }
        record["stage_path"] = artifact_path(record)
        with patch.object(store, "preflight"), patch.object(
            store, "_existing", return_value=("incomplete", record["stage_path"], record["artifact_sha256"]),
        ):
            with self.assertRaisesRegex(ExtractionError, "staged_artifact_marked_incomplete"):
                store.verify(record)
            with self.assertRaisesRegex(ExtractionError, "staged_artifact_marked_incomplete"):
                store.register(record, True)
        cursor.execute.assert_not_called()
