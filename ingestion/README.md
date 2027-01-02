# Division 08 Markdown ingestion

New arrivals use `pdf_<PDF SHA-256>` as their provisional document and project
IDs. No project registry or gold is needed. PyMuPDF4LLM
renders one Markdown chunk per physical page. One conversion produces a
complete `document.md` with page markers and a `document.pages.jsonl`
with the same page text. `schedule_integrity` checks the conversion before
upload. The task logs the linked review path and stops without retry on an
unresolved schedule. It also writes the audited extraction-ready Markdown;
only the original conversion is landed. After a rule update, rerun the gate against the original
conversion. Only the original Markdown is landed; the batched DAG needs
access to the same `.div8/integrity` workspace. No model is called at landing.

## Set up locally

Use Python 3.12, `uv`, dbt v2, and the Astro CLI. From the repository root:

```sh
test -x .venv/bin/python || uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r semantic_extraction/requirements.txt
cp -n dbt/profiles.example.yml dbt/profiles.yml
.venv/bin/python -m unittest ingestion.test_ingestion -v
```

### Persist Snowflake settings

Keep the `env_var(...)` expressions in `dbt/profiles.yml`. dbt resolves
them from the process environment, and the Python uploader reads the
same variables. Put your local values in the Git-ignored `airflow/.env`
file rather than pasting them into the dbt profile.

Use the key pair, role, and compute warehouse from your working
Snowflake profile, with a role authorized for the pilot schema. The
landing database and schema are `BOOTCAMP.STUDENT_MOMO98_DIV8`, not the
compute warehouse. Leave the Encore profile unchanged.

| Setting | Value |
| --- | --- |
| `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER` | Your Snowflake login settings |
| `SNOWFLAKE_ROLE`, `SNOWFLAKE_WAREHOUSE` | Your active role and compute warehouse |
| `SNOWFLAKE_PRIVATE_KEY_PATH` | Absolute path to the existing key outside the repo |
| `DBT_ENV_SECRET_SNOWFLAKE_PRIVATE_KEY_PASSPHRASE` | Passphrase, only for an encrypted key |

Use shell-compatible `NAME='value'` assignments in `airflow/.env`.
Omit the passphrase variable if the key is unencrypted. Keep the key
outside the repository, restrict the environment file with
`chmod 600 airflow/.env`, and keep secret values out of shell history,
Git, and DAG run configs.

In each new terminal used for Astro, dbt, or the uploader, load your local
settings and run the read-only connection checks from the repo root:

```sh
set -a
source airflow/.env
set +a
dbt debug --project-dir dbt --profiles-dir dbt
.venv/bin/python -m ingestion.upload_markdown preflight
```

`set -a` exports the assignments so child processes can see them.
Activating `.venv` selects Python; it does not load Snowflake settings.

## Simulate a PDF arrival

After loading the settings, start the dedicated local Airflow project,
unpause the DAG once, and submit the PDF.

```sh
export DIV8_DBT="$(command -v dbt)"
export AIRFLOW__API__HOST=127.0.0.1
(cd airflow && astro dev start --standalone --no-proxy --no-browser --port 8082 --wait 2m)
(cd airflow && astro dev run dags unpause div8_bridgeport_markdown)
python3 ingestion/trigger_pdf_arrival.py \
  "eval_set/bridgeport/Bridgeport - 08-70-00-Hardware-Schedule - REF.pdf"
```

If Airflow is already running and you changed `.env`, let any active
run finish. Load the updated settings as shown in the setup section,
then restart instead of running `astro dev start`:

```sh
export DIV8_DBT="$(command -v dbt)"
export AIRFLOW__API__HOST=127.0.0.1
(cd airflow && astro dev restart --standalone --no-proxy --port 8082 --wait 2m)
(cd airflow && astro dev ps)
```

The restart applies the updated settings without clearing local Airflow
history. Do not add `--kill`, which removes local Airflow data.

The script finishes copying the file under `.div8/inbox/<event_id>/`,
then submits `pdf_arrived` with the event ID and a relative PDF path.
It prints the Airflow run ID on successful submission; completion is
visible in the local Airflow UI at `http://localhost:8082`. The tasks are
`convert_pdf → schedule_integrity → prepare_snowflake → upload_markdown → dbt_build`. A run
uses `.div8/runs/<event_id>/<conversion_id>/`, and only the conversion ID
is passed through XCom. No watcher or cron job is needed.

Run the script again to submit another event. With the same source file
name, PDF bytes, and Markdown output, the new run reuses the same stage
prefix and page IDs. It does not overwrite staged files or duplicate
rows. The DAG is a local shared-filesystem pilot, not a multi-worker
deployment.

## Run or inspect the steps directly

Load the Snowflake settings in your shell as shown in the setup section
before running these commands.

```sh
conversion_id=$(.venv/bin/python -m ingestion.pdf_to_markdown \
  "eval_set/bridgeport/Bridgeport - 08-70-00-Hardware-Schedule - REF.pdf" \
  --output .div8/converted)
dbt debug --project-dir dbt --profiles-dir dbt
.venv/bin/python -m ingestion.upload_markdown preflight
dbt run-operation create_markdown_landing --project-dir dbt --profiles-dir dbt
.venv/bin/python -m ingestion.upload_markdown upload \
  --conversion-id "$conversion_id" --output .div8/converted
dbt build --project-dir dbt --profiles-dir dbt --select document_markdown_pages \
  --vars "{markdown_conversion_id: \"$conversion_id\"}"
.venv/bin/python -m ingestion.upload_markdown verify \
  --conversion-id "$conversion_id" --output .div8/converted
```

- **Stage:** `@BOOTCAMP.STUDENT_MOMO98_DIV8.DIV8_MARKDOWN_STAGE/<conversion_id>/`
  holds the `.md` and `.pages.jsonl`. The JSONL is the dbt input.
- **Table:** `BOOTCAMP.STUDENT_MOMO98_DIV8.DOCUMENT_MARKDOWN_PAGES`
  contains one row per physical PDF page per conversion. The batched DAG
  uses the ordered pages and verified discovery snapshot, not fixed ranges.
  The direct commands above exercise landing alone; use the arrival DAG
  to produce a gated conversion for extraction.
- **Fidelity:** The converter preserves page boundaries and generated
  text, but table detection can split words across cells or reorder
  nearby fragments. For example, page 3 splits `EXTERIOR` across table
  columns. The pilot does not repair or interpret these fragments.

To run the next phase on a landed conversion, see the
[semantic extraction runbook](../semantic_extraction/README.md).

Review the PyMuPDF/MuPDF AGPL or commercial licensing before using
the toolchain in a proprietary deployment.
