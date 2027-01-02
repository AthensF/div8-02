"""Checkpointed, subscription-only inference for one mapped batch at a time."""

import json
import os
import re
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from .attempt import ARTIFACT, CONTEXT, MANIFEST, SCHEMA, TEMPLATE, Attempt, utc_now
from .batching import VERSION, discovered_batches, make_batches, merge_batches, parse_batch_conf, split_sets
from .context import (
    PILOT_DOCUMENT, PROMPT_FILES, SCHEMAS, ExtractionError, assemble_bridgeport,
    digest, json_bytes, render_prompt, schema_bytes,
)
from .provider import PROVIDER_NAME, ProviderFailure, ProviderRequest, USAGE_FIELDS
from .gate import verified_schedule
from .validation import structured_schema, validate_schedule, validate_shape

DAG_ID = "semantic_extraction_batched"
BATCH_MANIFEST = "batch_manifest.json"
STATE = "state.json"
PROMPT = "prompt.rendered.md"
OUTPUT_SCHEMA = "provider.schema.json"
CANDIDATE = "candidate.json"
RESERVATION = "inference.started"
BLOCKED = "provider.blocked"
ACTIVITY_PREFIX = "DIV8_CODEX_ACTIVITY:"


def batch_activity(kind, **fields):
    payload = {"v": 1, "kind": kind, "at": utc_now(), **fields}
    try:
        print(ACTIVITY_PREFIX + json.dumps(payload, separators=(",", ":"), sort_keys=True), flush=True)
    except OSError:
        # Log delivery is not part of the checkpoint contract.
        pass


def atomic_write(folder, filename, data):
    with NamedTemporaryFile(dir=folder, delete=False) as stream:
        path = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            path.replace(folder / filename)
        finally:
            path.unlink(missing_ok=True)


def checked(folder, filename, expected):
    data = (folder / filename).read_bytes()
    if digest(data) != expected:
        raise ExtractionError("batch_snapshot_hash_mismatch")
    return data


def counts(schedule):
    return dict(hardware_sets=len(schedule.hardware_sets),
                openings=sum(len(s.openings) for s in schedule.hardware_sets),
                opening_groups=sum(len(s.opening_groups) for s in schedule.hardware_sets),
                component_lines=sum(len(s.component_lines) for s in schedule.hardware_sets))


