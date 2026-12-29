# Semantic extraction

The manually triggered `semantic_extraction` DAG reads the already landed
Bridgeport Markdown. It sends physical PDF pages 3-49 together in one
Codex invocation, validates the nested JSON and registers one staged
artifact per successful run. It does not create hardware set, opening or
component line tables. The PDF ingestion DAG is unchanged.

## Setup

Run from the repo root with the existing local Astro standalone project:

```sh
uv pip install --python .venv/bin/python -r semantic_extraction/requirements.txt
.venv/bin/python -m unittest semantic_extraction.test_semantic_extraction ingestion.test_ingestion
```

Install the official Codex CLI if needed. The pilot was developed against
`codex-cli 0.179.0`. Run `codex login` once as the same local user who runs
Astro and choose **Sign in with ChatGPT**, then check `codex login status`.
Use a model available to that login; the default is `gpt-6.2-sol`.
Optional settings in the environment that starts Astro:

| Setting | Default |
| --- | --- |
| `SEMANTIC_MODEL` | `gpt-6.2-sol` |
| `SEMANTIC_CODEX_EXECUTABLE` | `codex` on the worker's `PATH`; set an absolute path if needed |
| `SEMANTIC_TIMEOUT_SECONDS` | `2400`, with a maximum of `3600` |
| `SEMANTIC_PYTHON` | the repo-root `.venv/bin/python` |

No OpenAI API key is needed. The provider requires the CLI's local
ChatGPT sign-in; it neither forwards API keys nor falls back to the paid
API. ChatGPT usage and any existing credits follow the signed-in plan.
Check allowance, credit auto-top-up and account data controls before
sending a project schedule. The OpenAI service receives the Markdown;
choosing a local CLI does not make inference local.

Load the existing Snowflake settings and bootstrap the two landing
objects once. Do not paste credentials into a profile or a run payload.

```sh
set -a
source airflow/.env
set +a
.venv/bin/python -m semantic_extraction check_landing
dbt run-operation create_semantic_landing --project-dir dbt --profiles-dir dbt
.venv/bin/python -m semantic_extraction check_landing --require-objects
```

The bootstrap creates an internal stage and a metadata-only registry in
`BOOTCAMP.STUDENT_MOMO98_DIV8`. It does not replace existing objects.

## Trigger and inspect

First test the worker with a synthetic one-set schedule and the
actual generated schema. This command makes one subscription-authenticated
Codex call, without reading or uploading any Bridgeport data:

```sh
(cd airflow && astro dev run tasks test semantic_extraction retrieve_markdown \
  --env-vars '{"SEMANTIC_SMOKE_TEST":"1"}')
```

Look for `Codex ChatGPT sign-in and synthetic structured output verified`
and a successful task state before triggering Bridgeport. Submit the
conversion ID from the PDF ingestion run (not its event ID):

```sh
conversion_id='4e544be1d0b52b63cd710162b6f3566b0d18b8fd56545cf4c990b9e674de4092'
(cd airflow && astro dev run dags unpause semantic_extraction)
(cd airflow && astro dev run dags trigger semantic_extraction \
  --conf "{\"markdown_conversion_id\":\"$conversion_id\"}")
```

`retrieve_markdown` checks the staged `.md` against the page rows and
keeps the original page markers. The DAG then runs `semantic_extract`,
`validate_extraction`, `upload_raw_extraction` and `register_extraction`.
Only the extraction ID is pushed to XCom. Follow the tasks in the
[local Airflow UI](http://localhost:8082).

```sql
select extraction_id, airflow_run_id, markdown_conversion_id, status,
       provider, model, prompt_version, schema_version, stage_path,
       input_tokens, output_tokens, cost_usd, error_code
from BOOTCAMP.STUDENT_MOMO98_DIV8.SEMANTIC_EXTRACTION_REGISTRY
order by created_at desc;

list @BOOTCAMP.STUDENT_MOMO98_DIV8.SEMANTIC_EXTRACTION_STAGE/bridgeport/;
```

Successful rows point to
`bridgeport/<conversion_id>/<prompt_version>/<schema_version>/<extraction_id>/hardware_schedule.json`.
Use only `status = 'succeeded'` for downstream processing. An earlier
pilot artifact may still appear in `LIST` with registry status
`incomplete`; it is retained for audit, not a validated result.
Use the `airflow_run_id` to download and verify a staged result against
its local snapshot:

```sh
.venv/bin/python -m semantic_extraction verify --run-id '<airflow_run_id>'
```

## Versions and retries

- The JSON sample in `eval_set/schemas/` defines the V1 Pydantic shape.
  It is a local test fixture, not model input. The model receives only
  the instructions, PDF-derived Markdown and generated JSON Schema.
  Inspect the canonical schema with
  `.venv/bin/python -m semantic_extraction export_schema`.
- The prompt is `eval_set/prompts/v1.0_hardware_set_prompt.md`. To keep
  an older prompt runnable, add a new file and map its `prompt_version`
  in `context.py`; leave the old file in place. Version schema changes
  independently in `schemas/` and select them via `schema_version`.
  Both selectors default to `1.0.0`. The registry records the prompt
  template, rendered prompt, generated schema and schedule context hashes.
  The Codex output schema constrains the set count from the Markdown
  headings and, when available, a minimum component-line count from
  visible quantity rows. Its separate hash is in `provider_settings`.
- The extraction ID is stable for a given Airflow run. Retrying validation,
  upload or registration reuses that attempt. A staged object is never
  overwritten; a replay must match its exact bytes. If an inference attempt
  failed or timed out, use a **new Airflow run** to call the model again
  after addressing the error. Retrying it in place will not call Codex twice.
- Run-local Markdown, the model response and validation snapshots stay
  in the private, Git-ignored workspace under the existing pipeline
  cache. No full response, prompt, or credentials go into Airflow logs
  or the Snowflake registry. Cost is null when Codex does not report it.
- Invalid, incomplete or structurally inconsistent responses are not
  uploaded. Coverage checks require all detected set headings, clearly
  tagged openings and item-numbered groups, plus a minimum component-line
  count per set based on clearly quantified Markdown rows. These are
  lower bounds: they do not prove field accuracy or that every child was
  captured. A complete nested response can be much larger than the input
  Markdown; even valid JSON can omit records. The DAG does not trim,
  split, repair or automatically retry the model response.

## Bridgeport pilot results

The synthetic Airflow test passed with ChatGPT sign-in and structured
output. The full document did not yet yield a usable one-call result:

| Airflow run | Registry outcome |
| --- | --- |
| `bridgeport_semantic_v1_pilot` | `failed`: returned zero sets; no stage upload |
| `bridgeport_semantic_v1_count_gate` | `incomplete`: returned all 90 set headings but only 166 component lines; the Markdown has at least 720 clearly quantified rows. The staged file is retained for audit. |
| `bridgeport_semantic_v1_child_coverage` | `failed`: Codex did not return a candidate within 2,400 seconds; no stage upload |

The timeout is a local execution limit, not a confirmed provider token
limit. There is no `succeeded` Bridgeport extraction in the registry.
