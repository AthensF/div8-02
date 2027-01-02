"""Manually run checkpointed hardware-set batches without changing the one-call DAG."""

import json
from datetime import datetime, timedelta, timezone
from os import environ
from pathlib import Path
from shlex import quote

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

ROOT = Path(__file__).resolve().parents[2]
PYTHON = quote(environ.get("SEMANTIC_PYTHON", str(ROOT / ".venv/bin/python")))
RUN_ID = "{{ run_id }}"


def task(action, *, task_id, env=None, do_xcom_push=False, **kwargs):
    return BashOperator(
        task_id=task_id, cwd=str(ROOT),
        bash_command=f"{PYTHON} -m semantic_extraction batch_{action}",
        env={"SEMANTIC_RUN_ID": RUN_ID, **(env or {})}, append_env=True,
        do_xcom_push=do_xcom_push, skip_on_exit_code=None, **kwargs,
    )


with DAG(
    dag_id="semantic_extraction_batched",
    description="Checkpointed structured extraction by complete hardware-set batch",
    schedule=None,
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=1)},
    tags=["semantic_extraction", "snowflake"],
) as dag:
    retrieve_markdown = task(
        "retrieve", task_id="retrieve_markdown", retries=0, env={"SEMANTIC_RUN_CONF": "{{ dag_run.conf | tojson }}"},
    )
    build_manifest = task("build", task_id="build_manifest", retries=0, do_xcom_push=True, output_processor=json.loads)
    extract_and_validate_batch = BashOperator.partial(
        task_id="extract_and_validate_batch", cwd=str(ROOT),
        bash_command=f"{PYTHON} -m semantic_extraction batch_process",
        append_env=True, do_xcom_push=False, skip_on_exit_code=None,
        retries=0, execution_timeout=timedelta(minutes=65),
        max_active_tis_per_dag=1,
        map_index_template="{{ task.env['SEMANTIC_BATCH_ID'][:12] }}",
    ).expand(env=build_manifest.output)
    merge_and_validate = task("merge", task_id="merge_and_validate", retries=0)
    publish_if_document = task("publish", task_id="publish_if_document", retries=1)
    finalize_run = task("finalize", task_id="finalize_run", retries=0, trigger_rule="all_done")

    retrieve_markdown >> build_manifest >> extract_and_validate_batch >> merge_and_validate >> publish_if_document
    [extract_and_validate_batch, publish_if_document] >> finalize_run
