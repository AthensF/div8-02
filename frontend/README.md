# Division 08 takeoff frontend

A Next.js user experience for the existing Division 08 PDF-to-takeoff pipeline.
It is deliberately document-agnostic: no hardware set, opening, component or
expected result is hard-coded, and development mock states are prominently
labelled as synthetic.

## Architecture

```text
browser
  -> Next.js server routes
      -> existing inbox PDF event layout (.div8/inbox/<event>/<file>.pdf)
      -> Airflow REST API
      -> Snowflake published tables
Airflow
  -> existing markdown DAG
  -> existing checkpointed semantic extraction DAG
  -> existing canonicalisation and relationalisation modules/DAG
  -> existing mart CLI and dbt models
Snowflake
  -> DIM_COMPONENTS and FCT_COMPONENT_SUMMARY
```

`airflow/dags/div8_frontend_takeoff.py` is the only new orchestration glue.
It does not implement extraction, canonicalisation, relationalisation or mart
business logic. It sequences the existing contracts because no existing DAG
previously chained the whole document lifecycle in one user-initiated run.
The mart stage invokes the existing `python -m marts run --execute` command
from the orchestrator so the write approval remains scoped to a run whose
configuration includes the user's explicit quantity attestation. It does not
weaken the global `DIV8_MART_WRITE_APPROVED` gate.

## Submission history

The `/submissions` page lists every processing request the backend has
accepted, newest first. Airflow DAG runs are the system of record: a
submission exists only after the user explicitly submits and the
`div8_frontend_takeoff` DAG run is created, so the history survives browser
closure and application restarts with no additional persistence layer. Each
row shows the project name, document filename, optional submitter name,
submission time and run state, and links back into the existing
`/?run=<runId>` progress/results flow. Runs that fail downstream but are
later recovered continue to resolve their published results through the
lineage-checked lookup described below.

## Local development

### 1. Backend prerequisites

Run Airflow standalone from this worktree so the scheduler and the execution
and metadata APIs use the same port and credentials. The metadata database
must be the one under:

```text
airflow/.astro/standalone/airflow.db
```

Port `8082` on this machine can belong to another worktree. From the repo
root, use port `8092` for the entire Airflow instance:

```sh
(cd airflow && AIRFLOW__API__HOST=127.0.0.1 astro dev start \
  --standalone --no-proxy --no-browser --port 8092 --wait 2m)
```

If this worktree is already running on the wrong port, wait for any active
runs to finish, stop it with `(cd airflow && astro dev stop --standalone)`,
and start it using the command above. Stop any separately launched
`dev-airflow-api.sh` process before starting on `8092`; a metadata-only
health check does not prove that this worktree's scheduler can execute tasks.

Ensure the required DAGs are unpaused in this worktree's metadata database:

```sh
export AIRFLOW_HOME="$PWD/airflow/.astro/standalone"
airflow/.venv/bin/airflow dags unpause div8_frontend_takeoff
airflow/.venv/bin/airflow dags unpause div8_relationalisation
airflow/.venv/bin/airflow dags unpause div8_bridgeport_markdown
airflow/.venv/bin/airflow dags unpause semantic_extraction_batched
```

The repository-root virtual environment must include the relationalisation
requirements because the existing DAGs invoke `.venv/bin/python`:

```sh
uv pip install --python .venv/bin/python -r relationalisation/requirements.txt
```

For the Python unit-test suite, install the pinned test additions as well:

```sh
uv pip install --python .venv/bin/python -r tests/relationalisation/requirements.txt
```

Snowflake connection settings are read server-side from `airflow/.env` when
present. They are never sent to the browser.

Before submitting a document, make sure this worktree's ignored
`dbt/profiles.yml` has both `rel_dev` and `marts_dev` under `div8.outputs`.
Merge those entries from [the example profile](../dbt/profiles.example.yml)
without replacing the existing `dev` output or credentials. Set
`DIV8_DBT_ROLE` and `DIV8_MART_ROLE` in the Airflow worker environment, not just
in an interactive shell. The relationalisation models check `DIV8_DBT_ROLE`
explicitly at compile time, even if a dbt connection check succeeds. With
the same environment used by the workers, verify each target with
`dbt debug --connection --project-dir dbt --profiles-dir dbt --target <target>`.
A successful Markdown stage only exercises `dev`; it does not verify either
downstream target.

### 2. Start the frontend

Use Node 22 or newer. In this worktree the existing runtime can be used as
follows:

```sh
export PATH="$PWD/.div8/node-runtime/current/bin:$PATH"
cd frontend
npm install
npm run dev -- --hostname 127.0.0.1 --port 3100
```

Open <http://127.0.0.1:3100/>.

### 3. Synthetic development states

These states exercise loading, failure and results presentation without any
PDF inspection, pipeline writes or inference:

- <http://127.0.0.1:3100/?mock=progress>
- <http://127.0.0.1:3100/?mock=failure>
- <http://127.0.0.1:3100/?mock=results>

They are marked `Synthetic mock` in the interface and must not be interpreted
as extraction output.

### 4. Verification

