"""Stage JSON artifacts and MERGE metadata in the configured Snowflake schema."""

import re
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from ingestion.arrival import conversion_id_valid
from ingestion.pdf_to_markdown import MARKDOWN
from ingestion.upload_markdown import NAMESPACE, STAGE as MARKDOWN_STAGE, TABLE_NAME, _rows, assert_target_session

from .attempt import ARTIFACT, utc_now
from .context import PILOT_DOCUMENT, PROMPT_FILES, SCHEMAS, ExtractionError, digest, json_bytes, marked_pages
from .provider import USAGE_FIELDS

STAGE_NAME = "SEMANTIC_EXTRACTION_STAGE"
REGISTRY_NAME = "SEMANTIC_EXTRACTION_REGISTRY"
STAGE = f"@{NAMESPACE}.{STAGE_NAME}"
REGISTRY = f"{NAMESPACE}.{REGISTRY_NAME}"
BATCH_REGISTRY_NAME = "SEMANTIC_EXTRACTION_BATCH_REGISTRY"
BATCH_REGISTRY = f"{NAMESPACE}.{BATCH_REGISTRY_NAME}"
STAGE_COMMENT = "Semantic extraction: validated JSON artifacts"
REGISTRY_COMMENT = "Semantic extraction: one row per extraction attempt"
STAGE_FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.json")

REGISTRY_COLUMNS = (
    "extraction_id", "markdown_conversion_id", "airflow_run_id", "project_id", "document_id",
    "source_pdf_sha256", "markdown_sha256", "prompt_version", "prompt_template_sha256", "prompt_sha256",
    "schema_version", "schema_sha256", "provider", "model", "provider_settings",
    *USAGE_FIELDS, "cost_usd", "stage_path", "artifact_sha256", "status", "error_code",
    "created_at", "started_at", "finished_at",
)
BATCH_COLUMNS = (
    "batch_id", "extraction_id", "airflow_run_id", "markdown_conversion_id",
    "mode", "batch_size", "batch_ordinal", "first_set_ref", "last_set_ref", "set_refs",
    "fingerprint", "markdown_sha256", "prompt_version", "prompt_template_sha256", "prompt_sha256",
    "schema_version", "schema_sha256", "provider_schema_sha256", "provider", "model",
    "provider_settings", *USAGE_FIELDS, "cost_usd", "expected", "observed",
    "raw_json_bytes", "validated_json_bytes", "elapsed_seconds", "artifact_sha256",
    "reused_from", "status", "error_code", "initial_validation_error", "started_at", "finished_at",
)


def artifact_path(record):
    conversion = record["markdown_conversion_id"]
    extraction = record["extraction_id"]
    prompt, schema = record["prompt_version"], record["schema_version"]
    if not (conversion_id_valid(conversion) and conversion_id_valid(extraction)
            and prompt in PROMPT_FILES and schema in SCHEMAS and (
                record["document_id"] == PILOT_DOCUMENT or (
                    conversion_id_valid(record.get("source_pdf_sha256"))
                    and record["document_id"] == "pdf_" + record["source_pdf_sha256"]
                ))):
        raise ExtractionError("invalid_stage_artifact_path")
    return f"{STAGE}/{record['document_id']}/{conversion}/{prompt}/{schema}/{extraction}/{ARTIFACT}"


def _get_file(cursor, path, filename):
    with TemporaryDirectory(prefix="schedule-stage-") as temp:
        location = temp.replace("'", "''")
        cursor.execute(f"get {path} 'file://{location}/'")
        downloaded = Path(temp) / filename
        if not downloaded.is_file() or len(cursor.fetchall()) != 1:
            raise ExtractionError("expected_staged_file_not_downloaded")
        return downloaded.read_bytes()


