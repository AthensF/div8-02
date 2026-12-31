"""One manual artifact trigger; no user-controlled values in shell source."""

from datetime import UTC, datetime, timedelta
from os import environ
from pathlib import Path
from shlex import quote

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

ROOT = Path(__file__).resolve().parents[2]
CLI = quote(environ.get("DIV8_PYTHON", str(ROOT / ".venv/bin/python"))) + " -m relationalisation"
START = datetime(2026, 1, 1, tzinfo=UTC)


def task(task_id, phase):
    return BashOperator(
        task_id=task_id,
        cwd=str(ROOT),
        bash_command=f"{CLI} airflow-phase {phase}",
        env={"DIV8_WAP_CONF": "{{ dag_run.conf | tojson }}", "DIV8_WAP_RUN": "{{ run_id }}"},
        append_env=True,
        do_xcom_push=False,
        skip_on_exit_code=None,
        retries=1 if phase in ("resolve", "start", "publish") else 0,
        retry_delay=timedelta(minutes=1),
        trigger_rule="all_done" if phase == "finalise" else "all_success",
    )


with DAG(
    "div8_relationalisation",
    schedule=None,
    start_date=START,
    catchup=False,
    max_active_runs=1,
    tags=["div8", "dbt", "snowflake"],
) as dag:
    resolve = task("resolve_artifact", "resolve")
    start = task("start_relationalisation_run", "start")
    verify = task("verify_artifact", "verify")
    prepare = task("prepare_dbt_input", "prepare-dbt")
    write = task("write_candidates", "write-candidates")
    audit = task("audit_candidates", "audit")
    publish = task("publish_relational_projection", "publish")
    finalise = task("finalise_relationalisation_run", "finalise")
    resolve >> start >> verify >> prepare >> write >> audit >> publish
    [resolve, start, verify, prepare, write, audit, publish] >> finalise


with DAG(
    "div8_relationalisation_retention",
    schedule="0 4 * * *",
    start_date=START,
    catchup=False,
    max_active_runs=1,
    tags=["div8", "maintenance"],
) as retention:
    BashOperator(
        task_id="inspect_expired_candidates",
        cwd=str(ROOT),
        do_xcom_push=False,
        bash_command=f"{CLI} cleanup"
        + (" --execute" if environ.get("DIV8_CLEANUP_APPROVED") == "yes" else ""),
        retries=1,
        retry_delay=timedelta(minutes=5),
    )
