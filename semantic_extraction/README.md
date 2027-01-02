# Semantic extraction

## Structural discovery and batching

Run `python -m semantic_extraction.discovery "/path/to/schedule.pdf"` for a
local JSON preview of proposed set headings, source byte spans and review
flags. It needs no project registry, credentials, gold or provider. Quantity
row candidates are layout evidence, not exact line counts; `READY` means no
ambiguity was detected by these heuristics, not that the PDF was fully
verified. The same checks run after conversion in `div8_bridgeport_markdown`
and block upload on ambiguity. The landing DAG ID is retained for compatibility.

Add `--output /path/to/new-directory` to save `original.md`, `derived.md`
and `discovery.json`, plus `review.md` and `batches.json` (empty on a hold).
The `integrity` audit records input/output SHA-256s
and before/after text at zero-based, half-open original UTF-8 byte ranges;
set spans refer to the **derived** bytes. Use a fresh directory for each run.

Online snapshots live under `.div8/integrity/<conversion>/<discovery>-<rules>-<cleanup>-v<min_words_vertical>/`
on the shared worker filesystem. Keep this folder and the inbox PDF available.
`semantic_extraction_batched` verifies the landed original against the snapshot,
replays edits and checks spans before constructing any provider request. Only
an explicitly submitted extraction run calls the provider. Document mode
defaults to 20 complete sets in source order. Experiment mode on new arrivals
requires `batch_size` and a two-string inclusive `window` such as
`["05","05A"]` in addition to `markdown_conversion_id` and `mode`.
An existing Bridgeport conversion retains its original fixed-window runner.
The legacy single-call DAG is not the entry point for new conversions.

Before final segmentation the local check repairs split headings
corroborated by the same PDF page's native text. It requires a unique
heading and a matching adjacent "Provide each ... with the following:"
instruction, accounting for fragments across columns and line breaks.
With preceding notes, it also checks the note bodies against the text
immediately preceding the heading. Comparison ignores whitespace, not
digits, case or punctuation. Unsupported layouts stay flagged, not guessed.
Discovery runs again on changed bytes and must retain the same ordered
heading/page inventory. This is not OCR or a general table corrector.

Native table recovery probes non-table lines with at least three apparent
quantity/description starts on the set heading page. Existing structured
rows are not rewritten. PyMuPDF uses `strategy="text"`, `use_layout=False`
and `DIV8_MIN_WORDS_VERTICAL` (default `10`, positive integer). Set the same
value for arrival and extraction workers. Regenerate the integrity snapshot
from the original conversion when changing this setting or the rules version.
`discovery.json` records the detector options, library version and per-set
KEEP, RECOVER or REVIEW outcome. Recovery requires a single five-column
grid within the set and page, preserving tokens in order or with the last
two columns detached together. REVIEW holds the document for inspection.

`COMPONENT_HEADERS` in `markdown_integrity.py` maps heading family and
column count to optional generated labels. Only the `Set #` format opts in:
four cells combine quantity and description; five separate them. Require two
or more rows matching the printed finish and manufacturer legends, with no
unknown nonempty manufacturer cells. Preserve source headers. If a four-cell
table starts with `Doors:` or `Set #...<br>Doors:` and three empty cells,
restore the set and opening as separate lines only when the native page
confirms the unique heading and adjacent opening, and the component rows pass
the same header checks. `integrity.edits[].annotation` identifies
generated headers, not PDF evidence. Bump the rules version when changing
the mapping. Neither `Hardware Group No.` nor `Heading #` adds labels.

After structural repair, a separate presentation-cleanup stage produces the
extraction input. It removes Unicode private-use glyphs only when the same
glyphs are independently present in the PDF text layer. These characters have
no portable text meaning; embedded fonts can render them as catalog-link or
electrification icons. The cleanup audit records every occurrence with page,
font, colour, position and the horizontally reconstructed component row, but
does not interpret the symbol or infer a new hardware field. Empty table-cell
fragments created solely by removed glyphs are dropped. PDF page-count
differences are warnings in `presentation.json`; extra or unexpected glyphs
are not removed. The original PDF, original Markdown and structurally derived
Markdown remain unchanged. Extraction batches use `extraction-ready.md` and
`extraction-discovery.json`, never this presentation output for relational
reconstruction.

The first HFH trial was `NEEDS_REVIEW`: 177 Markdown spans proposed across a
197-page PDF, against 190 explicit group headings in a separate PDF text-layer
scan. Four proposed sets had supplier-only rows with no numeric quantity.
The document also includes a separate door-to-set index. Discovery now reports
missing text-layer headings rather than relying on the Markdown inventory
alone. The v5 preview proposed 190 spans and flagged the three headings
recovered from split Markdown cells (075, 099 and 192, physical pp. 55, 76
and 141). These mixed table rows motivated the integrity check.
Supplier-only evidence does not supply a
quantity: four HFH sets (027, 197, 240 and 241) have that evidence but
no numeric row candidates. The door-to-set index is not a component schedule;
using it to link individual door tags deserves separate validation. No HFH
project rule or expected count is used by the parser.

