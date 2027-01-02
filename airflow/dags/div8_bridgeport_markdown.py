"""Land page-level Markdown after structural schedule checks."""

from datetime import datetime, timedelta, timezone
from os import environ
from pathlib import Path
from shlex import quote

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

ROOT = Path(__file__).resolve().parents[2]
PYTHON = quote(environ.get("DIV8_PYTHON", str(ROOT / ".venv/bin/python")))
DBT = quote(environ.get("DIV8_DBT", "dbt"))
DBT_ARGS = '--project-dir dbt --profiles-dir dbt --target dev'
CONVERSION = '{{ ti.xcom_pull(task_ids="convert_pdf") }}'


with DAG(
    dag_id="div8_bridgeport_markdown",
    description="Land page-level Markdown from a local pdf_arrived event",
    schedule=None,
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=1)},
    tags=["div8", "dbt"],
) as dag:
    convert_pdf = BashOperator(
        task_id="convert_pdf",
        cwd=str(ROOT),
        bash_command=f"{PYTHON} -m ingestion.pdf_to_markdown --arrival",
        env={"PDF_ARRIVAL": '{{ dag_run.conf | tojson }}'},
        append_env=True,
        do_xcom_push=True,
    )
    integrity = BashOperator(
        task_id="schedule_integrity", retries=0, cwd=str(ROOT),
        bash_command=f"{PYTHON} -m semantic_extraction.gate",
        env={"PDF_ARRIVAL": '{{ dag_run.conf | tojson }}', "DIV8_CONVERSION_ID": CONVERSION},
        append_env=True, do_xcom_push=False,
    )
    prepare_snowflake = BashOperator(
        task_id="prepare_snowflake",
        cwd=str(ROOT),
        bash_command=f"set -e; {PYTHON} -m ingestion.upload_markdown preflight; "
                     f"{DBT} run-operation create_markdown_landing {DBT_ARGS}",
        do_xcom_push=False,
    )
    upload_markdown = BashOperator(
        task_id="upload_markdown",
        cwd=str(ROOT),
        bash_command=f'{PYTHON} -m ingestion.upload_markdown upload '
                     '--conversion-id "$DIV8_CONVERSION_ID" --event-id "$DIV8_EVENT_ID"',
        env={"DIV8_CONVERSION_ID": CONVERSION, "DIV8_EVENT_ID": '{{ dag_run.conf["event_id"] }}'},
        append_env=True,
        do_xcom_push=False,
    )
    dbt_build = BashOperator(
        task_id="dbt_build",
        cwd=str(ROOT),
        bash_command=f'set -e; {DBT} build --select document_markdown_pages {DBT_ARGS} '
                     '--vars "{markdown_conversion_id: \\"$DIV8_CONVERSION_ID\\"}"; '
                     f'{PYTHON} -m ingestion.upload_markdown verify '
                     '--conversion-id "$DIV8_CONVERSION_ID" --event-id "$DIV8_EVENT_ID"',
        env={"DIV8_CONVERSION_ID": CONVERSION, "DIV8_EVENT_ID": '{{ dag_run.conf["event_id"] }}'},
        append_env=True,
        do_xcom_push=False,
    )

    convert_pdf >> integrity >> prepare_snowflake >> upload_markdown >> dbt_build