```sh
export PATH="$PWD/.div8/node-runtime/current/bin:$PATH"
cd frontend
npm test
npm run typecheck
npm run build
```

Stop the dev server before `npm run build`; Next.js development and production
builds share `.next` by default. Restart the dev server afterwards for browser
testing.

For the orchestration DAG syntax/import check:

```sh
airflow/.venv/bin/python -m py_compile airflow/dags/div8_frontend_takeoff.py
```

## Runtime configuration

Copy `.env.example` only as a reference; do not commit real secrets.

| Variable | Purpose |
| --- | --- |
| `DIV8_AIRFLOW_API_URL` | Airflow metadata API. Defaults to `http://127.0.0.1:8092`. |
| `DIV8_AIRFLOW_API_TOKEN` | Bearer token. Required for non-loopback Airflow APIs. |
| `DIV8_AIRFLOW_API_USERNAME` / `DIV8_AIRFLOW_API_PASSWORD` | Optional local simple-auth token credentials; `admin`/`admin` is the local development default. |
| `DIV8_REPO_ROOT` | Repository root used to locate `airflow/.env` and `.div8/inbox`. |
| `DIV8_INBOX_ROOT` | Optional override for the existing inbox root. It must be shared with the Airflow host. |
| `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER`, `SNOWFLAKE_ROLE`, `SNOWFLAKE_WAREHOUSE` | Snowflake session settings. |
| `SNOWFLAKE_PRIVATE_KEY_PATH` | Local path to the JWT key. |
| `SNOWFLAKE_PRIVATE_KEY` | PEM key contents for serverless deployment where a local key path is unavailable. |
| `DBT_ENV_SECRET_SNOWFLAKE_PRIVATE_KEY_PASSPHRASE` | Optional private-key passphrase. |

## End-to-end behaviour

Uploading a PDF only stores it in the existing inbox event layout. No pipeline
run starts at upload time. Processing starts only after the user chooses the
quantity basis/unit, attests to that interpretation and presses **Submit
processing request**.

The progress screen polls Airflow every five seconds while the run is active.
If the orchestrator fails while its extraction child is still queued or running,
the screen reports both states and keeps polling. Refreshing the browser recovers the
active run from local browser storage. Extraction progress is the real count
of mapped batch task instances; it is not a fabricated percentage. If the
extraction registry reports a checkpointable provider failure, the interface
offers the existing checkpoint resume path.

### Intra-batch Codex activity

The extraction provider still requires the existing final structured response
and validation. In addition, it now consumes the `codex exec --json` event
stream while the subprocess is running and emits small activity records into
the mapped batch task log. Those records contain only operational metadata:
batch ordinal/id, hardware-set references, event type, receipt timestamps,
completion token usage when Codex reports it, and error codes. They do not
contain prompts, reasoning text, model output or document text.

The status route reads the running mapped task log by `map_index` and try
number, using Airflow's continuation token. The progress screen shows the active
batch, its exact set references, elapsed time and last lifecycle event through
the five-second poll. Older runs or unavailable logs can still report ordinary
Airflow batch status. A quiet interval is not proof of a stall, and the CLI
reports token usage at turn completion, not continuously.

The manifest supplies planned set counts. Validated set counts require both a
successful Airflow batch task and a matching validated checkpoint in the batch
registry. They do not advance at `turn.completed`. A reused checkpoint may
complete without making a Codex call. In Airflow, look for `DIV8_CODEX_ACTIVITY:`
in the `build_manifest` or mapped `extract_and_validate_batch` task log.

Results are read only after the mart stage has produced published rows. The
query is pinned to the artifact, source relational run and configuration
revision recorded by the orchestrator. Contributing sets are attributed using
the published v1 component identity rule and are shown in source ordinal
order. The existing mart schema does not persist a line-to-component linkage,
so the results route evaluates that deterministic v1 identity rule read-only
over the already published raw rows. This is the single intentional duplicate
of backend logic; if the backend later exposes the linkage directly, the
frontend should use it instead.

### Recovered downstream publications

The orchestrator's `configure_takeoff` XCom is the primary source of result
lineage. When a run fails or is cleared before that task — while a later
relationalisation run publishes marts for the same canonical artifact — the
results endpoint falls back to a read-only, lineage-checked lookup. The lookup
joins the extraction registry to the canonical artifact, the succeeded
relationalisation run and the published mart rows, then requires the
publication's entire `TAKEOFF_CONFIG` scope set to match the failed run's
saved configuration exactly (basis, unit, reason and actor for every scope).
Zero or ambiguous matches produce no results. The results screen labels these
as a **recovered downstream publication** so they cannot be mistaken for the
original orchestrator's output. The UI opens recovered results automatically
when it finds a matching publication. Open `/?run=<orchestrator-run-id>` to
select a specific run instead of the last run saved in this browser. **Check
for published results** is available on failed runs to check again.

## Traceability and troubleshooting

Every processing run is traceable end to end. The progress screen has a
collapsed **Traceability for troubleshooting** panel listing the correlating
identifiers as they become available:

