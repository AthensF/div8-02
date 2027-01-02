# Division 08 semantic evaluation

Evaluator modules and tests were selectively imported from `feature/eval-run-ai`
at `78e9902`. The historical gold-assisted `predicted_set/` folder, manifest
and reports were deliberately **not** imported. Run from the repository root
with Python 3.10 or later and Pydantic v2.

```sh
python -m pip install -r eval_run/requirements.txt
python -m unittest eval_run.test_evaluator -v
```

To reproduce the independent Bridgeport #41-60 evaluation, keep the original
`.div8/semantic` checkpoints on this machine and run:

```sh
.venv/bin/python -B -m eval_run.batch_comparison
```

This verifies four successful merged experiment artifacts and their SHA-256
hashes, builds a deterministic 20-set copy of the full gold file without
altering the original, and writes
`eval_run/bridgeport_batch_41_60/report.md`, `inputs.json` and twelve detailed
audits (four sizes x three entity-matching views). The full field audit in each
view is `eval_field_results.jsonl.gz`; decompress with
`gzip -dc <file>.gz` to inspect JSONL rows. Prediction JSON remains private
under `.div8/semantic` and is never changed or fed to a model. Detailed report
links to the private predictions are only usable in this local workspace.
The wrapper makes no LLM or Snowflake calls.

The original three-view report is now an **archived raw diagnostic**. For the
current batch-size review, run the separately versioned canonicalization and
compare **only canonical JSON** using literal/global opening matching:

```sh
.venv/bin/python -B -m eval_run.canonical_comparison
```

The current report is `eval_run/bridgeport_batch_41_60/canonical/report.md`.
Five distinct tracked canonical V1 artifacts (gold and four predictions) and
their per-group audits are in `canonical/artifacts/`. Normalization uses only
the original input bytes and the `schedule_normalization` rule, never gold
lookup for a prediction; it changes no original artifacts. The optional
`relationship_only` diagnostic on canonical data scopes opening tags by
enclosing set without using evaluator group-ID aliases. Inference tokens and
elapsed times still come from the original hashed batch run records; scoring
and canonicalization make no provider calls.

The canonical report also shows a separate **without `source.raw_text`** field
view. It excludes every value of that field, correct and incorrect, from
both numerators and denominators across every entity type while keeping
`source.page_numbers` and all other fields. Entity matching and the original
discrepancy audits remain unchanged; source text can still be used to match
component lines. Recalculated metrics with the exclusion recorded on each
row live in `eval_business_field_metrics.jsonl` beside each canonical
evaluation's unfiltered metrics. There is no LLM evaluation prompt: the
predictions were generated earlier with
`eval_set/prompts/v1.0_hardware_set_prompt.md` (version `1.0.0`).

For another prediction, supply one project directly or use a manifest with a `projects` array. Paths inside a manifest are relative to that file. Give each project or schedule a unique `project_id`. Set `pdf_page_count` when the physical page count is known. Optional project metadata accepts `prediction_run_id`, `gold_dataset_version`, `model`, `prompt_version`, `schema_version`, and `notes`.

The general CLI scores independently canonicalised prediction and gold by
default using group-reference rules `1.1.0`. It preserves the inputs and
writes both scored artifacts and transformation audits under `canonical/`
in the specified output directory. Use `--canonical-rules 1.0.0` for the
historical rules or `--raw-diagnostic` for a separate raw comparison. This
does not stage or publish predictions; historical Bridgeport report
entry points and published artifacts are unchanged.

```sh
python -m eval_run \
  --project bridgeport \
  --gold eval_set/bridgeport/v1.0_eval_bridgeport.json \
  --predicted /path/to/your/prediction.json \
  --pdf-page-count 49 \
  --output eval_run/bridgeport-rerun
```

The CLI returns 0 for a complete comparison, 1 when validation errors leave a partial comparison, and 2 for an unavailable input or a CLI error. Semantic discrepancies are recorded in the reports. Each output directory holds one run. Use a new directory to retain an earlier run.

## Input and validation

The input contract is based on `handoff.md` and `eval_set/schemas/v1.0_hardware_sets.example.json`. The Pydantic models in `schemas.py` require nullable keys to be explicit and reject unexpected keys. Opening group identifiers and types are required strings. Openings and groups may have a null dimensions object.