class BatchRun(Attempt):
    def __init__(self, run_id, workspace=None):
        if workspace is None:
            super().__init__(run_id, dag_id=DAG_ID)
        else:
            super().__init__(run_id, workspace, dag_id=DAG_ID)

    def retrieve(self, conf, model, provider, store):
        config = parse_batch_conf(conf)
        self.root.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.root.mkdir(exist_ok=True, mode=0o700)
        if (self.root / MANIFEST).exists():
            record = self.manifest()
            if record.get("window") != config.get("window"):
                raise ExtractionError("run_config_changed_use_new_run")
            if record.get("discovery_sha256") and config["mode"] == "document":
                config["batch_size_policy_version"] = "discovery-document-v1"
            legacy = (record.get("mode") == "document"
                      and record.get("batch_size_policy_version") is None
                      and config.get("batch_size_source") == "explicit")
            if any(record.get(key) != value for key, value in config.items()
                   if not legacy or key not in {"batch_size_policy_version", "batch_size_source"}):
                raise ExtractionError("run_config_changed_use_new_run")
            for name, key in ((CONTEXT, "markdown_sha256"), (TEMPLATE, "prompt_template_sha256"),
                              (SCHEMA, "schema_sha256")):
                checked(self.root, name, record[key])
            if record["model"] != model or record["provider_settings"]["cli"] != provider.settings():
                raise ExtractionError("provider_settings_changed_use_new_run")
            return
        metadata, markdown = store.read_markdown(config["markdown_conversion_id"])
        if metadata["document_id"] == PILOT_DOCUMENT:
            if "window" in config:
                raise ExtractionError("legacy_experiment_uses_fixed_window")
            source = assemble_bridgeport(markdown.decode("utf-8"), metadata["pdf_page_count"]).encode("utf-8")
        else:
            if config["mode"] == "experiment" and "window" not in config:
                raise ExtractionError("missing_experiment_window")
            source, report, presentation = verified_schedule(config["markdown_conversion_id"], metadata, markdown)
            if config["mode"] == "document":
                config["batch_size_policy_version"] = "discovery-document-v1"
            payload = json_bytes(report)
            atomic_write(self.root, "discovery.json", payload)
            atomic_write(self.root, "presentation.json", presentation)
            config.update(discovery_sha256=digest(payload), presentation_sha256=digest(presentation),
                          document_refs=[s["ref"] for s in report["sets"]])
        template = PROMPT_FILES[config["prompt_version"]].read_bytes()
        schema = schema_bytes(SCHEMAS[config["schema_version"]])
        settings = provider.settings()
        record = {
            **config, **metadata, "extraction_id": self.id, "airflow_run_id": self.run_id,
            "provider": PROVIDER_NAME, "model": model, "created_at": utc_now(),
            "markdown_sha256": digest(source), "prompt_template_sha256": digest(template),
            "schema_sha256": digest(schema), "prompt_sha256": None,
            "provider_settings": {"cli": settings, "strategy": "hardware_set_batches",
                                  "batch_size": config["batch_size"], "mode": config["mode"],
                                  "resume_from_run_id": config["resume_from_run_id"],
                                  "batch_size_policy_version": config.get("batch_size_policy_version"),
                                  "batch_size_source": config.get("batch_size_source"),
                                  "validation_version": VERSION},
        }
        for name, data in ((CONTEXT, source), (TEMPLATE, template), (SCHEMA, schema)):
            atomic_write(self.root, name, data)
        if "discovery_sha256" in config:
            record["provider_settings"].update(discovery_sha256=config["discovery_sha256"],
                                               presentation_sha256=config["presentation_sha256"])
        self._save(record)

    def _batches(self):
        record = self.manifest()
        data = checked(self.root, BATCH_MANIFEST, record["batch_manifest_sha256"])
        manifest = json.loads(data)
        if manifest["extraction_id"] != self.id or len(manifest["batches"]) != len(
            {item["id"] for item in manifest["batches"]}
        ):
            raise ExtractionError("invalid_batch_manifest")
        return manifest["batches"]

    def _folder(self, entry):
        return self.root / "batches" / f"{entry['ordinal']:04d}"

    def _load_state(self, entry):
        folder = self._folder(entry)
        path = folder / STATE
        state = json.loads(path.read_bytes()) if path.is_file() else {}
        if state and (state.get("batch_id") != entry["id"] or state.get("fingerprint") != entry["fingerprint"]):
            raise ExtractionError("batch_identity_mismatch")
        return state

    def _save_state(self, entry, state):
        atomic_write(self._folder(entry), STATE, json_bytes(state))

    def build(self, store):
        record = self.manifest()
        context = checked(self.root, CONTEXT, record["markdown_sha256"]).decode("utf-8")
        template = checked(self.root, TEMPLATE, record["prompt_template_sha256"]).decode("utf-8")
        schema = checked(self.root, SCHEMA, record["schema_sha256"])
        if "discovery_sha256" in record:
            report = json.loads(checked(self.root, "discovery.json", record["discovery_sha256"]))
            groups = discovered_batches(context, report, record["batch_size"], record.get("window"))
            record["selected_refs"] = [ref for group in groups for ref in group["refs"]]
        else:
            groups = make_batches(split_sets(context), record["batch_size"], record["mode"])
        entries = []
        for group in groups:
            ordinal = group["ordinal"]
            folder = self.root / "batches" / f"{ordinal:04d}"
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            source = group["context"].encode("utf-8")
            prompt = render_prompt(template, group["context"]).encode("utf-8")
            output_schema = structured_schema(schema, group["context"], evidence=group["evidence"])
            fingerprint = digest(json_bytes([
                VERSION, record["source_markdown_sha256"], record["markdown_sha256"],
                record["prompt_template_sha256"], record["schema_sha256"], record["model"],
                record["provider_settings"]["cli"], record["batch_size"], record["mode"],
                group["refs"], group["start"], group["end"], digest(prompt), digest(output_schema),
                *([record["discovery_sha256"], record.get("window")] if "discovery_sha256" in record else []),
            ]))
            entry = {k: group[k] for k in ("ordinal", "refs", "start", "end", "evidence")}
            entry.update(id=digest(json_bytes([self.id, ordinal])), fingerprint=fingerprint,
                         context_sha256=digest(source), prompt_sha256=digest(prompt),
                         provider_schema_sha256=digest(output_schema),
                         expected=dict(hardware_sets=len(group["refs"]),
                                       component_lines=sum(e["quantified_rows"] + len(e["standalone"])
                                                           for e in group["evidence"].values()),
                                       openings=sum(len(e["opening_tags"]) for e in group["evidence"].values()),
                                       opening_groups=sum(len(e["group_item_refs"]) for e in group["evidence"].values())))
            for filename, data, key in ((CONTEXT, source, "context_sha256"),
                                        (PROMPT, prompt, "prompt_sha256"),
                                        (OUTPUT_SCHEMA, output_schema, "provider_schema_sha256")):
                path = folder / filename
                if path.exists():
                    checked(folder, filename, entry[key])
                else:
                    atomic_write(folder, filename, data)
            entries.append(entry)
        manifest = dict(version=VERSION, extraction_id=self.id, mode=record["mode"], batches=entries)
        payload = json_bytes(manifest)
        if (self.root / BATCH_MANIFEST).exists():
            if (self.root / BATCH_MANIFEST).read_bytes() != payload:
                raise ExtractionError("batch_manifest_changed_use_new_run")
        else:
            atomic_write(self.root, BATCH_MANIFEST, payload)
        record["batch_manifest_sha256"] = digest(payload)
        record["provider_settings"]["manifest_sha256"] = digest(payload)
        self._save(record)
        if record["mode"] == "document" and not record.get("reserved"):
            existing = store._existing(self.id)
            if existing is None:
                store.reserve(record)
            elif existing[0] != "running":
                raise ExtractionError("document_attempt_already_finalized")
            record["reserved"] = True
            self._save(record)
        return [{"SEMANTIC_RUN_ID": self.run_id, "SEMANTIC_BATCH_ID": item["id"]} for item in entries]

    def _entry(self, batch_id):
        entry = next((item for item in self._batches() if item["id"] == batch_id), None)
        if entry is None:
            raise ExtractionError("unknown_batch_id")
        return entry

    def _resolved(self):
        return [
            {**entry, "context": checked(self._folder(entry), CONTEXT, entry["context_sha256"]).decode("utf-8")}
            for entry in self._batches()
        ]

    def _validated(self, entry, raw):
        record = self.manifest()
        if digest(schema_bytes(SCHEMAS[record["schema_version"]])) != record["schema_sha256"]:
            raise ExtractionError("pydantic_schema_changed_use_new_run")
        context = checked(self._folder(entry), CONTEXT, entry["context_sha256"]).decode("utf-8")
        return validate_schedule(raw, SCHEMAS[record["schema_version"]], context,
                                 expected_refs=entry["refs"], allowed_refs=record.get("document_refs", [str(n) for n in range(1, 91)]),
                                 evidence=entry["evidence"])

    def _reuse(self, entry, state):
        prior_id = self.manifest().get("resume_from_run_id")
        if not prior_id or state:
            return state
        previous = BatchRun(prior_id, self.root.parent)
        prior = next((item for item in previous._batches() if item["ordinal"] == entry["ordinal"]), None)
        if prior is None or prior["fingerprint"] != entry["fingerprint"]:
            raise ExtractionError("incompatible_batch_resume")
        old = previous._load_state(prior)
        if old.get("status") == "failed" and old.get("candidate_sha256"):
            candidate = checked(previous._folder(prior), CANDIDATE, old["candidate_sha256"])
            try:
                self._validated(entry, candidate)
            except ExtractionError:
                return state
            atomic_write(self._folder(entry), CANDIDATE, candidate)
            return {
                "batch_id": entry["id"], "fingerprint": entry["fingerprint"], "status": "running",
                "candidate_sha256": digest(candidate), "raw_json_bytes": len(candidate),
                "started_at": utc_now(), "reused_from": prior["id"],
                "initial_validation_error": old.get("error_code"),
                "elapsed_seconds": 0, "usage": None, "cost_usd": None,
            }
        if old.get("status") != "succeeded":
            return state
        if state.get("status") == "failed":
            raise ExtractionError("failed_batch_attempt_use_new_run")
        raw = checked(previous._folder(prior), ARTIFACT, old["artifact_sha256"])
        self._validated(entry, raw)
        atomic_write(self._folder(entry), ARTIFACT, raw)
        return {**old, "batch_id": entry["id"], "fingerprint": entry["fingerprint"],
                "reused_from": prior["id"], "usage": None, "cost_usd": None,
                "started_at": utc_now(), "finished_at": utc_now(), "elapsed_seconds": 0}

    def _registry(self, store, entry, state):
        store.batch_upsert(self.manifest(), entry, state)

    def process(self, batch_id, provider, store):
        entry = self._entry(batch_id)
        folder = self._folder(entry)
        state = self._load_state(entry)

        def emit(kind, **fields):
            batch_activity(kind, batchOrdinal=entry["ordinal"], batchId=entry["id"], **fields)

        emit("batch_started", setCount=len(entry["refs"]), setRefs=[
            ref for ref in entry["refs"]
            if re.fullmatch(r"[A-Za-z0-9./\- \t]{1,80}", ref)
        ])
        try:
            state = self._reuse(entry, state)
            if state.get("status") == "succeeded":
                raw = checked(folder, ARTIFACT, state["artifact_sha256"])
                schedule = self._validated(entry, raw)
                self._save_state(entry, state)
                self._registry(store, entry, state)
                emit("batch_validated", validatedSets=len(schedule.hardware_sets))
                return state
            if state.get("status") == "failed" and "candidate_sha256" not in state:
                raise ExtractionError("failed_batch_attempt_use_new_run")
            if (self.root / BLOCKED).is_file():
                raise ExtractionError("provider_shared_failure_blocked")
            if (folder / RESERVATION).exists() and "candidate_sha256" not in state:
                raise ExtractionError("provider_attempt_already_reserved_use_new_run")
            if "candidate_sha256" not in state:
                if provider.settings() != self.manifest()["provider_settings"]["cli"]:
                    raise ExtractionError("provider_settings_changed_use_new_run")
                prompt = checked(folder, PROMPT, entry["prompt_sha256"])
                schema = checked(folder, OUTPUT_SCHEMA, entry["provider_schema_sha256"])
                fd = os.open(folder / RESERVATION, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(fd)
                state = {"batch_id": entry["id"], "fingerprint": entry["fingerprint"],
                         "status": "running", "started_at": utc_now(), "reused_from": None}
                self._save_state(entry, state)
                self._registry(store, entry, state)
                started = time.monotonic()
                try:
                    result = provider.extract(ProviderRequest(
                        self.manifest()["model"], prompt, schema,
                        activity=lambda activity: emit("codex_event", **activity),
                    ))
                finally:
                    state["elapsed_seconds"] = round(time.monotonic() - started, 3)
                atomic_write(folder, CANDIDATE, result.final_json)
                state.update(candidate_sha256=digest(result.final_json), raw_json_bytes=len(result.final_json),
                             usage=result.usage, cost_usd=result.cost_usd)
                self._save_state(entry, state)
            raw = checked(folder, CANDIDATE, state["candidate_sha256"])
            # Keep structural counts for schema-valid candidates even when coverage later rejects them.
            state["observed"] = counts(validate_shape(raw, SCHEMAS[self.manifest()["schema_version"]]))
            self._save_state(entry, state)
            schedule = self._validated(entry, raw)
            artifact = json_bytes(schedule.model_dump(mode="json"))
            atomic_write(folder, ARTIFACT, artifact)
            state.update(artifact_sha256=digest(artifact), validated_json_bytes=len(artifact),
                         observed=counts(schedule), status="succeeded", error_code=None,
                         finished_at=utc_now())
            self._save_state(entry, state)
            self._registry(store, entry, state)
            emit("batch_validated", validatedSets=len(schedule.hardware_sets))
            return state
        except (ProviderFailure, ExtractionError) as error:
            code = str(error)
            if code in ("failed_batch_attempt_use_new_run", "batch_snapshot_hash_mismatch",
                        "incompatible_batch_resume", "batch_identity_mismatch"):
                raise
            if code in ("codex_chatgpt_sign_in_required", "codex_auth_failed", "codex_usage_limit"):
                atomic_write(self.root, BLOCKED, code.encode("ascii"))
            state.update(batch_id=entry["id"], fingerprint=entry["fingerprint"], status="failed",
                         error_code=code, finished_at=utc_now())
            if isinstance(error, ProviderFailure) and error.usage is not None:
                state["usage"] = error.usage
            if state.get("candidate_sha256") and not state.get("initial_validation_error"):
                state["initial_validation_error"] = code
            self._save_state(entry, state)
            self._registry(store, entry, state)
            if re.fullmatch(r"[a-z0-9_]{1,60}(?::[a-z0-9_,]{1,100})?", code):
                emit("batch_failed", errorCode=code)
            raise

    def merge(self):
        record = self.manifest()
        entries = self._resolved()
        results = []
        for entry in entries:
            state = self._load_state(entry)
            if state.get("status") != "succeeded":
                raise ExtractionError("incomplete_batch_manifest")
            results.append(checked(self._folder(entry), ARTIFACT, state["artifact_sha256"]))
        original = checked(self.root, CONTEXT, record["markdown_sha256"]).decode("utf-8")
        artifact = merge_batches(entries, results, SCHEMAS[record["schema_version"]],
                                 original, mode=record["mode"], document_refs=record.get("document_refs"),
                                 selected_refs=record.get("selected_refs"))
        if (self.root / ARTIFACT).exists() and (self.root / ARTIFACT).read_bytes() != artifact:
            raise ExtractionError("merged_artifact_changed")
        atomic_write(self.root, ARTIFACT, artifact)
        record.update(artifact_sha256=digest(artifact), merged_at=utc_now())
        self._save(record)
        return len(json.loads(artifact)["hardware_sets"])

    def publish(self, store):
        record = self.manifest()
        if record["mode"] != "document":
            return
        if not record.get("reserved") or not record.get("artifact_sha256"):
            raise ExtractionError("document_not_merged")
        artifact = checked(self.root, ARTIFACT, record["artifact_sha256"])
        merge_batches(self._resolved(), [
            checked(self._folder(e), ARTIFACT, self._load_state(e)["artifact_sha256"])
            for e in self._batches()], SCHEMAS[record["schema_version"]],
            checked(self.root, CONTEXT, record["markdown_sha256"]).decode(), mode="document",
            document_refs=record.get("document_refs"), selected_refs=record.get("selected_refs"))
        usage = {key: sum((self._load_state(entry).get("usage") or {}).get(key, 0)
                          for entry in self._batches()) for key in USAGE_FIELDS}
        present = {key: any(key in (self._load_state(entry).get("usage") or {})
                            for entry in self._batches()) for key in USAGE_FIELDS}
        record["usage"] = {key: value for key, value in usage.items() if present[key]} or None
        record["cost_usd"] = None
        if digest(artifact) != record["artifact_sha256"]:
            raise ExtractionError("merged_artifact_hash_mismatch")
        self._save(record)
        record["stage_path"] = store.upload(record, self.root / ARTIFACT)
        self._save(record)
        # upload() downloads and hashes the exact stage bytes; registry success follows it.
        store.register(record, True)
        if store.verify(record) != artifact:
            raise ExtractionError("staged_artifact_hash_mismatch")
        record["published"] = True
        self._save(record)

    def finalize(self, store=None):
        record = self.manifest()
        entries = self._batches()
        states = [self._load_state(entry) for entry in entries]
        complete = (all(state.get("status") == "succeeded" for state in states)
                    and bool(record.get("artifact_sha256"))
                    and (record["mode"] != "document" or bool(record.get("published"))))
        record["finished_at"] = utc_now()
        record["status"] = "succeeded" if complete else "failed"
        self._save(record)
        if record["mode"] == "document" and record.get("reserved") and not record.get("published"):
            record["error_code"] = next((s.get("error_code") for s in states if s.get("status") != "succeeded"),
                                        "upstream_task_failed")
            self._save(record)
            store.register(record, False)
        if any(state.get("status") != "succeeded" for state in states) or not record.get("artifact_sha256"):
            raise ExtractionError("incomplete_batch_run")
        if record["mode"] == "document" and not record.get("published"):
            raise ExtractionError("document_not_published")
        return counts(SCHEMAS[record["schema_version"]].model_validate_json(
            checked(self.root, ARTIFACT, record["artifact_sha256"])))

    def report(self):
        record = self.manifest()
        rows = []
        for entry in self._batches():
            state = self._load_state(entry)
            observed = state.get("observed")
            candidate_path = self._folder(entry) / CANDIDATE
            evidence_path = (CANDIDATE if candidate_path.exists() else ARTIFACT
                             if (self._folder(entry) / ARTIFACT).exists() else None)
            evidence_hash = state.get("candidate_sha256" if evidence_path == CANDIDATE
                                      else "artifact_sha256")
            if observed is None and evidence_path and evidence_hash:
                try:
                    observed = counts(validate_shape(
                        checked(self._folder(entry), evidence_path, evidence_hash),
                        SCHEMAS[record["schema_version"]],
                    ))
                except ExtractionError:
                    pass
            per_set = {}
            if evidence_path and evidence_hash:
                try:
                    candidate = validate_shape(
                        checked(self._folder(entry), evidence_path, evidence_hash),
                        SCHEMAS[record["schema_version"]],
                    )
                    for item in candidate.hardware_sets:
                        source = entry["evidence"].get(item.hardware_set_ref)
                        if source is None:
                            continue
                        tags = {opening.opening_tag for opening in item.openings}
                        groups = {
                            match[1] if (match := re.fullmatch(r"(?:Item\s*#\s*)?([0-9]+)", group.item_ref, re.I))
                            else group.item_ref for group in item.opening_groups
                        }
                        per_set[item.hardware_set_ref] = {
                            "component_lines": len(item.component_lines),
                            "component_floor": source["quantified_rows"] + len(source["standalone"]),
                            "explicit_opening_tags": len(source["opening_tags"]),
                            "matched_opening_tags": len(tags.intersection(source["opening_tags"])),
                            "missing_opening_tags": sorted(set(source["opening_tags"]) - tags),
                            "explicit_group_refs": len(source["group_item_refs"]),
                            "matched_group_refs": len(groups.intersection(source["group_item_refs"])),
                            "missing_group_refs": sorted(set(source["group_item_refs"]) - groups),
                        }
                except ExtractionError:
                    pass
            rows.append({
                "ordinal": entry["ordinal"], "refs": entry["refs"],
                "status": state.get("status", "pending"), "error_code": state.get("error_code"),
                "initial_validation_error": state.get("initial_validation_error"),
                "reused_from": state.get("reused_from"),
                "expected": entry["expected"], "observed": observed,
                "per_set_coverage": per_set or None,
                "usage": state.get("usage"), "raw_json_bytes": state.get("raw_json_bytes"),
                "validated_json_bytes": state.get("validated_json_bytes"),
                "elapsed_seconds": state.get("elapsed_seconds"),
            })
        def total(field):
            data = [row[field] for row in rows]
            return round(sum(data), 3) if all(value is not None for value in data) else None

        usage = {key: sum((row["usage"] or {}).get(key, 0) for row in rows)
                 if all(row["usage"] is not None and key in row["usage"] for row in rows)
                 else None for key in USAGE_FIELDS}
        wall = (round((datetime.fromisoformat(record["finished_at"]) -
                       datetime.fromisoformat(record["created_at"])).total_seconds(), 3)
                if record.get("finished_at") else None)
        return {
            "run_id": self.run_id, "mode": record["mode"], "batch_size": record["batch_size"],
            "source_markdown_sha256": record["source_markdown_sha256"],
            "prompt_template_sha256": record["prompt_template_sha256"],
            "schema_sha256": record["schema_sha256"], "model": record["model"],
            "settings": record["provider_settings"]["cli"],
            "batch_count": len(rows), "success_count": sum(r["status"] == "succeeded" for r in rows),
            "status": record.get("status", "running"), "wall_seconds": wall,
            "usage": usage, "raw_json_bytes": total("raw_json_bytes"),
            "validated_json_bytes": total("validated_json_bytes"),
            "provider_seconds": total("elapsed_seconds"),
            "slowest_batch_seconds": max((r["elapsed_seconds"] for r in rows
                                          if r["elapsed_seconds"] is not None), default=None),
            "expected": {key: sum(row["expected"][key] for row in rows)
                         for key in ("hardware_sets", "openings", "opening_groups", "component_lines")},
            "observed": {key: sum(row["observed"][key] for row in rows)
                         if all(row["observed"] is not None for row in rows) else None
                         for key in ("hardware_sets", "openings", "opening_groups", "component_lines")},
            "batches": rows,
        }


def batch_main(args):
    from ingestion.upload_markdown import connection

    from .provider import CodexProvider, model_from_environment, timeout_from_environment
    from .storage import SnowflakeStore

    run = BatchRun(args.run_id or (args.compare_run_ids or [None])[0])
    if args.action == "batch_merge":
        print(f"Merged {run.merge()} validated hardware sets")
        return
    if args.action == "batch_report":
        if args.compare_run_ids:
            reports = [BatchRun(run_id).report() for run_id in args.compare_run_ids]
            sizes = [r["batch_size"] for r in reports]
            if not 1 <= len(reports) <= 4 or len(set(sizes)) != len(sizes) or not set(sizes) <= {2, 5, 10, 20} or any(
                r["mode"] != "experiment" or
                any(r[key] != reports[0][key] for key in (
                    "source_markdown_sha256", "prompt_template_sha256", "schema_sha256",
                    "model", "settings"
                )) for r in reports
            ):
                raise ExtractionError("incomparable_batch_experiments")
            reference_expected = next((r["expected"] for r in reports if r["batch_size"] != 2),
                                      reports[0]["expected"])
            for recovery_id in args.recovery_run_id or []:
                recovery = BatchRun(recovery_id)
                recovered = recovery.report()
                original = next((r for r in reports if r["run_id"] ==
                                 recovery.manifest()["resume_from_run_id"]), None)
                if original is None or recovered["batch_size"] != original["batch_size"] or any(
                    recovered[key] != original[key] for key in (
                        "source_markdown_sha256", "prompt_template_sha256", "schema_sha256",
                        "model", "settings"
                    )
                ) or recovered["expected"] != reference_expected:
                    raise ExtractionError("incomparable_recovery_run")
                original["recovery"] = {
                    "run_id": recovered["run_id"], "status": recovered["status"],
                    "success_count": recovered["success_count"], "wall_seconds": recovered["wall_seconds"],
                    "reused_candidates": sum(bool(row["initial_validation_error"])
                                              for row in recovered["batches"]),
                    "new_inference_calls": sum(row["reused_from"] is None and row["status"] != "pending"
                                               for row in recovered["batches"]),
                    "corrected_expected": recovered["expected"],
                    "observed": recovered["observed"],
                    "validated_json_bytes": recovered["validated_json_bytes"],
                }
            if any(r["expected"] != reference_expected and "recovery" not in r for r in reports):
                raise ExtractionError("incomparable_batch_experiments")
            payload = json_bytes({
                "experiments": sorted(reports, key=lambda r: r["batch_size"]),
                "not_run_sizes": sorted({2, 5, 10, 20} - set(sizes)),
            })
            destination = run.root.parent / "batch_comparison.json"
            atomic_write(run.root.parent, destination.name, payload)
            print(str(destination))
        else:
            print(json.dumps(run.report(), separators=(",", ":")))
        return
    if args.action == "batch_verify":
        record = run.manifest()
        raw = checked(run.root, ARTIFACT, record["artifact_sha256"])
        if record["mode"] == "document":
            with closing(connection()) as conn, closing(conn.cursor()) as cursor:
                if SnowflakeStore(cursor).verify(record) != raw:
                    raise ExtractionError("staged_artifact_hash_mismatch")
        print(f"Verified {len(json.loads(raw)['hardware_sets'])} sets")
        return
    if args.action == "batch_retrieve":
        conf = json.loads(os.getenv("SEMANTIC_RUN_CONF", "null"))
        with closing(connection()) as conn, closing(conn.cursor()) as cursor:
            store = SnowflakeStore(cursor)
            store.batch_preflight()
            run.retrieve(conf, model_from_environment(), CodexProvider(timeout_from_environment()), store)
        print("Prepared batch input snapshots")
        return
    if args.action == "batch_build":
        with closing(connection()) as conn, closing(conn.cursor()) as cursor:
            store = SnowflakeStore(cursor)
            store.batch_preflight()
            mapping = run.build(store)
            entries = run._batches()
            batch_activity("batch_plan", setCounts=[len(entry["refs"]) for entry in entries])
            # BashOperator reads only the last output line for dynamic mapping.
            print(json.dumps(mapping, separators=(",", ":")))
        return
    if args.action == "batch_process":
        with closing(connection()) as conn, closing(conn.cursor()) as cursor:
            store = SnowflakeStore(cursor)
            run.process(os.environ["SEMANTIC_BATCH_ID"],
                        CodexProvider(run.manifest()["provider_settings"]["cli"]["timeout_seconds"]), store)
        print("Validated batch checkpoint")
        return
    if args.action == "batch_publish":
        if run.manifest()["mode"] == "document":
            with closing(connection()) as conn, closing(conn.cursor()) as cursor:
                run.publish(SnowflakeStore(cursor))
        print("Published validated document" if run.manifest()["mode"] == "document" else
              "Experiment retained locally; no document published")
        return
    if args.action == "batch_finalize":
        if run.manifest()["mode"] == "document":
            with closing(connection()) as conn, closing(conn.cursor()) as cursor:
                result = run.finalize(SnowflakeStore(cursor))
        else:
            result = run.finalize()
        print(json.dumps(result, separators=(",", ":")))
        return
    raise ExtractionError("unknown_batch_action")