- the orchestrator DAG run (`div8_frontend_takeoff / <run id>`)
- the child DAG runs for markdown conversion, semantic extraction and
  relationalisation
- the inbox event id, markdown conversion id, extraction id, canonical
  artifact id, relational run id, configuration revision id and mart run id

The results screen has a matching **Result lineage for troubleshooting** panel
pinning the displayed numbers to the exact canonical artifact, relational run
and configuration revision that produced them, with a link back to the full
pipeline trace.

### Machine-readable trace endpoint

For a coding agent or an engineer, the fastest entry point is:

```sh
curl -s http://127.0.0.1:3100/api/runs/<orchestrator-run-id>/trace | python3 -m json.tool
```

It returns one JSON document containing:

- the orchestrator run state plus every task instance state, timing and try number
- the same per-task detail for each child DAG run
- the orchestrator XCom values for `resolve_markdown_conversion`,
  `canonicalise_and_register`, `configure_takeoff` and `publish_component_marts`
- the per-batch extraction registry rows from
  `BOOTCAMP.STUDENT_MOMO98_DIV8.SEMANTIC_EXTRACTION_BATCH_REGISTRY`
  (status, error codes, token counts, timing — no prompts or payloads)
- the submitted takeoff configuration entries

The trace deliberately contains no credentials, document content, prompts or
LLM payloads. It is metadata-only. Treat it as sensitive operational data on
any public deployment: it must sit behind the same authentication layer as
the rest of the app.

### Drilling into Airflow

With the identifiers from the trace, query the Airflow API directly for logs
and deeper state (the frontend's server env already resolves these
credentials):

```sh
# task instances for any run
curl -H "Authorization: Bearer $TOKEN" \
  "http://127.0.0.1:8092/api/v2/dags/<dag-id>/dagRuns/<run-id>/taskInstances"

# a specific task log, using the try number from the trace
curl -H "Authorization: Bearer $TOKEN" \
  "http://127.0.0.1:8092/api/v2/dags/<dag-id>/dagRuns/<run-id>/taskInstances/<task-id>/logs/<try-number>?full_content=true"

# a mapped extraction batch log (map_index 0 is batch ordinal 1)
curl -H "Authorization: Bearer $TOKEN" \
  "http://127.0.0.1:8092/api/v2/dags/semantic_extraction_batched/dagRuns/<run-id>/taskInstances/extract_and_validate_batch/logs/<try-number>?map_index=0&full_content=true"
```

URL-encode run ids when they contain characters outside `[A-Za-z0-9._-]`.
Useful DAG ids are `div8_frontend_takeoff`, `div8_bridgeport_markdown`,
`semantic_extraction_batched` and `div8_relationalisation`.

### Drilling into Snowflake

- Extraction batch outcomes: `SEMANTIC_EXTRACTION_BATCH_REGISTRY` keyed by
  `airflow_run_id` = the extraction child run id, or `extraction_id` for the
  durable artifact lineage.
- Raw relational rows: schema `BOOTCAMP.DIV8_RELATIONAL__V1_0_0`, keyed by
  the canonical artifact id / relational run id.
- Published marts: schema `component_marts__<32-char-hex>` derived from the
  canonical artifact id, keyed by the artifact id, source relational run id
  and configuration revision id recorded in the `configure_takeoff` XCom.

### Common failure-to-identifier map

| Symptom in UI | First place to look |
| --- | --- |
| `markdown_run_not_started` | Orchestrator `trigger_markdown` task; if its attempt log is empty, check the scheduler's execution API URL and executor logs |
| Conversion failure | `convert_pdf` task log of the markdown child run |
| No schedule / integrity review | `discover_schedule` / integrity task logs of the markdown child run |
| Token limit or timeout | `error_code` in the batch registry rows of the trace |
| Canonicalisation failure | `canonicalise_and_register` task log of the orchestrator run |
| Relationalisation failure | child relationalisation run task states and logs |
| Results missing or empty | `configure_takeoff` and `publish_component_marts` XCom values |

## Vercel deployment notes and current blocker

The frontend is a standard Next.js application and can be deployed with the
Vercel project root set to `frontend`. Long-running processing continues in
Airflow independently of frontend HTTP requests.

However, an end-to-end public deployment is **not yet fully supported** by
the existing backend contract:

1. `/api/uploads` currently writes the PDF into the local filesystem inbox
   used by the existing ingestion contract.
2. Vercel serverless functions cannot write to this Mac's `.div8/inbox`.
3. Vercel serverless request-size limits also make large PDF upload through a
   serverless function unsuitable as the production ingestion path.

The minimum missing backend integration is a secure ingestion handoff
co-located with Airflow: a small authenticated upload service or object-store
watcher that materialises the PDF into `.div8/inbox/<event>/<file>.pdf` using
the unchanged existing event contract. That backend integration has not been
implemented here because this branch is frontend-first and does not duplicate
pipeline business logic.

Before any production deployment, also enable Vercel Deployment Protection or
another authentication layer. An unauthenticated public deployment would let
third parties submit documents and incur LLM extraction cost.

For localhost testing, no such ingestion bridge is needed because the Next.js
server and Airflow share the same filesystem.
