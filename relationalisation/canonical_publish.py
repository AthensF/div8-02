"""Publish a verified canonical document artifact beside its raw parent."""

import argparse
import json
from contextlib import closing
from datetime import datetime
from pathlib import Path

from ingestion.upload_markdown import connection
from schedule_normalization import normalize_v1
from semantic_extraction.context import digest
from semantic_extraction.storage import SnowflakeStore

from . import artifact_loader
from .artifact_validation import validate_artifact_bytes
from .settings import (
    ARTIFACT_FILENAME,
    DATABASE,
    LINEAGE_FILENAME,
    ROOT,
    UPSTREAM_REGISTRY,
    UPSTREAM_SCHEMA,
    RelationalisationError,
    save_json,
)

RECEIPT_ROOT = ROOT / ".div8" / "canonical_receipts"


def format_json(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _json_value(value):
    return value.isoformat() if isinstance(value, datetime) else value


def raw_parent(row):
    settings = json.loads(row["provider_settings"] or "{}")
    parent = {
        key: _json_value(row[key])
        for key in (
            "stage_path",
            "artifact_sha256",
            "extraction_id",
            "airflow_run_id",
            "markdown_conversion_id",
            "prompt_version",
            "schema_version",
            "provider",
            "model",
        )
    }
    for key in ("batch_size", "batch_size_policy_version"):
        if key in settings:
            parent[key] = settings[key]
    if row.get("finished_at") is not None:
        parent["finished_at"] = _json_value(row["finished_at"])
    return parent


def canonical_directory(parent, rules_version, canonical_sha256):
    if not parent["stage_path"].endswith(f"/{ARTIFACT_FILENAME}"):
        raise RelationalisationError("canonical_parent_mismatch")
    directory = parent["stage_path"].rsplit("/", 1)[0] + f"/canonical/{rules_version}/{canonical_sha256}"
    if not directory.startswith("@BOOTCAMP.STUDENT_MOMO98_DIV8.SEMANTIC_EXTRACTION_STAGE/"):
        raise RelationalisationError("canonical_parent_mismatch")
    return directory


def lineage_payload(parent, normalized, rules_version):
    canonical_sha256 = normalized.audit["canonical_sha256"]
    return {
        "artifact_type": "hardware_schedule.canonical",
        "rules_version": rules_version,
        "canonical_artifact": {
            "filename": ARTIFACT_FILENAME,
            "sha256": canonical_sha256,
            "bytes": len(normalized.canonical_bytes),
        },
        "raw_parent": parent,
        "normalization_audit": normalized.audit,
        "produced_by": "relationalisation.canonical_publish",
    }


def artifact_info(normalized):
    candidates = normalized.audit["candidates"]
    return {
        "source_sha256": normalized.audit["input_sha256"],
        "canonical_sha256": normalized.audit["canonical_sha256"],
        "derivation_id": normalized.audit["derivation_id"],
        "transformed": len(normalized.audit["transformations"]),
        "already_canonical": sum(row["status"] == "already_canonical" for row in candidates),
        "unrecognized": sum(row["status"] == "unrecognized" for row in candidates),
    }


def publish(cursor, extraction_id, rules_version="1.0.0"):
    store = SnowflakeStore(cursor)
    row = artifact_loader._document(cursor, extraction_id)
    cursor.execute(
        f"select provider_settings, finished_at from {DATABASE}.{UPSTREAM_SCHEMA}.{UPSTREAM_REGISTRY} "
        "where extraction_id=%s",
        (extraction_id,),
    )
    upstream = cursor.fetchone()
    if upstream is None:
        raise RelationalisationError("upstream_document_not_succeeded")
    row.update(
        provider_settings=upstream[0],
        finished_at=upstream[1],
        schema_version=row["extraction_schema_version"],
    )
    raw = artifact_loader.download(cursor, row["stage_path"])
    validate_artifact_bytes(raw, row["artifact_sha256"])
    normalized = normalize_v1(raw, rules_version=rules_version)
    parent = raw_parent(row)
    canonical_sha256 = normalized.audit["canonical_sha256"]
    directory = canonical_directory(parent, rules_version, canonical_sha256)
    lineage = format_json(lineage_payload(parent, normalized, rules_version))
    lineage_sha256 = digest(lineage)
    artifact_stage_path = store.upload_stage_file(directory, ARTIFACT_FILENAME, normalized.canonical_bytes)
    lineage_stage_path = store.upload_stage_file(directory, LINEAGE_FILENAME, lineage)
    staged = store.verify_stage_file(artifact_stage_path, ARTIFACT_FILENAME, canonical_sha256)
    validated = validate_artifact_bytes(staged, canonical_sha256)
    if store.verify_stage_file(lineage_stage_path, LINEAGE_FILENAME, lineage_sha256) != lineage:
        raise RelationalisationError("canonical_stage_verification_failed")
    return {
        "verified": True,
        "stage_directory": directory,
        "stage_path": artifact_stage_path,
        "artifact_sha256": canonical_sha256,
        "lineage_stage_path": lineage_stage_path,
        "lineage_sha256": lineage_sha256,
        "rules_version": rules_version,
        "raw_parent": parent,
        "normalization": artifact_info(normalized),
        "hardware_set_count": validated.counts["input_hw_set_count"],
    }


def receipt_path(extraction_id):
    return RECEIPT_ROOT / f"{extraction_id}.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extraction-id", required=True)
    parser.add_argument("--rules-version", default="1.0.0")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with closing(connection()) as conn, closing(conn.cursor()) as cursor:
        receipt = publish(cursor, args.extraction_id, args.rules_version)
    payload = json.loads(format_json(receipt))
    path = args.output or receipt_path(args.extraction_id)
    if path.exists() and json.loads(path.read_bytes()) != payload:
        raise RelationalisationError("canonical_publish_receipt_changed")
    save_json(path, payload)
    print(receipt["stage_path"])


if __name__ == "__main__":
    main()
