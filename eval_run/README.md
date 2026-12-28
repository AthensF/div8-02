# Division 08 semantic evaluation

Run from the repository root with Python 3.10 or later and Pydantic v2.

```sh
python -m pip install -r eval_run/requirements.txt
python -m eval_run --manifest eval_run/bridgeport_manifest.json --output eval_run
python -m unittest eval_run.test_evaluator -v
```

For another prediction, supply one project directly or use a manifest with a `projects` array. Paths inside a manifest are relative to that file. Give each project or schedule a unique `project_id`. Set `pdf_page_count` when the physical page count is known. Optional project metadata accepts `prediction_run_id`, `gold_dataset_version`, `model`, `prompt_version`, `schema_version`, and `notes`.

```sh
python -m eval_run \
  --project bridgeport \
  --gold eval_set/bridgeport/v1.0_eval_bridgeport.json \
  --predicted predicted_set/v1.0_bridgeport-1.json \
  --pdf-page-count 49 \
  --output eval_run/bridgeport-rerun
```

The CLI returns 0 for a complete comparison, 1 when validation errors leave a partial comparison, and 2 for an unavailable input or a CLI error. Semantic discrepancies are recorded in the reports. Each output directory holds one run. Use a new directory to retain an earlier run.

## Input and validation

The input contract is based on `handoff.md` and `eval_set/schemas/v1.0_hardware_sets.example.json`. The Pydantic models in `schemas.py` require nullable keys to be explicit and reject unexpected keys. Opening group identifiers and types are required strings. Openings and groups may have a null dimensions object.

Relationship checks cover the enclosing set, unknown set references, source-page bounds, and child evidence coverage. Duplicate set or opening identifiers generate review warnings. Duplicate component lines are legitimate occurrences. Validation preserves JSON paths into the original inputs. Invalid entity entries that can be inventoried remain in the comparison. An unreadable document or unusable root makes that project's semantic scores unavailable. Overall scores pool the projects where both inputs could be inventoried and report partial status when appropriate.

The file reader converts the current nested format into the `Catalog` inventory in `inputs.py`. Matchers use the inventory's entities and parent relationships. A future separate-call adapter can supply the same inventory with resolved set parents and original record paths.

## Matching and normalization

- Set IDs, opening tags, and opening-group item references remain exact. Tagged openings and groups can match across sets, so incorrect assignments are visible as field discrepancies. Duplicate identifiers pair identical occurrences first and retain unresolved candidates.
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

The run ID is a stable fingerprint of the input hashes, metadata, schema and evaluator versions, page-count options, and comparison profile. The timestamp records when the files were generated. The Bridgeport manifest records the prediction's gold-assisted provenance.