def _check_objects(cursor, require):
    for object_kind, name, kind_column, kind, comment in (
        ("STAGES", STAGE_NAME, "type", "INTERNAL", STAGE_COMMENT),
        ("OBJECTS", REGISTRY_NAME, "kind", "TABLE", REGISTRY_COMMENT),
    ):
        cursor.execute(f"show {object_kind} like '{name}' in schema {NAMESPACE}")
        records = [row for row in _rows(cursor) if row["name"] == name]
        if require and not records:
            raise ExtractionError("semantic_landing_not_bootstrapped")
        if any(row[kind_column] != kind or row["comment"] != comment for row in records):
            raise ExtractionError("semantic_landing_object_name_collision")


class SnowflakeStore:
    def __init__(self, cursor):
        assert_target_session(cursor)
        self.cursor = cursor

    def preflight(self, *, require):
        _check_objects(self.cursor, require)

    def upload_stage_file(self, directory, filename, payload):
        """PUT one immutable JSON file below the extraction stage and verify its bytes."""
        if (not isinstance(directory, str) or not directory.startswith(f"{STAGE}/")
                or not STAGE_FILE_NAME.fullmatch(filename)):
            raise ExtractionError("invalid_stage_file_path")
        self.preflight(require=True)
        with BytesIO(payload) as stream:
            self.cursor.execute(
                f"put file:///upload/{filename} {directory}/ "
                "auto_compress=false overwrite=false",
                file_stream=stream,
            )
            result = _rows(self.cursor)
        if len(result) != 1 or result[0]["status"].upper() not in {"UPLOADED", "SKIPPED"}:
            raise ExtractionError("semantic_stage_file_upload_failed")
        path = f"{directory}/{filename}"
        self.verify_stage_file(path, filename, digest(payload))
        return path

    def verify_stage_file(self, path, filename, expected_sha256):
        if (not isinstance(path, str) or not path.startswith(f"{STAGE}/")
                or not conversion_id_valid(expected_sha256)
                or not STAGE_FILE_NAME.fullmatch(filename)):
            raise ExtractionError("invalid_stage_file_path")
        self.cursor.execute(f"list {path}")
        if len(self.cursor.fetchall()) != 1:
            raise ExtractionError("semantic_stage_file_not_found")
        staged = _get_file(self.cursor, path, filename)
        if digest(staged) != expected_sha256:
            raise ExtractionError("staged_file_hash_mismatch")
        return staged

    def batch_preflight(self):
        self.preflight(require=True)
        self.cursor.execute(f"show objects like '{BATCH_REGISTRY_NAME}' in schema {NAMESPACE}")
        matches = [row for row in _rows(self.cursor) if row["name"] == BATCH_REGISTRY_NAME]
        if len(matches) != 1 or matches[0]["kind"] != "TABLE":
            raise ExtractionError("batch_landing_not_bootstrapped")

    def batch_upsert(self, record, entry, state):
        self.batch_preflight()
        self.cursor.execute(
            f"select fingerprint, status, artifact_sha256 from {BATCH_REGISTRY} where batch_id = %s",
            (entry["id"],),
        )
        existing = self.cursor.fetchall()
        if len(existing) > 1 or existing and existing[0][0] != entry["fingerprint"]:
            raise ExtractionError("batch_registry_identity_mismatch")
        if existing and existing[0][1] == "succeeded":
            if state["status"] != "succeeded" or existing[0][2] != state.get("artifact_sha256"):
                raise ExtractionError("batch_registry_artifact_mismatch")
            return
        usage = state.get("usage") or {}
        values = dict(
            batch_id=entry["id"], extraction_id=record["extraction_id"] if record["mode"] == "document" else None,
            airflow_run_id=record["airflow_run_id"], markdown_conversion_id=record["markdown_conversion_id"],
            mode=record["mode"], batch_size=record["batch_size"], batch_ordinal=entry["ordinal"],
            first_set_ref=entry["refs"][0], last_set_ref=entry["refs"][-1],
            set_refs=json_bytes(entry["refs"]).decode().strip(), fingerprint=entry["fingerprint"],
            markdown_sha256=entry["context_sha256"], prompt_version=record["prompt_version"],
            prompt_template_sha256=record["prompt_template_sha256"], prompt_sha256=entry["prompt_sha256"],
            schema_version=record["schema_version"], schema_sha256=record["schema_sha256"],
            provider_schema_sha256=entry["provider_schema_sha256"], provider=record["provider"],
            model=record["model"], provider_settings=json_bytes(record["provider_settings"]["cli"]).decode().strip(),
            cost_usd=state.get("cost_usd"), expected=json_bytes(entry["expected"]).decode().strip(),
            observed=json_bytes(state["observed"]).decode().strip() if state.get("observed") else None,
            raw_json_bytes=state.get("raw_json_bytes"),
            validated_json_bytes=state.get("validated_json_bytes"),
            elapsed_seconds=state.get("elapsed_seconds"), artifact_sha256=state.get("artifact_sha256"),
            reused_from=state.get("reused_from"), status=state["status"], error_code=state.get("error_code"),
            initial_validation_error=state.get("initial_validation_error"),
            started_at=state.get("started_at"), finished_at=state.get("finished_at"), **{
                key: usage.get(key) for key in USAGE_FIELDS
            },
        )
        source = ", ".join(f"%s as {column}" for column in BATCH_COLUMNS)
        updates = ", ".join(f"{column} = incoming.{column}" for column in BATCH_COLUMNS
                            if column not in ("batch_id", "started_at"))
        names = ", ".join(BATCH_COLUMNS)
        fields = ", ".join(f"incoming.{column}" for column in BATCH_COLUMNS)
        self.cursor.execute(
            f"""merge into {BATCH_REGISTRY} as registry
                using (select {source}) as incoming on registry.batch_id = incoming.batch_id
                when matched and registry.status != 'succeeded' then update set {updates}
                when not matched then insert ({names}) values ({fields})""",
            tuple(values[column] for column in BATCH_COLUMNS),
        )

    def read_markdown(self, conversion):
        if not conversion_id_valid(conversion):
            raise ExtractionError("invalid_markdown_conversion_id")
        self.cursor.execute(
            f"""select project_id, document_id, source_pdf_sha256, pdf_page_count, pdf_page_number, markdown
                from {NAMESPACE}.{TABLE_NAME}
                where conversion_id = %s
                order by pdf_page_number""",
            (conversion,),
        )
        rows = self.cursor.fetchall()
        if not rows:
            raise ExtractionError("markdown_conversion_not_found")
        project, document, pdf_hash, page_count = rows[0][:4]
        legacy = document == PILOT_DOCUMENT
        if not conversion_id_valid(pdf_hash) or project != document or not (legacy or document == f"pdf_{pdf_hash}"):
            raise ExtractionError("invalid_markdown_identity")
        if page_count != len(rows) or (legacy and page_count != 49) or (
            tuple(row[4] for row in rows) != tuple(range(1, len(rows) + 1))
        ) or any(
            row[:4] != rows[0][:4] for row in rows
        ):
            raise ExtractionError("unexpected_markdown_page_rows")
        name = "bridgeport.md" if legacy else MARKDOWN
        path = f"{MARKDOWN_STAGE}/{conversion}/{name}"
        staged = _get_file(self.cursor, path, name)
        pages = marked_pages(staged.decode("utf-8"))
        if list(pages.items()) != [(page, f"\n\n{text}\n\n") for _, _, _, _, page, text in rows]:
            raise ExtractionError("staged_markdown_differs_from_page_rows")
        return {
            "project_id": project, "document_id": document, "source_pdf_sha256": pdf_hash,
            "pdf_page_count": page_count, "source_markdown_path": path, "source_markdown_sha256": digest(staged),
        }, staged

    def _existing(self, extraction_id):
        self.cursor.execute(
            f"""select status, stage_path, artifact_sha256
                from {REGISTRY}
                where extraction_id = %s""",
            (extraction_id,),
        )
        rows = self.cursor.fetchall()
        if len(rows) > 1:
            raise ExtractionError("duplicate_extraction_registry_id")
        return rows[0] if rows else None

    def reserve(self, record):
        self.preflight(require=True)
        if self._existing(record["extraction_id"]):
            raise ExtractionError("provider_attempt_already_registered_use_new_run")
        self._merge(record, "running")

    def upload(self, record, artifact):
        self.preflight(require=True)
        path = artifact_path(record)
        existing = self._existing(record["extraction_id"])
        if existing is None:
            raise ExtractionError("provider_attempt_not_registered")
        if existing[0] == "incomplete":
            raise ExtractionError("staged_artifact_marked_incomplete")
        if existing[0] == "succeeded" and existing[1:] != (path, record["artifact_sha256"]):
            raise ExtractionError("verified_registry_artifact_mismatch")
        with artifact.open("rb") as stream:
            self.cursor.execute(
                f"put file:///upload/{ARTIFACT} {path.rsplit('/', 1)[0]}/ "
                "auto_compress=false overwrite=false",
                file_stream=stream,
            )
            result = _rows(self.cursor)
        if len(result) != 1 or result[0]["status"].upper() not in {"UPLOADED", "SKIPPED"}:
            raise ExtractionError("semantic_artifact_upload_failed")
        self._verify_bytes(record, path)
        return path

    def _verify_bytes(self, record, path):
        self.cursor.execute(f"list {path}")
        if len(self.cursor.fetchall()) != 1:
            raise ExtractionError("semantic_stage_artifact_not_found")
        staged = _get_file(self.cursor, path, ARTIFACT)
        if digest(staged) != record["artifact_sha256"]:
            raise ExtractionError("staged_artifact_hash_mismatch")
        return staged

    def verify(self, record):
        path = artifact_path(record)
        existing = self._existing(record["extraction_id"])
        if existing and existing[0] == "incomplete":
            raise ExtractionError("staged_artifact_marked_incomplete")
        if existing != ("succeeded", path, record["artifact_sha256"]):
            raise ExtractionError("verified_registry_artifact_mismatch")
        return self._verify_bytes(record, path)

    def register(self, record, succeeded):
        self.preflight(require=True)
        if succeeded:
            if artifact_path(record) != record["stage_path"]:
                raise ExtractionError("verified_registry_artifact_mismatch")
            existing = self._existing(record["extraction_id"])
            if existing and existing[0] == "incomplete":
                raise ExtractionError("staged_artifact_marked_incomplete")
        self._merge(record, "succeeded" if succeeded else "failed")

    def _merge(self, record, status):
        settings = dict(record.get("provider_settings") or {})
        if "provider_schema_sha256" in record:
            settings["output_schema_sha256"] = record["provider_schema_sha256"]
        values = {
            **record, **(record.get("usage") or {}),
            "provider_settings": json_bytes(settings).decode().strip() if settings else None,
            "status": status,
            "stage_path": record.get("stage_path") if status == "succeeded" else None,
            "artifact_sha256": record.get("artifact_sha256") if status == "succeeded" else None,
            "error_code": ((record.get("error_code") or "upstream_task_failed") if status == "failed" else None),
            "finished_at": utc_now() if status != "running" else None,
        }
        source = ", ".join(f"%s as {key}" for key in REGISTRY_COLUMNS)
        updates = ", ".join(f"{key} = incoming.{key}" for key in REGISTRY_COLUMNS if key not in {
            "extraction_id", "created_at",
        })
        names = ", ".join(REGISTRY_COLUMNS)
        fields = ", ".join(f"incoming.{key}" for key in REGISTRY_COLUMNS)
        # A replay may promote a failed upload, but cannot replace a terminal artifact record.
        self.cursor.execute(
            f"""merge into {REGISTRY} as registry
                using (select {source}) as incoming
                on registry.extraction_id = incoming.extraction_id
                when matched and registry.status not in ('succeeded', 'incomplete') and incoming.status != 'running'
                    then update set {updates}
                when not matched then insert ({names}) values ({fields})""",
            tuple(values.get(key) for key in REGISTRY_COLUMNS),
        )