## Batched strategy (experimental)

The original `semantic_extraction` DAG remains the one-call baseline. The
separately triggered `semantic_extraction_batched` DAG maps one Codex
structured-output call per complete hardware-set batch. It retains the same
versioned prompt, strict V1 Pydantic model, ChatGPT-only authentication and
final nested `hardware_schedule.json` contract. It runs only one mapped
inference at a time, without automatic inference retries.

Run `dbt run-operation create_semantic_landing --project-dir dbt --profiles-dir dbt`
after loading `airflow/.env` to add the metadata-only
`SEMANTIC_EXTRACTION_BATCH_REGISTRY` (and leave existing landing objects in
place). The Airflow worker needs persistent access to this repo's private
`.div8/semantic` checkpoint directory. If that directory is lost, batch
recovery is not possible.

The initial controlled comparison used four experiment runs over the same
complete sets #41-60, one each with `batch_size` 2, 5, 10 and 20.
The DAG returns a separate run ID for each. It completed 17 Codex calls,
plus one usage-limit attempt that returned no usage data; a subsequent batch
was blocked before inference. **Experiments cannot upload or register a document artifact.**
The run configuration still requires an explicit batch size.

```sh
conversion_id='4e544be1d0b52b63cd710162b6f3566b0d18b8fd56545cf4c990b9e674de4092'
(cd airflow && astro dev run dags unpause semantic_extraction_batched)
size=2  # Repeat with 5, 10, and 20 after each previous run finishes.
(cd airflow && astro dev run dags trigger semantic_extraction_batched \
  --conf "{\"markdown_conversion_id\":\"$conversion_id\",\"mode\":\"experiment\",\"batch_size\":$size}")
```

The DAG verifies the staged Markdown against the page rows, builds an immutable
manifest, writes a separate prompt/schema/JSON checkpoint for each batch,
validates each batch, and merges in source order. Its local report includes
actual token usage when Codex reports it, output bytes, elapsed seconds,
expected source-derived lower bounds, observed entity counts and failure
codes. A lower bound is not proof of field-level correctness.

```sh
.venv/bin/python -m semantic_extraction batch_report --run-id '<airflow_run_id>'
.venv/bin/python -m semantic_extraction batch_report \
  --compare-run-ids '<two-set-run>' '<five-set-run>' '<ten-set-run>' '<twenty-set-run>'
```

The comparison writes `.div8/semantic/batch_comparison.json`. Missing
measurements are `null`, not zero. An interrupted or invalid inference cannot
be cleared to invoke Codex again in the same attempt. To recover, trigger a
**new** run with exactly the same conversion, versions, mode, batch size and
provider settings, adding `"resume_from_run_id":"<previous_run_id>"`. Hash
checked, independently revalidated successful batches are reused; unfinished
batches receive new invocations. A saved candidate rejected by a validator
bug can instead be revalidated without another model call in the new run;
its original validation error remains in `initial_validation_error`. Local
artifacts are never model input.

### Completed comparison (2026-12-29)

The schedule excerpt is #41-60 (physical pages 23-36). These are source
lower-bound counts, not gold scores: 20 sets, 200 explicit opening tags,
20 item groups, and 152 clearly identifiable component lines, including
the page 31 threshold. The first two-set manifest incorrectly counted a
dimension line as a component, reporting 153; this was corrected before
the validation-only recovery and the five-set run.

| Sets per batch | Successful calls | Provider input / output tokens | Raw JSON bytes | Provider seconds | Airflow wall seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2 | 10 / 10 (after validation-only recovery) | 132,654 / 46,913 | 150,047 | 965.287 | 1,091.388 + 115.552 recovery |
| 5 | 4 / 4 (after allowance reset and recovery) | 59,834 / 46,906 | 150,243 | 958.941 | 301.445 + 786.549 recovery |
| 10 | 2 / 2 | 35,569 / 48,294 | 155,762 | 973.148 | 1,024.839 |
| 20 | 1 / 1 | 23,425 / 48,249 | 155,520 | 968.704 | 1,007.728 |

Every completed merge contains **20 sets, 201 openings, 20 opening groups,
and 152 component lines**. Merged JSON sizes are 149,877 (2), 150,187 (5),
155,744 (10), and 155,502 (20) bytes. The slowest single model call took
287.454 (2), 422.283 (5), 744.899 (10), and 968.704 (20) seconds.
All four runs cite #55 on pages 30-31 and include the `483 Threshold` /
`CT-65 x 38"` line on page 31; #59-60 retain their page continuations.
The extra opening and differing field values still need independent
evaluation; matching source-derived lower bounds does **not** demonstrate
semantic correctness or repeatability. Cost was not reported by Codex.

