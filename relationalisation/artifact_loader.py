"""The same eligibility checks apply at registration, audit and publication."""

import io
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import yaml

from schedule_normalization import NormalizationError, normalize_v1
from semantic_extraction.context import digest, json_bytes

from .artifact_validation import load_strict_json, validate_artifact_bytes
from .run_metadata import artifact_lock
from .settings import (
    ARTIFACT_FILENAME,
    DATABASE,
    EXTRACTION_SCHEMA_VERSION,
    FIXTURE_STAGE_NAME,
    LINEAGE_FILENAME,
    ROOT,
    SCHEMA_DIR,
    UPSTREAM_REGISTRY,
    UPSTREAM_SCHEMA,
    UPSTREAM_STAGE,
    RelationalisationError,
    published_namespace,
    published_table,
    require_artifact_id,
    require_sha256,
    require_stage_path,
    rows_as_dicts,
)

REGISTRY = published_table("EXTRACTION_ARTIFACT_REGISTRY")
RECEIPT = ROOT / "eval_run/bridgeport_full_90/canonical_publish.json"
RECEIPT_ROOT = ROOT / "relationalisation" / "canonical_receipts"
BRIDGEPORT_EXTRACTION_ID = "b630e9084d1fb9568f2721a606ade4af12a774df4378518478a7f89a7b55fb7f"
CONTRACT = yaml.safe_load((SCHEMA_DIR / "contract.yaml").read_text())
GOLD = CONTRACT["fixtures"]["bridgeport_gold"]
FIXTURES = {"fixture_gold_bridgeport_v1": (ROOT / GOLD["path"], GOLD["sha256"], "fixture_gold")}
for size in (2, 5, 10, 20):
    path = ROOT / f"eval_run/bridgeport_batch_41_60/canonical/artifacts/pred_{size}.json"
    audit = load_strict_json(path.with_suffix(".audit.json").read_bytes())
    FIXTURES[f"fixture_prediction_bridgeport_{size}"] = (
        path,
        audit["canonical_sha256"],
        "fixture_prediction",
    )


def download(cursor, path, sidecar=False):
    require_stage_path(path)
    filename = LINEAGE_FILENAME if sidecar else ARTIFACT_FILENAME
    location = path.rsplit("/", 1)[0] + "/" + filename
    with tempfile.TemporaryDirectory(prefix="div8-wap-") as temp:
        dest = temp.replace("'", "''")
        cursor.execute(f"get {location} 'file://{dest}/'")
        if len(cursor.fetchall()) != 1 or not (Path(temp) / filename).is_file():
            raise RelationalisationError("stage_object_missing_or_ambiguous")
        return (Path(temp) / filename).read_bytes()


def lookup(cursor, artifact_id):
    cursor.execute(f"select * from {REGISTRY} where artifact_id=%s", (require_artifact_id(artifact_id),))
    rows = rows_as_dicts(cursor)
    if len(rows) > 1:
        raise RelationalisationError("duplicate_registry_identity")
    return rows[0] if rows else None


def resolve_artifact(cursor, artifact_id):
    row = lookup(cursor, artifact_id)
    if not row:
        raise RelationalisationError("artifact_not_registered")
    require_sha256(row["artifact_sha256"])
    return row


def _compare(existing, expected):
    for key, value in expected.items():
        if existing.get(key) != value:
            raise RelationalisationError(f"artifact_identity_conflict:{key}")


def _register(cursor, row):
    with artifact_lock(row["artifact_id"]):
        existing = lookup(cursor, row["artifact_id"])
        if existing:
            _compare(existing, row)
            return existing
        row = dict(row, registered_at=datetime.now(UTC))
        cursor.execute(
            f"insert into {REGISTRY} ({', '.join(row)}) values ({', '.join(['%s'] * len(row))})",
            tuple(row.values()),
        )
        if cursor.rowcount != 1:
            raise RelationalisationError("registration_failed")
        return resolve_artifact(cursor, row["artifact_id"])


