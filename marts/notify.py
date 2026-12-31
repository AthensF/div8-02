"""Post-commit Airflow delivery; success rows and config snapshots are durable events."""

import hashlib
import json
import os
import urllib.error
import urllib.request

from relationalisation.settings import require_artifact_id, require_run_id

from .config import REVISION, current_revision
from .project import IDENTITY_VERSION, QUANTITY_VERSION, MartError

DAG = "div8_component_marts"


def event_id(artifact_id, run_id, revision_id):
    require_artifact_id(artifact_id)
    require_run_id(run_id)
    if not isinstance(revision_id, str) or (
        revision_id != "NO_CONFIG" and not REVISION.fullmatch(revision_id)
    ):
        raise MartError("invalid_mart_config_revision")
    payload = f"marts:{IDENTITY_VERSION}:{QUANTITY_VERSION}:{artifact_id}:{run_id}:{revision_id}"
    return "component_marts__" + hashlib.sha256(payload.encode()).hexdigest()[:32]


def request_payload(artifact_id, run_id, revision_id):
    """Airflow 3 requires the nullable logical_date field to be present."""
    return {
        "dag_run_id": event_id(artifact_id, run_id, revision_id),
        "logical_date": None,
        "conf": {
            "artifact_id": artifact_id, "source_relational_run_id": run_id,
            "config_revision_id": revision_id,
        },
    }


def send(artifact_id, run_id, revision_id):
    """Use the existing Airflow API; HTTP 409 means the stable event already exists."""
    if os.getenv("DIV8_MART_AUTO_TRIGGER") != "yes":
        return "disabled"
    base = os.getenv("DIV8_AIRFLOW_API_URL", "").rstrip("/")
    token = os.getenv("DIV8_AIRFLOW_API_TOKEN", "")
    if not base.startswith(("http://127.0.0.1:", "http://localhost:", "https://")) or not token:
        raise MartError("mart_airflow_api_not_configured")
    payload = json.dumps(request_payload(artifact_id, run_id, revision_id)).encode()
    request = urllib.request.Request(
        base + f"/api/v2/dags/{DAG}/dagRuns", data=payload, method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            if response.status not in (200, 201):
                raise MartError("mart_trigger_failed")
    except urllib.error.HTTPError as exc:
        if exc.code != 409:
            raise MartError(f"mart_trigger_http_{exc.code}") from exc
    return "submitted"


def notify(cursor, artifact_id, run_id):
    from .runtime import input_snapshot

    revision = current_revision(cursor, artifact_id)
    revision_id = revision["config_revision_id"] if revision else "NO_CONFIG"
    input_snapshot(cursor, artifact_id, run_id, revision_id)
    return send(artifact_id, run_id, revision_id)


def reconcile(cursor):
    """Retry delivery for the latest raw owner and interpretation, not old runs."""
    from .runtime import RAW

    cursor.execute(
        f"""select r.artifact_id,r.run_id
        from {RAW}.RELATIONALISATION_RUN r
        join {RAW}.EXTRACTION_ARTIFACT_REGISTRY a on a.artifact_id=r.artifact_id
        where r.status='succeeded' and r.finished_at is not null and a.artifact_kind='canonical'
          and a.source_kind='document' and a.parent_artifact_id is not null
          and r.finished_at=(select max(latest.finished_at)
            from {RAW}.RELATIONALISATION_RUN latest
            where latest.artifact_id=r.artifact_id and latest.status='succeeded')"""
    )
    rows = cursor.fetchall()
    results = []
    for artifact_id, run_id in rows:
        try:
            status = notify(cursor, artifact_id, run_id)
            results.append({"artifact_id": artifact_id, "run_id": run_id, "status": status})
        except Exception as error:  # noqa: BLE001 - one artifact must not block reconciliation of another
            results.append({
                "artifact_id": artifact_id, "run_id": run_id,
                "status": "pending", "error": type(error).__name__,
            })
    return results