The original two-set run's three rejected candidates were preserved. A new
run reused and revalidated all ten without invoking Codex again. The first
five-set run completed two batches, then hit `codex_usage_limit` on batch
three; it blocked batch four without inference. After allowance reset, a new
run reused the two successful checkpoints and invoked Codex only for the two
missing batches. No experiment uploaded any artifact to Snowflake or wrote
to the document extraction registry. Read all first-attempt failures and
the recovery outcomes in the local comparison:

```sh
.venv/bin/python -m semantic_extraction batch_report \
  --compare-run-ids bridgeport_batch_2_20261229 bridgeport_batch_5_20261229 \
    bridgeport_batch_10_20261229 bridgeport_batch_20_20261229 \
  --recovery-run-id bridgeport_batch_2_revalidate_20261229 \
  --recovery-run-id bridgeport_batch_5_resume_20261229
```

**Decision for the full-document run: 20 complete sets per batch.** The
subsequent [canonical evaluation](../eval_run/bridgeport_batch_41_60/canonical/report.md)
(`report.md` SHA-256
`5cea327d13757966e352b9877b8ebcb4bf1912c03f223c547feb818d9849dd1a`)
found 98.5% strict field accuracy excluding `source.raw_text` for size 20,
versus 97.9% at size 10, 80.7% at size 5 and 77.0% at size 2. Entity
coverage was complete except for one size-2 opening tag; the size-20 pilot
used the fewest input tokens and succeeded on its first call. These are
one-run observations, not a reliability estimate. A failed 20-set call
would require a larger retry, so checkpoint and recovery controls remain
important. The user approved 20 for the 90-set run and retrospective eval.
Document mode resolves omitted `batch_size` to 20 under policy
`bridgeport-document-v1`, while an explicit positive size overrides it;
experiment mode still requires an explicit size. The resolved size and
policy are frozen in the document manifest. The approved run supplies
`"batch_size":20` explicitly for auditability.

After verified publication, reproduce the retrospective quality report
without another model call:

```sh
.venv/bin/python -B -m eval_run.full_document '<published_document_run_id>'
```

The evaluator verifies the successful registry row and staged bytes against
the immutable raw document hash. It derives separately hashed full-90
canonical gold and prediction artifacts under the same versioned rule and
scores literal/global and separately set-scoped opening matching. The report
keeps both original field metrics and the view excluding `source.raw_text`.
Every remaining strict field discrepancy appears in
`baseline/field_discrepancies.md` with separately cited **physical PDF pages**
for gold and prediction, plus line links into readable canonical copies;
`business_field_discrepancies.md` omits only `source.raw_text`. JSONL retains
both JSON pointers and page arrays. Extraction prompts never contain gold or
evaluation data.

Publish the canonical prediction separately after the same raw document has
been verified. It is staged under the raw document's
`canonical/<rules_version>/<canonical_sha256>/` directory together with a
deterministic `lineage.json` naming the raw parent, hashes, versions, model,
run, and normalization audit; `eval_run/bridgeport_full_90/canonical_publish.json`
is the local verified receipt:

```sh
.venv/bin/python -B -m eval_run.canonical_publish '<published_document_run_id>'
```

Once a size is selected, use `"mode":"document"` with that size for the
full 90-set schedule. Only a completely validated document is uploaded to
the existing immutable `SEMANTIC_EXTRACTION_STAGE` path and registered as
successful in `SEMANTIC_EXTRACTION_REGISTRY`:

```sh
.venv/bin/python -m semantic_extraction batch_verify --run-id '<document_run_id>'
```

Batch-level metadata can be inspected without downloading raw JSON:

```sql
select airflow_run_id, mode, batch_size, batch_ordinal, first_set_ref,
       last_set_ref, status, error_code, input_tokens, output_tokens,
       initial_validation_error, raw_json_bytes, validated_json_bytes,
       elapsed_seconds, reused_from
from BOOTCAMP.STUDENT_MOMO98_DIV8.SEMANTIC_EXTRACTION_BATCH_REGISTRY
order by airflow_run_id, batch_ordinal;
```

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

Load the existing Snowflake settings and bootstrap the stage and the two
metadata registries once. Do not paste credentials into a profile or a run
payload.

```sh
set -a
source airflow/.env
set +a
.venv/bin/python -m semantic_extraction check_landing
dbt run-operation create_semantic_landing --project-dir dbt --profiles-dir dbt
.venv/bin/python -m semantic_extraction check_landing --require-objects
```

The bootstrap creates an internal stage and metadata-only registries in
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
