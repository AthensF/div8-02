"""Chain the existing document pipeline for one user-submitted PDF.

This DAG is intentionally thin orchestration glue: conversion, extraction,
canonicalisation, relationalisation and mart calculation remain in their
existing modules and DAGs.  It exists because those stages were previously
triggered independently by an operator.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

from airflow.providers.standard.operators.python import PythonOperator
from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.sdk import DAG

ROOT = Path(__file__).resolve().parents[2]
PYTHON = os.environ.get("DIV8_PYTHON", str(ROOT / ".venv/bin/python"))
EVENT_ID = re.compile(r"[0-9a-f]{32}\Z")
TOKEN = re.compile(r"[0-9a-f]{12}\Z")
RUN_ID = re.compile(r"[A-Za-z0-9_.~:+-]{1,250}\Z")
ARTIFACT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,252}\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
CONFIG_REVISION = re.compile(r"[0-9A-F]{32}\Z")
SET_SCOPE = re.compile(r"/hardware_sets/(0|[1-9][0-9]*)\Z")
START = datetime(2026, 1, 1, tzinfo=UTC)


def pipeline_conf(context):
    conf = context["dag_run"].conf or {}
    required = {
        "event_id", "pdf_path", "project_name", "orchestration_token",
        "takeoff_entries", "child_run_ids", "resume_from_run_id", "quantity_attestation",
    }
    optional = {"submitted_by"}
    if not isinstance(conf, dict) or not required <= set(conf) or set(conf) - required - optional:
        raise ValueError("invalid_frontend_pipeline_conf")
    if "submitted_by" in conf and (
        not isinstance(conf["submitted_by"], str) or not conf["submitted_by"].strip() or len(conf["submitted_by"]) > 120
    ):
        raise ValueError("invalid_submitted_by")
    if conf["quantity_attestation"] is not True:
        raise ValueError("quantity_attestation_required")
    if not EVENT_ID.fullmatch(conf["event_id"]) or not TOKEN.fullmatch(conf["orchestration_token"]):
        raise ValueError("invalid_frontend_event_identity")
    pdf_path = Path(conf["pdf_path"])
    if (
        not isinstance(conf["pdf_path"], str)
        or len(pdf_path.parts) != 2
        or pdf_path.parts[0] != conf["event_id"]
        or not pdf_path.parts[1].lower().endswith(".pdf")
        or ".." in pdf_path.parts
    ):
        raise ValueError("invalid_frontend_pdf_path")
    children = conf["child_run_ids"]
    if not isinstance(children, dict) or set(children) != {"markdown", "extraction", "relationalisation"}:
        raise ValueError("invalid_frontend_child_run_ids")
    if any(not isinstance(value, str) or not RUN_ID.fullmatch(value) for value in children.values()):
        raise ValueError("invalid_frontend_child_run_ids")
    entries = conf["takeoff_entries"]
    if not isinstance(entries, dict) or "ARTIFACT" not in entries:
        raise ValueError("invalid_takeoff_entries")
    for scope, entry in entries.items():
        if scope != "ARTIFACT" and not SET_SCOPE.fullmatch(scope):
            raise ValueError("invalid_takeoff_scope")
        if not isinstance(entry, dict) or set(entry) != {
            "quantity_basis_override", "quantity_unit_override", "reason", "configured_by",
        }:
            raise ValueError("invalid_takeoff_entry")
        basis = entry["quantity_basis_override"]
        if basis is not None and basis not in ("PER_SET", "PER_OPENING"):
            raise ValueError("invalid_takeoff_basis")
        if scope == "ARTIFACT" and basis is None:
            raise ValueError("missing_artifact_takeoff_basis")
        unit = entry["quantity_unit_override"]
        if unit is not None and (not isinstance(unit, str) or not unit.strip()):
            raise ValueError("invalid_takeoff_unit")
        if not entry["reason"].strip() or not entry["configured_by"].strip():
            raise ValueError("missing_takeoff_provenance")
    resume = conf["resume_from_run_id"]
    if resume is not None and (not isinstance(resume, str) or not RUN_ID.fullmatch(resume)):
        raise ValueError("invalid_resume_run_id")
    return conf


def extraction_id_for(run_id):
    payload = (json.dumps(
        ["semantic_extraction_batched", run_id],
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ) + "\n").encode()
    return hashlib.sha256(payload).hexdigest()


def subprocess_output(args, *, env_extra=None, input_text=None):
    env = os.environ.copy()
    env.setdefault("DIV8_DBT_ROLE", "all_users_role")
    env.setdefault("DIV8_MART_ROLE", "all_users_role")
    if env_extra:
        env.update(env_extra)
    result = subprocess.run(
        [PYTHON, *args],
        cwd=ROOT,
        env=env,
        input=input_text,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        detail = (result.stderr or result.stdout).strip().splitlines()
        command = args[1] if args and args[0] == "-m" and len(args) > 1 else args[0]
        raise RuntimeError(f"{command}_failed:{detail[-1][:180] if detail else 'no_output'}")
    lines = result.stdout.strip().splitlines()
    return lines[-1].strip() if lines else ""


def backend_expression(expression, argument):
    output = subprocess_output(["-c", expression, argument])
    return output


def resolve_markdown(**context):
    conf = pipeline_conf(context)
    conversion = context["ti"].xcom_pull(
        task_ids="convert_pdf",
        dag_id="div8_bridgeport_markdown",
        run_id=conf["child_run_ids"]["markdown"],
    )
    if not isinstance(conversion, str) or not SHA256.fullmatch(conversion):
        raise ValueError("markdown_conversion_xcom_missing")
    return conversion


def canonicalise_and_register(**context):
    conf = pipeline_conf(context)
    extraction_run_id = conf["child_run_ids"]["extraction"]
    extraction_id = extraction_id_for(extraction_run_id)
    subprocess_output(["-m", "relationalisation.canonical_publish", "--extraction-id", extraction_id])
    subprocess_output(["-m", "relationalisation", "register-document", "--extraction-id", extraction_id])
    artifact_id = subprocess_output([
        "-m", "relationalisation", "register-canonical", "--extraction-id", extraction_id,
    ])
    if not ARTIFACT_ID.fullmatch(artifact_id):
        raise ValueError("canonical_artifact_registration_failed")
    return {"extractionId": extraction_id, "artifactId": artifact_id}


def relational_run_token(dag_run_id):
    script = (
        "import sys;"
        "from relationalisation.run_metadata import airflow_run_token;"
        "from relationalisation.settings import PUBLISHED_SCHEMA;"
        "print(airflow_run_token(PUBLISHED_SCHEMA,'div8_relationalisation',sys.argv[1]))"
    )
    token = backend_expression(script, dag_run_id)
    if not re.fullmatch(r"[0-9A-F]{32}", token):
        raise ValueError("relational_run_token_missing")
    return token


def mart_event_id(artifact_id, source_run_id, revision_id):
    script = (
        "import sys;"
        "from marts.notify import event_id;"
        "print(event_id(sys.argv[1],sys.argv[2],sys.argv[3]))"
    )
    # The helper accepts three arguments; subprocess_output only provides one positional
    # argument, so pass them through a tiny shell-free Python expression instead.
    result = subprocess.run(
        [PYTHON, "-c", script, artifact_id, source_run_id, revision_id],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError("mart_event_id_failed")
    value = result.stdout.strip().splitlines()[-1]
    if not re.fullmatch(r"component_marts__[0-9a-f]{32}", value):
        raise ValueError("mart_event_id_missing")
    return value


def configure_takeoff(**context):
    conf = pipeline_conf(context)
    registered = context["ti"].xcom_pull(task_ids="canonicalise_and_register")
    artifact_id = registered["artifactId"]
    source_run_id = relational_run_token(conf["child_run_ids"]["relationalisation"])
    run_root = ROOT / ".div8" / "frontend_runs" / conf["event_id"] / conf["orchestration_token"]
    run_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    config_path = run_root / "takeoff_config.json"
    config_path.write_text(json.dumps(conf["takeoff_entries"], indent=2, sort_keys=True) + "\n")
    revision_id = subprocess_output(
        [
            "-m", "marts", "config", "--artifact-id", artifact_id,
            "--file", str(config_path), "--execute",
        ],
        env_extra={"DIV8_MART_WRITE_APPROVED": "yes", "DIV8_MART_AUTO_TRIGGER": "no"},
    )
    if not CONFIG_REVISION.fullmatch(revision_id):
        raise ValueError("takeoff_config_activation_failed")
    return {
        "artifact_id": artifact_id,
        "extraction_id": registered["extractionId"],
        "source_relational_run_id": source_run_id,
        "config_revision_id": revision_id,
        "mart_run_id": mart_event_id(artifact_id, source_run_id, revision_id),
    }


def run_component_marts(**context):
    pipeline_conf(context)
    configured = context["ti"].xcom_pull(task_ids="configure_takeoff")
    if not isinstance(configured, dict):
        raise ValueError("takeoff_configuration_xcom_missing")
    result = subprocess_output(
        [
            "-m", "marts", "run",
            "--artifact-id", configured["artifact_id"],
            "--source-run-id", configured["source_relational_run_id"],
            "--config-revision-id", configured["config_revision_id"],
            "--execute",
        ],
        env_extra={"DIV8_MART_WRITE_APPROVED": "yes", "DIV8_MART_AUTO_TRIGGER": "no"},
    )
    if result not in {"published", "already_published"}:
        raise RuntimeError("mart_publication_incomplete")
    return {**configured, "mart_status": result}


def child_trigger(task_id, dag_id, run_id_template, conf, timeout_minutes):
    return TriggerDagRunOperator(
        task_id=task_id,
        trigger_dag_id=dag_id,
        trigger_run_id=run_id_template,
        conf=conf,
        wait_for_completion=True,
        poke_interval=15,
        execution_timeout=timedelta(minutes=timeout_minutes),
        retries=0,
    )


with DAG(
    dag_id="div8_frontend_takeoff",
    description="End-to-end orchestration of the existing Division 08 pipeline for one uploaded PDF",
    schedule=None,
    start_date=START,
    catchup=False,
    max_active_runs=1,
    render_template_as_native_obj=True,
    default_args={"retries": 0},
    tags=["div8", "frontend", "orchestration"],
) as dag:
    trigger_markdown = child_trigger(
        "trigger_markdown",
        "div8_bridgeport_markdown",
        "{{ dag_run.conf['child_run_ids']['markdown'] }}",
        {
            "type": "pdf_arrived",
            "event_id": "{{ dag_run.conf['event_id'] }}",
            "pdf_path": "{{ dag_run.conf['pdf_path'] }}",
        },
        45,
    )
    resolve_markdown_conversion = PythonOperator(
        task_id="resolve_markdown_conversion",
        python_callable=resolve_markdown,
    )
    trigger_extraction = child_trigger(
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
    canonicalise = PythonOperator(
        task_id="canonicalise_and_register",
        python_callable=canonicalise_and_register,
    )
    trigger_relationalisation = child_trigger(
        "trigger_relationalisation",
        "div8_relationalisation",
        "{{ dag_run.conf['child_run_ids']['relationalisation'] }}",
        {"artifact_id": "{{ ti.xcom_pull(task_ids='canonicalise_and_register')['artifactId'] }}"},
        60,
    )
    configure = PythonOperator(
        task_id="configure_takeoff",
        python_callable=configure_takeoff,
    )
    publish_marts = PythonOperator(
        task_id="publish_component_marts",
        python_callable=run_component_marts,
        execution_timeout=timedelta(minutes=60),
    )

    (
        trigger_markdown
        >> resolve_markdown_conversion
        >> trigger_extraction
        >> canonicalise
        >> trigger_relationalisation
        >> configure
        >> publish_marts
    )
