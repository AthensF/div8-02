"""Manually extract and stage a validated hardware schedule from landed Markdown."""

from datetime import datetime, timedelta, timezone
from os import environ
from pathlib import Path
from shlex import quote

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

ROOT = Path(__file__).resolve().parents[2]
PYTHON = quote(environ.get("SEMANTIC_PYTHON", str(ROOT / ".venv/bin/python")))
RUN_ID = "{{ run_id }}"


def task(action, *, env=None, do_xcom_push=False, **kwargs):
    return BashOperator(
        task_id=action,
        cwd=str(ROOT),
        bash_command=f"{PYTHON} -m semantic_extraction {action}",
        env={"SEMANTIC_RUN_ID": RUN_ID, **(env or {})},
        append_env=True,
        do_xcom_push=do_xcom_push,
        skip_on_exit_code=None,
        **kwargs,
    )


with DAG(
    dag_id="semantic_extraction",
    description="Extract a nested hardware schedule from a staged Markdown conversion",
    schedule=None,
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=1)},
    tags=["semantic_extraction", "snowflake"],
) as dag:
    retrieve_markdown = task("retrieve_markdown", env={"SEMANTIC_RUN_CONF": "{{ dag_run.conf | tojson }}"})
    semantic_extract = task("semantic_extract", retries=0, execution_timeout=timedelta(minutes=65))
    validate_extraction = task("validate_extraction", retries=0)
    upload_raw_extraction = task("upload_raw_extraction", do_xcom_push=True)
    register_extraction = task(
        "register_extraction",
        trigger_rule="all_done",
        env={"SEMANTIC_UPLOADED_ID": '{{ ti.xcom_pull(task_ids="upload_raw_extraction") or "" }}'},
    )

    retrieve_markdown >> semantic_extract >> validate_extraction >> upload_raw_extraction >> register_extraction
