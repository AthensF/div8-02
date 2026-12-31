"""Run mart interpretation only after an admitted canonical raw publish/config change."""

from datetime import UTC, datetime, timedelta
from os import environ
from pathlib import Path
from shlex import quote

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

ROOT = Path(__file__).resolve().parents[2]
CLI = quote(environ.get("DIV8_PYTHON", str(ROOT / ".venv/bin/python"))) + " -m marts"
START = datetime(2026, 1, 1, tzinfo=UTC)

with DAG(
    "div8_component_marts", schedule=None, start_date=START, catchup=False,
    max_active_runs=1, tags=["div8", "dbt", "marts"],
) as dag:
    BashOperator(
        task_id="build_audit_publish_marts", cwd=str(ROOT),
        bash_command=f"{CLI} run-trigger",
        env={"DIV8_MART_CONF": "{{ dag_run.conf | tojson }}",
             "DIV8_MART_DAG_RUN_ID": "{{ run_id }}"},
        append_env=True, do_xcom_push=False, retries=1,
        retry_delay=timedelta(minutes=1),
    )

with DAG(
    "div8_component_marts_dispatch", schedule="*/10 * * * *",
    start_date=START, catchup=False, max_active_runs=1,
    tags=["div8", "marts", "maintenance"],
) as dispatch:
    BashOperator(
        task_id="reconcile_successful_canonical_runs", cwd=str(ROOT),
        bash_command=f"{CLI} reconcile", do_xcom_push=False, retries=1,
        retry_delay=timedelta(minutes=2),
    )