def _fixture(artifact_id):
    if artifact_id not in FIXTURES:
        raise RelationalisationError("fixture_not_allowlisted")
    path, sha, kind = FIXTURES[artifact_id]
    stage = f"@{published_namespace()}.{FIXTURE_STAGE_NAME}/{require_sha256(sha)}/{ARTIFACT_FILENAME}"
    return path, {
        "artifact_id": artifact_id,
        "artifact_kind": "raw",
        "source_kind": kind,
        "artifact_sha256": sha,
        "extraction_schema_version": EXTRACTION_SCHEMA_VERSION,
        "stage_path": stage,
        "registered_by": "fixture_loader",
        "parent_artifact_id": None,
        "raw_artifact_sha256": None,
        "rules_version": None,
        "canonical_derivation_id": None,
        "extraction_id": None,
    }


def register_fixture(cursor, artifact_id):
    path, row = _fixture(artifact_id)
    payload = path.read_bytes()
    validate_artifact_bytes(payload, row["artifact_sha256"])
    row["artifact_bytes"] = len(payload)
    existing = lookup(cursor, artifact_id)
    if existing:
        _compare(existing, row)
    else:
        directory = row["stage_path"].rsplit("/", 1)[0]
        cursor.execute(
            f"put file:///upload/{ARTIFACT_FILENAME} {directory}/ auto_compress=false overwrite=false",
            file_stream=io.BytesIO(payload),
        )
        result = rows_as_dicts(cursor)
        if len(result) != 1 or result[0]["status"].upper() not in {"UPLOADED", "SKIPPED"}:
            raise RelationalisationError("fixture_upload_failed")
    load_and_verify(cursor, row)
    return _register(cursor, row)


def _document(cursor, extraction_id):
    cursor.execute(
        f"select * from {DATABASE}.{UPSTREAM_SCHEMA}.{UPSTREAM_REGISTRY} where extraction_id=%s",
        (require_sha256(extraction_id),),
    )
    rows = rows_as_dicts(cursor)
    if len(rows) != 1 or rows[0]["status"] != "succeeded":
        raise RelationalisationError("upstream_document_not_succeeded")
    raw = rows[0]
    schema = ROOT / f"schemas/extraction/v{EXTRACTION_SCHEMA_VERSION}/schema.json"
    if raw["schema_version"] != EXTRACTION_SCHEMA_VERSION or raw["schema_sha256"] != digest(
        schema.read_bytes()
    ):
        raise RelationalisationError("incompatible_schema")
    path = require_stage_path(raw["stage_path"])
    if not path.startswith(f"@{DATABASE}.{UPSTREAM_SCHEMA}.{UPSTREAM_STAGE}/") or not path.endswith(
        f"/{extraction_id}/{ARTIFACT_FILENAME}"
    ):
        raise RelationalisationError("upstream_stage_path_mismatch")
    metadata = {
        key: raw[key]
        for key in (
            "extraction_id",
            "markdown_conversion_id",
            "airflow_run_id",
            "provider",
            "model",
            "prompt_version",
        )
    }
    return dict(
        metadata,
        artifact_id=extraction_id,
        source_kind="document",
        artifact_kind="raw",
        extraction_schema_version=raw["schema_version"],
        artifact_sha256=require_sha256(raw["artifact_sha256"]),
        stage_path=path,
        registered_by="extraction_pipeline",
        parent_artifact_id=None,
        raw_artifact_sha256=None,
        canonical_derivation_id=None,
        rules_version=None,
    )


def _verify_bytes(cursor, row):
    payload = download(cursor, row["stage_path"])
    validated = validate_artifact_bytes(payload, row["artifact_sha256"])
    row["artifact_bytes"] = len(payload)
    return validated


def register_document(cursor, extraction_id):
    row = _document(cursor, extraction_id)
    _verify_bytes(cursor, row)
    return _register(cursor, row)


def canonical_receipt(parent):
    """Load the publisher receipt for a raw document parent without guessing it."""
    path = RECEIPT_ROOT / f"{parent['artifact_id']}.json"
    if path.is_file():
        return load_strict_json(path.read_bytes())
    if parent["artifact_id"] == BRIDGEPORT_EXTRACTION_ID:
        return load_strict_json(RECEIPT.read_bytes())
    raise RelationalisationError("canonical_receipt_missing")