Relationship checks cover the enclosing set, unknown set references, source-page bounds, and child evidence coverage. Duplicate set or opening identifiers generate review warnings. Duplicate component lines are legitimate occurrences. Validation preserves JSON paths into the original inputs. Invalid entity entries that can be inventoried remain in the comparison. An unreadable document or unusable root makes that project's semantic scores unavailable. Overall scores pool the projects where both inputs could be inventoried and report partial status when appropriate.

The file reader converts the current nested format into the `Catalog` inventory in `inputs.py`. Matchers use the inventory's entities and parent relationships. A future separate-call adapter can supply the same inventory with resolved set parents and original record paths.

## Matching and normalization

- Default `--matching-mode baseline` preserves exact set IDs, opening tags, and
  group IDs, with global opening matching; incorrect set assignment appears as
  a parent field discrepancy. `--matching-mode alias` pairs printed `Item #N`
  with bare `N` within the same set while keeping global opening matching.
  `--matching-mode relationship` also matches opening tags only within the
  enclosing set. Printed group-ID spelling remains an incorrect literal field
  value in both diagnostics. Group aliases preserve leading zeroes; collisions
  on either side are reported instead of being paired. Run IDs record the
  matching mode so these views cannot overwrite each other.
- `--matching-mode relationship_only` changes **only** opening assignment
  matching; it uses literal group identifiers on the canonical JSON, as in
  the canonical report. Evaluator-side `alias`/`relationship` are preserved
  solely so the archived raw report can be reproduced; they are not the
  standardization layer.
- Components match within a paired set. Identical records pair by multiplicity. Remaining candidates are ranked by source text with pages, source text alone, product specification, then product code corroborated by description or manufacturer. Weaker evidence can break ties among stronger candidates. Only mutually unique best candidates pair. Unresolved occurrences contribute one false negative per gold occurrence and one false positive per predicted occurrence, with possible counterparts recorded for review. Unique source evidence under different set IDs can flag a possible parent mismatch while retaining the unmatched results.
- Strict mode compares exact JSON values, including numeric representation and field-array ordering. Entity collections match independently of their input order. Normalized mode cleans whitespace within descriptive and evidence lines, compares equivalent JSON numbers, and sorts hardware set reference arrays while retaining duplicates. Identifier spelling and order-sensitive arrays such as leaf widths stay exact.
- For a custom normalized profile, pass `--normalization-config` with a JSON object. Supported settings are `collapse_whitespace`, `numeric_equivalence`, `unordered_set_refs`, `casefold_fields`, and `convert_dimension_units`. Case folding defaults to an empty field list and is limited to descriptive text. Unit conversion is off by default. With conversion enabled, recognized explicit units convert dimension values to decimal strings in millimeters. Unknown or incompatible units can yield an ambiguous comparison.

## Metrics and outputs

Entity precision, recall, and F1 use one-to-one matches. Micro metrics pool counts. Project macro gives each eligible project equal weight. Entity macro gives each eligible entity type equal weight. Field accuracy uses comparable matched cases and counts incorrect, missing, and unexpectedly populated values against accuracy. Matched coverage measures how many populated gold fields have a populated prediction on matched entities. End-to-end field recall counts correct values over populated gold fields, including those on unmatched entities. Metrics with no denominator are null. Count percentage difference is the absolute change divided by the absolute gold count, expressed as a percentage.

Component quantity reconciliation sums documented line quantities within a shared, explicitly declared quantity basis and unit. Total hardware takeoff, including multiplying quantities by opening counts, is outside the evaluation. Line quantity fields are still compared when quantity totals are unavailable.

| File | Contents |
| --- | --- |
| `eval_runs.json` | One run record with versions, input hashes, metadata, and structural findings |
| `eval_metrics.jsonl` | Entity, field, and quantity metrics with counts and denominators |
| `eval_entity_results.jsonl` | Matched and unmatched entities, JSON Pointer paths, parent IDs, and match evidence |
| `eval_field_results.jsonl` | Original and normalized values, presence states, comparison outcomes, and reasons |
| `report.md` | Human-readable results and review examples |

The run ID is a stable fingerprint of the input hashes, metadata, schema and evaluator versions, page-count options, comparison profile, and non-baseline
matching mode. The timestamp records when the files were generated. The
independent comparison is not the historical gold-assisted fixture.
