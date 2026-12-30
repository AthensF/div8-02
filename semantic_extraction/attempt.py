"""Run-local snapshots and replay rules for a semantic extraction attempt."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from ingestion.arrival import WORK

from .context import (
    PILOT_DOCUMENT, PROMPT_FILES, SCHEMAS, ExtractionError, assemble_bridgeport, digest,
    json_bytes, parse_run_conf, render_prompt, schema_bytes,
)
from .provider import PROVIDER_NAME, ProviderRequest
from .validation import structured_schema, validate_schedule

DAG_ID = "semantic_extraction"
WORKSPACE = WORK.parent / "semantic"
ARTIFACT = "hardware_schedule.json"
MANIFEST = "attempt.json"
CONTEXT = "schedule.md"
TEMPLATE = "prompt.template.md"
PROMPT = "prompt.rendered.md"
SCHEMA = "schema.json"
PROVIDER_SCHEMA = "provider.schema.json"
CANDIDATE = "candidate.json"
RESERVATION = "inference.started"


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class Attempt:
    def __init__(self, run_id, workspace=WORKSPACE, *, dag_id=DAG_ID):
        if not isinstance(run_id, str) or not run_id.strip() or len(run_id) > 250:
            raise ExtractionError("invalid_airflow_run_id")
        self.run_id = run_id
        self.id = digest(json_bytes([dag_id, run_id]))
        self.root = Path(workspace) / self.id

    def _write(self, name, data):
        with NamedTemporaryFile(dir=self.root, delete=False) as stream:
            temp = Path(stream.name)
            try:
                stream.write(data)
                stream.close()
                temp.replace(self.root / name)
            finally:
                temp.unlink(missing_ok=True)

    def _checked(self, name, expected):
        data = (self.root / name).read_bytes()
        if digest(data) != expected:
            raise ExtractionError("extraction_snapshot_hash_mismatch")
        return data

    def manifest(self):
        try:
            record = json.loads((self.root / MANIFEST).read_bytes())
        except FileNotFoundError:
            raise ExtractionError("attempt_not_prepared") from None
        if record.get("extraction_id") != self.id or record.get("airflow_run_id") != self.run_id:
            raise ExtractionError("extraction_snapshot_identity_mismatch")
        return record

    def _save(self, record):
        self._write(MANIFEST, json_bytes(record))

    def note_failure(self, code, usage=None):
        if (self.root / MANIFEST).is_file():
            record = self.manifest()
            record["error_code"] = code
            if usage is not None:
                record["usage"] = usage
            self._save(record)

    def retrieve(self, conf, model, provider, store):
        config = parse_run_conf(conf)
        self.root.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.root.mkdir(exist_ok=True, mode=0o700)
        if (self.root / MANIFEST).is_file():
            record = self.manifest()
            if any(record.get(key) != value for key, value in config.items()):
                raise ExtractionError("run_config_changed_use_new_run")
        else:
            record = {
                **config, "extraction_id": self.id, "airflow_run_id": self.run_id,
                "provider": PROVIDER_NAME, "model": model, "created_at": utc_now(),
            }
            self._save(record)
        if "prompt_sha256" in record:
            for name, key in ((CONTEXT, "markdown_sha256"), (TEMPLATE, "prompt_template_sha256"),
                              (PROMPT, "prompt_sha256"), (SCHEMA, "schema_sha256")):
                self._checked(name, record[key])
            if "provider_schema_sha256" in record:
                self._checked(PROVIDER_SCHEMA, record["provider_schema_sha256"])
            return

        metadata, markdown = store.read_markdown(config["markdown_conversion_id"])
        if metadata["project_id"] != PILOT_DOCUMENT or metadata["document_id"] != PILOT_DOCUMENT:
            raise ExtractionError("not_bridgeport_markdown")
        context = assemble_bridgeport(markdown.decode("utf-8"), metadata["pdf_page_count"])
        template = PROMPT_FILES[config["prompt_version"]].read_bytes()
        prompt = render_prompt(template.decode("utf-8"), context).encode("utf-8")
        schema = schema_bytes(SCHEMAS[config["schema_version"]])
        snapshots = {
            CONTEXT: (context.encode("utf-8"), "markdown_sha256"),
            TEMPLATE: (template, "prompt_template_sha256"),
            PROMPT: (prompt, "prompt_sha256"),
            SCHEMA: (schema, "schema_sha256"),
            PROVIDER_SCHEMA: (structured_schema(schema, context), "provider_schema_sha256"),
        }
        for name, (data, key) in snapshots.items():
            self._write(name, data)
            record[key] = digest(data)
        record.update(metadata, provider_settings=provider.settings(), error_code=None)
        self._save(record)

    def extract(self, provider, store):
        record = self.manifest()
        if "candidate_sha256" in record:
            self._checked(CANDIDATE, record["candidate_sha256"])
            return
        if (self.root / RESERVATION).exists():
            raise ExtractionError("provider_attempt_already_reserved_use_new_run")
        if "provider_schema_sha256" in record:
            schema = self._checked(PROVIDER_SCHEMA, record["provider_schema_sha256"])
        else:
            schema = self._checked(SCHEMA, record["schema_sha256"])
        prompt = self._checked(PROMPT, record["prompt_sha256"])
        if provider.settings() != record["provider_settings"]:
            raise ExtractionError("provider_settings_changed_use_new_run")
        # A new run is required after any ambiguous interruption of inference.
        try:
            fd = os.open(self.root / RESERVATION, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            raise ExtractionError("provider_attempt_already_reserved_use_new_run") from None
        os.close(fd)
        record.update(started_at=utc_now(), error_code=None)
        self._save(record)
        store.reserve(record)
        result = provider.extract(ProviderRequest(record["model"], prompt, schema))
        self._write(CANDIDATE, result.final_json)
        record.update(candidate_sha256=digest(result.final_json), usage=result.usage, cost_usd=result.cost_usd)
        self._save(record)

    def validate(self):
        record = self.manifest()
        model = SCHEMAS[record["schema_version"]]
        if digest(schema_bytes(model)) != record["schema_sha256"]:
            raise ExtractionError("pydantic_schema_changed_use_new_run")
        candidate = self._checked(CANDIDATE, record["candidate_sha256"])
        context = self._checked(CONTEXT, record["markdown_sha256"]).decode("utf-8")
        validated = validate_schedule(candidate, model, context)
        artifact = json_bytes(validated.model_dump(mode="json"))
        self._write(ARTIFACT, artifact)
        record.update(artifact_sha256=digest(artifact), error_code=None)
        self._save(record)
        return len(validated.hardware_sets)

    def validated_bytes(self):
        record = self.manifest()
        if not record.get("artifact_sha256"):
            raise ExtractionError("extraction_not_validated")
        return self._checked(ARTIFACT, record["artifact_sha256"])

    def validate_artifact(self, artifact):
        record = self.manifest()
        return validate_schedule(
            artifact, SCHEMAS[record["schema_version"]],
            self._checked(CONTEXT, record["markdown_sha256"]).decode("utf-8"),
        )

    def upload(self, store):
        record = self.manifest()
        self.validate_artifact(self.validated_bytes())
        stage_path = store.upload(record, self.root / ARTIFACT)
        record.update(stage_path=stage_path, error_code=None)
        self._save(record)

    def register(self, store, uploaded_id):
        record = self.manifest()
        succeeded = uploaded_id == self.id and bool(record.get("stage_path"))
        store.register(record, succeeded)
        if not succeeded:
            raise ExtractionError(record.get("error_code") or "upstream_task_failed")

    def verify(self, store):
        record = self.manifest()
        artifact = store.verify(record)
        if artifact != self.validated_bytes():
            raise ExtractionError("staged_artifact_hash_mismatch")
        return len(self.validate_artifact(artifact).hardware_sets)
