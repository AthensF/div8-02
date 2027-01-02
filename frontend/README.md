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

## Local development

### 1. Backend prerequisites

Keep the existing Airflow standalone scheduler, dag processor and triggerer
running in this worktree. The metadata database must be the one under:

```text
airflow/.astro/standalone/airflow.db
```

Port `8082` on this machine can belong to another worktree. Do not assume it
is this repository's API. Start a dedicated metadata API for this worktree on
port `8092`:

```sh
frontend/scripts/dev-airflow-api.sh
```

The script stores local development signing keys in ignored files under
`.div8/frontend/` and serves only `127.0.0.1`.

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

The progress screen polls Airflow every five seconds while the run is active
and stops polling at a terminal state. Refreshing the browser recovers the
active run from local browser storage. Extraction progress is the real count
of mapped batch task instances; it is not a fabricated percentage. If the
extraction registry reports a checkpointable provider failure, the interface
offers the existing checkpoint resume path.

Results are read only after the mart stage has produced published rows. The
query is pinned to the artifact, source relational run and configuration
revision recorded by the orchestrator. Contributing sets are attributed using
the published v1 component identity rule and are shown in source ordinal
order. The existing mart schema does not persist a line-to-component linkage,
so the results route evaluates that deterministic v1 identity rule read-only
over the already published raw rows. This is the single intentional duplicate
of backend logic; if the backend later exposes the linkage directly, the
frontend should use it instead.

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
  `BOOTCAMP.BOOTCAMP_ALL_GROUP.SEMANTIC_EXTRACTION_BATCH_REGISTRY`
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
  "http://127.0.0.1:8092/api/v2/dags/<dag-id>/dagRuns/<run-id>/taskInstances/<task-id>/logs/<try-number>"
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