def _canonical(cursor, parent, receipt):
    sha = require_sha256(receipt["artifact_sha256"])
    raw_sha = parent["artifact_sha256"]
    rules = receipt["rules_version"]
    if (
        receipt.get("verified") is not True
        or rules not in CONTRACT["compatibility"]["normalization_rules_versions"]
    ):
        raise RelationalisationError("canonical_receipt_ineligible")
    raw = receipt["raw_parent"]
    _compare(
        raw,
        {
            key: parent[key]
            for key in (
                "stage_path",
                "artifact_sha256",
                "extraction_id",
                "markdown_conversion_id",
                "airflow_run_id",
                "prompt_version",
                "provider",
                "model",
            )
        },
    )
    version = parent["extraction_schema_version"]
    directory = parent["stage_path"].rsplit("/", 1)[0] + f"/canonical/{rules}/{sha}"
    path = f"{directory}/{ARTIFACT_FILENAME}"
    derivation = digest(json_bytes([rules, version, raw_sha, sha]))
    _compare(
        receipt,
        {"stage_path": path, "stage_directory": directory, "lineage_stage_path": f"{directory}/lineage.json"},
    )
    _compare(
        receipt["normalization"],
        {"derivation_id": derivation, "canonical_sha256": sha, "source_sha256": raw_sha},
    )
    sidecar = download(cursor, path, sidecar=True)
    if digest(sidecar) != receipt["lineage_sha256"] or raw["schema_version"] != version:
        raise RelationalisationError("canonical_lineage_mismatch")
    lineage = load_strict_json(sidecar)
    _compare(
        lineage, {"raw_parent": raw, "rules_version": rules, "artifact_type": "hardware_schedule.canonical"}
    )
    _compare(
        lineage["normalization_audit"],
        {
            "derivation_id": derivation,
            "rules_version": rules,
            "schema_version": version,
            "input_sha256": raw_sha,
            "canonical_sha256": sha,
        },
    )
    if sha == raw_sha:
        parent_bytes = download(cursor, parent["stage_path"])
        if digest(parent_bytes) != raw_sha:
            raise RelationalisationError("canonical_noop_parent_hash_mismatch")
        try:
            replay = normalize_v1(parent_bytes, rules_version=rules)
        except NormalizationError as error:
            raise RelationalisationError("canonical_noop_replay_failed") from error
        if replay.canonical_bytes != parent_bytes or replay.audit["transformations"]:
            raise RelationalisationError("canonical_noop_replay_failed")
        _compare(lineage["normalization_audit"], replay.audit)
    row = dict(
        parent,
        artifact_id=f"{parent['artifact_id']}_canonical_{derivation}",
        artifact_kind="canonical",
        registered_by="canonicalizer",
        rules_version=rules,
        stage_path=path,
        artifact_sha256=sha,
        parent_artifact_id=parent["artifact_id"],
        raw_artifact_sha256=raw_sha,
        canonical_derivation_id=derivation,
    )
    validated = _verify_bytes(cursor, row)
    _compare(
        lineage["canonical_artifact"],
        {"filename": ARTIFACT_FILENAME, "sha256": sha, "bytes": row["artifact_bytes"]},
    )
    return row, validated


def register_canonical(cursor, extraction_id=None):
    parent = _document(cursor, extraction_id or BRIDGEPORT_EXTRACTION_ID)
    receipt = canonical_receipt(parent)
    _verify_bytes(cursor, parent)
    _register(cursor, parent)
    row, _ = _canonical(cursor, parent, receipt)
    return _register(cursor, row)


def load_and_verify(cursor, row):
    if row["source_kind"] == "document":
        expected = _document(cursor, row["extraction_id"])
        validated = _verify_bytes(cursor, expected)
        if row["artifact_kind"] == "canonical":
            _compare(resolve_artifact(cursor, expected["artifact_id"]), expected)
            expected, validated = _canonical(cursor, expected, canonical_receipt(expected))
    else:
        _, expected = _fixture(row["artifact_id"])
        validated = _verify_bytes(cursor, expected)
    _compare(row, expected)
    return validated
