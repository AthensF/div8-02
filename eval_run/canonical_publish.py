"""Publish the verified canonical Bridgeport prediction beside its raw parent."""

import json
from contextlib import closing
from pathlib import Path

from ingestion.arrival import conversion_id_valid
from ingestion.upload_markdown import connection
from schedule_normalization import RULES_VERSION, normalize_v1
from semantic_extraction.attempt import ARTIFACT
from semantic_extraction.batch_attempt import BatchRun, atomic_write
from semantic_extraction.schemas.v1 import HardwareSchedule
from semantic_extraction.storage import SnowflakeStore, artifact_path

from .batch_comparison import format_json, sha256
from .canonical_comparison import artifact_info
from .full_document import OUTPUT, _verified_document
from .inputs import load_json

LINEAGE = "lineage.json"
RECEIPT = "canonical_publish.json"


def canonical_directory(record, canonical_sha256):
    parent = artifact_path(record).rsplit("/", 1)[0]
    if record.get("stage_path") != f"{parent}/{ARTIFACT}" or not conversion_id_valid(canonical_sha256):
        raise ValueError("canonical_parent_mismatch")
    return f"{parent}/canonical/{RULES_VERSION}/{canonical_sha256}"


def lineage_payload(record, normalized):
    canonical_sha256 = normalized.audit["canonical_sha256"]
    return format_json({
        "artifact_type": "hardware_schedule.canonical",
        "rules_version": RULES_VERSION,
        "canonical_artifact": {
            "filename": ARTIFACT,
            "sha256": canonical_sha256,
            "bytes": len(normalized.canonical_bytes),
        },
        "raw_parent": {
            "stage_path": record["stage_path"],
            "artifact_sha256": record["artifact_sha256"],
            "extraction_id": record["extraction_id"],
            "airflow_run_id": record["airflow_run_id"],
            "markdown_conversion_id": record["markdown_conversion_id"],
            "prompt_version": record["prompt_version"],
            "schema_version": record["schema_version"],
            "provider": record["provider"],
            "model": record["model"],
            "batch_size": record["batch_size"],
            "batch_size_policy_version": record.get("batch_size_policy_version"),
            "finished_at": record.get("finished_at"),
        },
        "normalization_audit": normalized.audit,
        "produced_by": "eval_run.canonical_publish",
    })


def publish(run_id, output=OUTPUT):
    active = BatchRun(run_id)
    with closing(connection()) as conn, closing(conn.cursor()) as cursor:
        store = SnowflakeStore(cursor)
        record, raw = _verified_document(active, store)
        normalized = normalize_v1(raw)
        canonical_sha256 = sha256(normalized.canonical_bytes)
        directory = canonical_directory(record, canonical_sha256)
        lineage = lineage_payload(record, normalized)
        lineage_sha256 = sha256(lineage)
        artifact_stage_path = store.upload_stage_file(directory, ARTIFACT, normalized.canonical_bytes)
        lineage_stage_path = store.upload_stage_file(directory, LINEAGE, lineage)
        parsed = HardwareSchedule.model_validate(load_json(store.verify_stage_file(
            artifact_stage_path, ARTIFACT, canonical_sha256)))
        if len(parsed.hardware_sets) != 90 or store.verify_stage_file(
                lineage_stage_path, LINEAGE, lineage_sha256) != lineage:
            raise ValueError("canonical_stage_verification_failed")

    local = output / "artifacts" / "pred_full.json"
    if local.exists() and local.read_bytes() != normalized.canonical_bytes:
        raise ValueError("local_canonical_prediction_mismatch")
    receipt = {
        "verified": True,
        "stage_directory": directory,
        "stage_path": artifact_stage_path,
        "artifact_sha256": canonical_sha256,
        "lineage_stage_path": lineage_stage_path,
        "lineage_sha256": lineage_sha256,
        "rules_version": RULES_VERSION,
        "raw_parent": json.loads(lineage)["raw_parent"],
        "normalization": artifact_info(normalized),
        "hardware_set_count": len(parsed.hardware_sets),
    }
    payload = format_json(receipt)
    receipt_path = output / RECEIPT
    if receipt_path.exists() and receipt_path.read_bytes() != payload:
        raise ValueError("canonical_publish_receipt_changed")
    atomic_write(output, RECEIPT, payload)
    return artifact_stage_path


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    print(publish(args.run_id, args.output))


if __name__ == "__main__":
    main()
