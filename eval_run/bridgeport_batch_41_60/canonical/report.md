# Bridgeport #41-60: canonical-artifact batch evaluation

This is the **current A report for review**. The [earlier raw three-view report](../report.md) is retained as a historical archive; its raw scores are not used to rank batch sizes. All four genuine saved model outputs and the scoped gold reference were separately normalized with the **same** V1 rule before scoring. Original input JSON bytes remain unchanged.

Rules version `1.0.0` transforms only supported printed opening-group IDs (`Item #150` to `150`, including existing case/whitespace variants). Leading zeros survive; unsupported values are flagged rather than repaired. Every candidate and changed value is recorded in a JSON-Pointer-level audit. No normalization collision was found.

Gold inventory: 20 sets, 201 openings, 20 groups, 152 component lines (#41-60, pages 23-36). Scores use one prediction per size: they are not a reliability distribution. Full gold SHA-256 `40ddb40038f84422399938540229124406a8b43133a33d17e5a45b5bc30f6d71`; [inputs and derived hashes](inputs.json).

No LLM judge or evaluation prompt is used: scoring is deterministic Python. The saved predictions were generated earlier with the [extraction prompt](../../../eval_set/prompts/v1.0_hardware_set_prompt.md) (version `1.0.0`, template SHA-256 `8938412963a5d83eb8cf6967d59defba44e23ce505e073ed4a103e2eb3038a90`); gold and evaluation artifacts were not supplied to that prompt.

## Entity and field quality

All four sizes use **literal group-ID and global opening-tag matching on canonical JSON**. The separate `relationship_only` view changes only opening matching to require the same enclosing set. Strict/normalized below refer to **field-comparison profiles**, not data transformation. Group aliases are standardized upstream; the evaluator does not need alias matching for this report.

| Size | Matching | Sets F1 | Openings F1 | Groups F1 | Lines F1 | Strict field accuracy | Strict E2E recall | Normalized field accuracy |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2 | baseline | 100.0% | 99.5% | 100.0% | 100.0% | 70.5% | 70.6% | 70.5% |
| 2 | relationship_only | 100.0% | 99.5% | 100.0% | 100.0% | 70.5% | 70.6% | 70.5% |
| 5 | baseline | 100.0% | 100.0% | 100.0% | 100.0% | 73.9% | 74.6% | 73.9% |
| 5 | relationship_only | 100.0% | 100.0% | 100.0% | 100.0% | 73.9% | 74.6% | 73.9% |
| 10 | baseline | 100.0% | 100.0% | 100.0% | 100.0% | 89.6% | 90.2% | 89.6% |
| 10 | relationship_only | 100.0% | 100.0% | 100.0% | 100.0% | 89.6% | 90.2% | 89.6% |
| 20 | baseline | 100.0% | 100.0% | 100.0% | 100.0% | 90.1% | 90.6% | 90.1% |
| 20 | relationship_only | 100.0% | 100.0% | 100.0% | 100.0% | 90.1% | 90.6% | 90.1% |

The two field profiles below score the same canonical JSON with the same baseline entity matcher; only field-value comparison differs.

| Size | Field profile | Matched accuracy | Matched coverage | End-to-end recall |
| --- | --- | --- | --- | --- |
| 2 | strict | 70.5% | 85.2% | 70.6% |
| 2 | normalized | 70.5% | 85.2% | 70.6% |
| 5 | strict | 73.9% | 89.9% | 74.6% |
| 5 | normalized | 73.9% | 89.9% | 74.6% |
| 10 | strict | 89.6% | 100.0% | 90.2% |
| 10 | normalized | 89.6% | 100.0% | 90.2% |
| 20 | strict | 90.1% | 100.0% | 90.6% |
| 20 | normalized | 90.1% | 100.0% | 90.6% |

## Field quality excluding source.raw_text

This supplemental view excludes **every** `source.raw_text` field, correct or incorrect, from both numerators and denominators across hardware sets, openings, opening groups and component lines. It keeps `source.page_numbers`, all other business fields, the same canonical inputs, and the same entity matches. Source text remains available in the unfiltered audit and may still be used as evidence when pairing component lines; this filter changes scoring only, not matching. The denominators make that distinction auditable.

| Size | Matching | Field profile | All-field accuracy | Without raw text accuracy (correct / compared) | Without raw text coverage | Without raw text E2E recall (correct / gold populated) |
| --- | --- | --- | --- | --- | --- | --- |
| 2 | baseline | strict | 70.5% | 77.0% (3259 / 4233) | 83.8% | 77.2% (3259 / 4223) |
| 2 | baseline | normalized | 70.5% | 77.0% (3259 / 4233) | 83.8% | 77.2% (3259 / 4223) |
| 2 | relationship_only | strict | 70.5% | 77.0% (3259 / 4233) | 83.8% | 77.2% (3259 / 4223) |
| 2 | relationship_only | normalized | 70.5% | 77.0% (3259 / 4233) | 83.8% | 77.2% (3259 / 4223) |
| 5 | baseline | strict | 73.9% | 80.7% (3444 / 4267) | 89.0% | 81.6% (3444 / 4223) |
| 5 | baseline | normalized | 73.9% | 80.7% (3444 / 4267) | 89.0% | 81.6% (3444 / 4223) |
| 5 | relationship_only | strict | 73.9% | 80.7% (3444 / 4267) | 89.0% | 81.6% (3444 / 4223) |
| 5 | relationship_only | normalized | 73.9% | 80.7% (3444 / 4267) | 89.0% | 81.6% (3444 / 4223) |
| 10 | baseline | strict | 89.6% | 97.9% (4162 / 4250) | 100.0% | 98.6% (4162 / 4223) |
| 10 | baseline | normalized | 89.6% | 97.9% (4162 / 4250) | 100.0% | 98.6% (4162 / 4223) |
| 10 | relationship_only | strict | 89.6% | 97.9% (4162 / 4250) | 100.0% | 98.6% (4162 / 4223) |
| 10 | relationship_only | normalized | 89.6% | 97.9% (4162 / 4250) | 100.0% | 98.6% (4162 / 4223) |
| 20 | baseline | strict | 90.1% | 98.5% (4180 / 4245) | 100.0% | 99.0% (4180 / 4223) |
| 20 | baseline | normalized | 90.1% | 98.5% (4180 / 4245) | 100.0% | 99.0% (4180 / 4223) |
| 20 | relationship_only | strict | 90.1% | 98.5% (4180 / 4245) | 100.0% | 99.0% (4180 / 4223) |
| 20 | relationship_only | normalized | 90.1% | 98.5% (4180 / 4245) | 100.0% | 99.0% (4180 / 4223) |

### Without raw text, by entity type (baseline, strict)

| Size | Entity | Matched accuracy | End-to-end recall |
| --- | --- | --- | --- |
| 2 | hardware_set | 95.2% | 96.4% |
| 2 | opening | 65.4% | 65.1% |
| 2 | opening_group | 82.9% | 82.9% |
| 2 | component_line | 98.1% | 99.8% |
| 5 | hardware_set | 95.3% | 97.6% |
| 5 | opening | 70.6% | 71.1% |
| 5 | opening_group | 92.9% | 92.9% |
| 5 | component_line | 98.0% | 99.8% |
| 10 | hardware_set | 97.6% | 97.6% |
| 10 | opening | 98.4% | 98.6% |
| 10 | opening_group | 92.9% | 92.9% |
| 10 | component_line | 98.0% | 99.8% |
| 20 | hardware_set | 97.6% | 97.6% |
| 20 | opening | 99.3% | 99.3% |
| 20 | opening_group | 92.9% | 92.9% |
| 20 | component_line | 98.0% | 99.8% |

## Opening detection and assignment

Detection F1 ignores enclosing set; assignment accuracy counts unique detected tags assigned to their correct set. End-to-end assigned recall uses all gold tags. The relationship view's opening F1 penalizes an otherwise detected tag placed in the wrong set.

| Size | Gold / predicted | Tag detection F1 | Correct / assessed assignments | Assignment accuracy | End-to-end assigned recall | Missing / extra tags |
| --- | --- | --- | --- | --- | --- | --- |
| 2 | 201 / 201 | 99.5% | 200 / 200 | 100.0% | 99.5% | ['P647.'] / ['P647'] |
| 5 | 201 / 201 | 100.0% | 201 / 201 | 100.0% | 100.0% | [] / [] |
| 10 | 201 / 201 | 100.0% | 201 / 201 | 100.0% | 100.0% | [] / [] |
| 20 | 201 / 201 | 100.0% | 201 / 201 | 100.0% | 100.0% | [] / [] |

## Critical fields (strict comparisons of canonical values)

| Size | Entity | Field | Matched accuracy | E2E recall |
| --- | --- | --- | --- | --- |
| 2 | opening | opening_tag | 100.0% | 99.5% |
| 2 | opening | parent_hardware_set_ref | 100.0% | 99.5% |
| 2 | opening | hardware_set_refs | 100.0% | 99.5% |
| 2 | opening | handing | 100.0% | 99.5% |
| 2 | opening | dimensions.width | 59.1% | 58.7% |
| 2 | opening | dimensions.height | 43.5% | 43.3% |
| 2 | opening | door_material | 26.0% | 25.9% |
| 2 | opening | frame_material | 26.0% | 25.9% |
| 2 | opening_group | item_ref | 100.0% | 100.0% |
| 2 | opening_group | quantity | 100.0% | 100.0% |
| 2 | component_line | quantity | 100.0% | 100.0% |
| 2 | component_line | product_code | 99.3% | 99.3% |
| 2 | component_line | product_specification | 100.0% | 100.0% |
| 2 | component_line | finish | 100.0% | 100.0% |
| 2 | component_line | source.page_numbers | 100.0% | 100.0% |
| 5 | opening | opening_tag | 100.0% | 100.0% |
| 5 | opening | parent_hardware_set_ref | 100.0% | 100.0% |
| 5 | opening | hardware_set_refs | 100.0% | 100.0% |
| 5 | opening | handing | 100.0% | 100.0% |
| 5 | opening | dimensions.width | 58.0% | 58.0% |
| 5 | opening | dimensions.height | 42.3% | 42.3% |
| 5 | opening | door_material | 32.3% | 32.3% |
| 5 | opening | frame_material | 32.3% | 32.3% |
| 5 | opening_group | item_ref | 100.0% | 100.0% |
| 5 | opening_group | quantity | 100.0% | 100.0% |
| 5 | component_line | quantity | 100.0% | 100.0% |
| 5 | component_line | product_code | 99.3% | 99.3% |
| 5 | component_line | product_specification | 100.0% | 100.0% |
| 5 | component_line | finish | 100.0% | 100.0% |
| 5 | component_line | source.page_numbers | 100.0% | 100.0% |
| 10 | opening | opening_tag | 100.0% | 100.0% |
| 10 | opening | parent_hardware_set_ref | 100.0% | 100.0% |
| 10 | opening | hardware_set_refs | 100.0% | 100.0% |
| 10 | opening | handing | 100.0% | 100.0% |
| 10 | opening | dimensions.width | 100.0% | 100.0% |
| 10 | opening | dimensions.height | 100.0% | 100.0% |
| 10 | opening | door_material | 100.0% | 100.0% |
| 10 | opening | frame_material | 100.0% | 100.0% |
| 10 | opening_group | item_ref | 100.0% | 100.0% |
| 10 | opening_group | quantity | 100.0% | 100.0% |
| 10 | component_line | quantity | 100.0% | 100.0% |
| 10 | component_line | product_code | 99.3% | 99.3% |
| 10 | component_line | product_specification | 100.0% | 100.0% |
| 10 | component_line | finish | 100.0% | 100.0% |
| 10 | component_line | source.page_numbers | 100.0% | 100.0% |
| 20 | opening | opening_tag | 100.0% | 100.0% |
| 20 | opening | parent_hardware_set_ref | 100.0% | 100.0% |
| 20 | opening | hardware_set_refs | 100.0% | 100.0% |
| 20 | opening | handing | 100.0% | 100.0% |
| 20 | opening | dimensions.width | 100.0% | 100.0% |
| 20 | opening | dimensions.height | 100.0% | 100.0% |
| 20 | opening | door_material | 100.0% | 100.0% |
| 20 | opening | frame_material | 100.0% | 100.0% |
| 20 | opening_group | item_ref | 100.0% | 100.0% |
| 20 | opening_group | quantity | 100.0% | 100.0% |
| 20 | component_line | quantity | 100.0% | 100.0% |
| 20 | component_line | product_code | 99.3% | 99.3% |
| 20 | component_line | product_specification | 100.0% | 100.0% |
| 20 | component_line | finish | 100.0% | 100.0% |
| 20 | component_line | source.page_numbers | 100.0% | 100.0% |

## Normalization audit

| Artifact | Source SHA-256 | Canonical SHA-256 | Changed | Already | Unrecognized | Audit |
| --- | --- | --- | --- | --- | --- | --- |
| gold_scoped | 378ff85377a441df55767331032c40e241abc34564aeaf1d11d5f0c30397a623 | 76f0444ef9867edeab1b517ed47470a0f0bf8f3c9c9eccb37ea1dd0f55c12da7 | 0 | 20 | 0 | [changes](artifacts/gold_scoped.audit.json) |
| pred_2 | 888dd81493b5396571a8e0b30773ff5d50ad04d82da79fc63b71822279e8634f | e5861126b5853612738515697c8ecf86114c43f57573be96b5c8459dc50751a4 | 20 | 0 | 0 | [changes](artifacts/pred_2.audit.json) |
| pred_5 | be8ccd3086276651adb59a9a1db688e27875340333507f153a732e2a45f44f59 | a8ade9332b8924aa46f348ad7a6d0a8daa1db206b512ba8394671ea030d6a723 | 20 | 0 | 0 | [changes](artifacts/pred_5.audit.json) |
| pred_10 | fa3038a54300448321cc82d94675d83be0916815d4f787dec85b444400a58764 | 4d0c84f201f4d53da8f11dfe3c56b1cefe2057b2a0d4b738c2345e2aee73db42 | 20 | 0 | 0 | [changes](artifacts/pred_10.audit.json) |
| pred_20 | cde8ea18736f350ba663d86cd3250d5db4fe349379d1d28a60e49eeb522c0ae1 | cde8ea18736f350ba663d86cd3250d5db4fe349379d1d28a60e49eeb522c0ae1 | 0 | 20 | 0 | [changes](artifacts/pred_20.audit.json) |

Canonical copies are separately identified, tracked V1 JSON. A second pass produces the same bytes and no new changes. Gold and predictions are processed independently: no gold lookup is performed while normalizing a prediction. Collision errors would block the canonical artifact and the report.

## Tokens, processing time and recovery

| Size | New calls | Input | Cached input | Output | Reasoning output | Raw JSON bytes | Validated JSON bytes | Provider seconds | Slowest seconds | Airflow wall seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2 | 10 | 132654 | 19968 | 46913 | 0 | 150047 | 150057 | 965.287 | 287.454 | 1091.388 + 115.552 |
| 5 | 4 | 59834 | 0 | 46906 | 0 | 150243 | 150247 | 958.941 | 422.283 | 301.445 + 786.549 |
| 10 | 2 | 35569 | 0 | 48294 | 52 | 155762 | 155764 | 973.148 | 744.899 | 1024.839 |
| 20 | 1 | 23425 | 0 | 48249 | 58 | 155520 | 155502 | 968.704 | 968.704 | 1007.728 |

Usage/time are from the **original inference runs**, not extra normalization or evaluation calls. Reused batches are not double-counted. The size-2 first attempt required validation-only recovery; the size-5 first attempt hit a provider quota limit and resumed only missing work. These single runs do not establish repeatability; unreported cost remains unknown.

### Original first-attempt failures

- 2 sets: #53-54 `extraction_coverage_mismatch:opening_groups`, #55-56 `extraction_coverage_mismatch:opening_groups`, #59-60 `extraction_coverage_mismatch:component_lines,standalone_components`
- 5 sets: #51-55 `codex_usage_limit`, #56-60 `provider_shared_failure_blocked`
- 10 sets: none
- 20 sets: none

## Source-evidence spot checks

These are the model's cited pages and identifiers, not independently scored field accuracy. [inputs.json](inputs.json) maps each scoped gold set path to its path in the unchanged full gold JSON; child JSON Pointers retain the same suffix.

| Size | Set #42 tag / pages | Set #54 groups / #150 pages | Set #55 pages | Page-31 threshold | Set #59 pages | Set #60 pages |
| --- | --- | --- | --- | --- | --- | --- |
| 2 | 137 / [24] | 6 / [[29]] | [30, 31] | True | [33, 34] | [35, 36] |
| 5 | 137 / [24] | 6 / [[29]] | [30, 31] | True | [33, 34] | [35, 36] |
| 10 | 137 / [24] | 6 / [[29]] | [30, 31] | True | [33, 34] | [35, 36] |
| 20 | 137 / [24] | 6 / [[29]] | [30, 31] | True | [33, 34] | [35, 36] |


## Reviewer notes

### 2 sets

Most frequent nonmatching fields: [(('opening', 'source.raw_text', 'incorrect'), 200), (('component_line', 'source.raw_text', 'incorrect'), 152), (('opening', 'dimensions.height', 'missing_from_prediction'), 114), (('opening', 'dimensions.thickness', 'missing_from_prediction'), 114), (('opening', 'dimensions.raw_text', 'missing_from_prediction'), 114), (('opening', 'door_material', 'missing_from_prediction'), 114), (('opening', 'frame_material', 'missing_from_prediction'), 114), (('opening', 'source.page_numbers', 'incorrect'), 89)].
Sets with most discrepancies: [('59', 487), ('60', 476), ('55', 140), ('53', 42), ('54', 29), ('56', 27)].
- [Canonical baseline audit](2/baseline/report.md)
- [Separate relationship audit](2/relationship_only/report.md)

### 5 sets

Most frequent nonmatching fields: [(('opening', 'source.raw_text', 'incorrect'), 201), (('component_line', 'source.raw_text', 'incorrect'), 152), (('opening', 'door_material', 'incorrect'), 136), (('opening', 'frame_material', 'incorrect'), 136), (('opening', 'dimensions.height', 'missing_from_prediction'), 116), (('opening', 'dimensions.thickness', 'missing_from_prediction'), 116), (('opening', 'dimensions.raw_text', 'missing_from_prediction'), 116), (('opening', 'dimensions.width', 'missing_from_prediction'), 58)].
Sets with most discrepancies: [('60', 422), ('59', 421), ('55', 62), ('57', 52), ('56', 32), ('58', 32)].
- [Canonical baseline audit](5/baseline/report.md)
- [Separate relationship audit](5/relationship_only/report.md)

### 10 sets

Most frequent nonmatching fields: [(('opening', 'source.raw_text', 'incorrect'), 201), (('component_line', 'source.raw_text', 'incorrect'), 152), (('component_line', 'size', 'unexpectedly_populated'), 22), (('hardware_set', 'source.raw_text', 'incorrect'), 20), (('opening_group', 'group_type', 'incorrect'), 20), (('opening_group', 'source.raw_text', 'incorrect'), 20), (('opening', 'description', 'incorrect'), 18), (('opening', 'source.page_numbers', 'incorrect'), 18)].
Sets with most discrepancies: [('59', 90), ('60', 73), ('55', 62), ('53', 28), ('54', 27), ('57', 22)].
- [Canonical baseline audit](10/baseline/report.md)
- [Separate relationship audit](10/relationship_only/report.md)

### 20 sets

Most frequent nonmatching fields: [(('opening', 'source.raw_text', 'incorrect'), 201), (('component_line', 'source.raw_text', 'incorrect'), 152), (('component_line', 'size', 'unexpectedly_populated'), 22), (('hardware_set', 'source.raw_text', 'incorrect'), 20), (('opening_group', 'group_type', 'incorrect'), 20), (('opening_group', 'source.raw_text', 'incorrect'), 20), (('opening', 'description', 'incorrect'), 18), (('hardware_set', 'notes', 'missing_from_prediction'), 2)].
Sets with most discrepancies: [('60', 73), ('59', 72), ('55', 62), ('53', 28), ('54', 27), ('57', 22)].
- [Canonical baseline audit](20/baseline/report.md)
- [Separate relationship audit](20/relationship_only/report.md)

Raw `source.raw_text` comparisons can reflect Markdown punctuation/table-format differences; review source pages and dimensions before equating every literal mismatch with a takeoff error. Canonical-only scoring is a **change in evaluation input**, not a correction to raw model output. If a gold annotation appears inconsistent, flag it for source review; do not edit the reference silently.

After a separately approved and published 90-set run, the same normalizer can derive a full-90 canonical gold and prediction and score them offline with this baseline and the separate relationship view. These four 20-set inputs were non-publishing experiments; no document artifact was published. Gold must never enter extraction prompts.

**A review gate:** confirm the canonical results and methodology before selecting a configurable default batch size or running/publishing all 90 sets.
