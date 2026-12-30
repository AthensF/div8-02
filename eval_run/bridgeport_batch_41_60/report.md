# Bridgeport #41-60: independent batch-size evaluation

**Archived raw three-view report.** This earlier diagnostic is preserved for provenance, not batch-size selection. The [current canonical-artifact report](canonical/report.md) scores separately standardized JSON with baseline matching.

Four genuine Codex extractions were compared with a derived 20-set copy of the full gold JSON. Neither source JSON nor any prediction was edited or used as a model input. Each table is one observation per batch size, not a statistical reliability estimate.

Gold: 20 hardware sets, 201 tagged openings, 20 opening groups, 152 component lines; physical pages 23-36. The earlier 200-opening source floor is not the gold count.

Full gold SHA-256: `40ddb40038f84422399938540229124406a8b43133a33d17e5a45b5bc30f6d71`. Derived scoped gold SHA-256: `378ff85377a441df55767331032c40e241abc34564aeaf1d11d5f0c30397a623`. See [inputs.json](inputs.json) for exact run IDs, source fingerprints and artifact hashes.

## Matching views

1. **baseline**: literal group IDs; openings paired globally by tag (existing evaluator behavior).
2. **alias**: group `150` and `Item #150` paired within the enclosing set; openings still paired globally.
3. **relationship**: the same group aliases, with openings paired only within the enclosing set.

Alias matching is symmetric and preserves leading zeroes. Raw `item_ref` field differences count as incorrect in all views, even when entities are paired. All views include strict and normalized field comparison profiles; neither profile rewrites identifiers.

| Size | View | Status | Sets F1 | Openings F1 | Groups F1 | Lines F1 | Strict field accuracy | Strict E2E recall | Alias-assisted groups |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2 | baseline | complete | 100.0% | 99.5% | 0.0% | 100.0% | 70.0% | 65.6% | 0 |
| 2 | alias | complete | 100.0% | 99.5% | 100.0% | 100.0% | 70.0% | 70.2% | 20 |
| 2 | relationship | complete | 100.0% | 99.5% | 100.0% | 100.0% | 70.0% | 70.2% | 20 |
| 5 | baseline | complete | 100.0% | 100.0% | 0.0% | 100.0% | 73.0% | 69.0% | 0 |
| 5 | alias | complete | 100.0% | 100.0% | 100.0% | 100.0% | 73.5% | 74.2% | 20 |
| 5 | relationship | complete | 100.0% | 100.0% | 100.0% | 100.0% | 73.5% | 74.2% | 20 |
| 10 | baseline | complete | 100.0% | 100.0% | 0.0% | 100.0% | 89.8% | 84.5% | 0 |
| 10 | alias | complete | 100.0% | 100.0% | 100.0% | 100.0% | 89.2% | 89.7% | 20 |
| 10 | relationship | complete | 100.0% | 100.0% | 100.0% | 100.0% | 89.2% | 89.7% | 20 |
| 20 | baseline | complete | 100.0% | 100.0% | 100.0% | 100.0% | 90.1% | 90.6% | 0 |
| 20 | alias | complete | 100.0% | 100.0% | 100.0% | 100.0% | 90.1% | 90.6% | 0 |
| 20 | relationship | complete | 100.0% | 100.0% | 100.0% | 100.0% | 90.1% | 90.6% | 0 |

## Opening detection versus set assignment

Detection checks opening tags regardless of parent. Assignment accuracy is the fraction of uniquely detected tags whose enclosing set agrees; end-to-end assigned recall uses all gold tags as denominator. Ambiguous duplicate tags are listed, not assigned by guesswork. Relationship-view opening F1 also penalizes a moved opening as missing plus unexpected; baseline/alias F1 can match its tag while the `parent_hardware_set_ref` field is incorrect.

| Size | Gold / predicted | Tag detection F1 | Assignment assessed | Correct | Assignment accuracy | E2E assigned recall | Moves | Ambiguous |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2 | 201 / 201 | 99.5% | 200 | 200 | 100.0% | 99.5% | 0 | 0 |
| 5 | 201 / 201 | 100.0% | 201 | 201 | 100.0% | 100.0% | 0 | 0 |
| 10 | 201 / 201 | 100.0% | 201 | 201 | 100.0% | 100.0% | 0 | 0 |
| 20 | 201 / 201 | 100.0% | 201 | 201 | 100.0% | 100.0% | 0 | 0 |

## Critical strict fields

| Size | View | Entity | Field | Matched accuracy | E2E recall | Ambiguous |
| --- | --- | --- | --- | --- | --- | --- |
| 2 | baseline | opening | opening_tag | 100.0% | 99.5% | 0 |
| 2 | baseline | opening | parent_hardware_set_ref | 100.0% | 99.5% | 0 |
| 2 | baseline | opening | hardware_set_refs | 100.0% | 99.5% | 0 |
| 2 | baseline | opening | handing | 100.0% | 99.5% | 0 |
| 2 | baseline | opening | dimensions.width | 59.1% | 58.7% | 0 |
| 2 | baseline | opening | dimensions.height | 43.5% | 43.3% | 0 |
| 2 | baseline | opening | door_material | 26.0% | 25.9% | 0 |
| 2 | baseline | opening | frame_material | 26.0% | 25.9% | 0 |
| 2 | baseline | opening_group | item_ref | n/a | 0.0% | 0 |
| 2 | baseline | opening_group | quantity | n/a | 0.0% | 0 |
| 2 | baseline | component_line | quantity | 100.0% | 100.0% | 0 |
| 2 | baseline | component_line | product_code | 99.3% | 99.3% | 0 |
| 2 | baseline | component_line | product_specification | 100.0% | 100.0% | 0 |
| 2 | baseline | component_line | finish | 100.0% | 100.0% | 0 |
| 2 | baseline | component_line | source.page_numbers | 100.0% | 100.0% | 0 |
| 2 | alias | opening | opening_tag | 100.0% | 99.5% | 0 |
| 2 | alias | opening | parent_hardware_set_ref | 100.0% | 99.5% | 0 |
| 2 | alias | opening | hardware_set_refs | 100.0% | 99.5% | 0 |
| 2 | alias | opening | handing | 100.0% | 99.5% | 0 |
| 2 | alias | opening | dimensions.width | 59.1% | 58.7% | 0 |
| 2 | alias | opening | dimensions.height | 43.5% | 43.3% | 0 |
| 2 | alias | opening | door_material | 26.0% | 25.9% | 0 |
| 2 | alias | opening | frame_material | 26.0% | 25.9% | 0 |
| 2 | alias | opening_group | item_ref | 0.0% | 0.0% | 0 |
| 2 | alias | opening_group | quantity | 100.0% | 100.0% | 0 |
| 2 | alias | component_line | quantity | 100.0% | 100.0% | 0 |
| 2 | alias | component_line | product_code | 99.3% | 99.3% | 0 |
| 2 | alias | component_line | product_specification | 100.0% | 100.0% | 0 |
| 2 | alias | component_line | finish | 100.0% | 100.0% | 0 |
| 2 | alias | component_line | source.page_numbers | 100.0% | 100.0% | 0 |
| 2 | relationship | opening | opening_tag | 100.0% | 99.5% | 0 |
| 2 | relationship | opening | parent_hardware_set_ref | 100.0% | 99.5% | 0 |
| 2 | relationship | opening | hardware_set_refs | 100.0% | 99.5% | 0 |
| 2 | relationship | opening | handing | 100.0% | 99.5% | 0 |
| 2 | relationship | opening | dimensions.width | 59.1% | 58.7% | 0 |
| 2 | relationship | opening | dimensions.height | 43.5% | 43.3% | 0 |
| 2 | relationship | opening | door_material | 26.0% | 25.9% | 0 |
| 2 | relationship | opening | frame_material | 26.0% | 25.9% | 0 |
| 2 | relationship | opening_group | item_ref | 0.0% | 0.0% | 0 |
| 2 | relationship | opening_group | quantity | 100.0% | 100.0% | 0 |
| 2 | relationship | component_line | quantity | 100.0% | 100.0% | 0 |
| 2 | relationship | component_line | product_code | 99.3% | 99.3% | 0 |
| 2 | relationship | component_line | product_specification | 100.0% | 100.0% | 0 |
| 2 | relationship | component_line | finish | 100.0% | 100.0% | 0 |
| 2 | relationship | component_line | source.page_numbers | 100.0% | 100.0% | 0 |
| 5 | baseline | opening | opening_tag | 100.0% | 100.0% | 0 |
| 5 | baseline | opening | parent_hardware_set_ref | 100.0% | 100.0% | 0 |
| 5 | baseline | opening | hardware_set_refs | 100.0% | 100.0% | 0 |
| 5 | baseline | opening | handing | 100.0% | 100.0% | 0 |
| 5 | baseline | opening | dimensions.width | 58.0% | 58.0% | 0 |
| 5 | baseline | opening | dimensions.height | 42.3% | 42.3% | 0 |
| 5 | baseline | opening | door_material | 32.3% | 32.3% | 0 |
| 5 | baseline | opening | frame_material | 32.3% | 32.3% | 0 |
| 5 | baseline | opening_group | item_ref | n/a | 0.0% | 0 |
| 5 | baseline | opening_group | quantity | n/a | 0.0% | 0 |
| 5 | baseline | component_line | quantity | 100.0% | 100.0% | 0 |
| 5 | baseline | component_line | product_code | 99.3% | 99.3% | 0 |
| 5 | baseline | component_line | product_specification | 100.0% | 100.0% | 0 |
| 5 | baseline | component_line | finish | 100.0% | 100.0% | 0 |
| 5 | baseline | component_line | source.page_numbers | 100.0% | 100.0% | 0 |
| 5 | alias | opening | opening_tag | 100.0% | 100.0% | 0 |
| 5 | alias | opening | parent_hardware_set_ref | 100.0% | 100.0% | 0 |
| 5 | alias | opening | hardware_set_refs | 100.0% | 100.0% | 0 |
| 5 | alias | opening | handing | 100.0% | 100.0% | 0 |
| 5 | alias | opening | dimensions.width | 58.0% | 58.0% | 0 |
| 5 | alias | opening | dimensions.height | 42.3% | 42.3% | 0 |
| 5 | alias | opening | door_material | 32.3% | 32.3% | 0 |
| 5 | alias | opening | frame_material | 32.3% | 32.3% | 0 |
| 5 | alias | opening_group | item_ref | 0.0% | 0.0% | 0 |
| 5 | alias | opening_group | quantity | 100.0% | 100.0% | 0 |
| 5 | alias | component_line | quantity | 100.0% | 100.0% | 0 |
| 5 | alias | component_line | product_code | 99.3% | 99.3% | 0 |
| 5 | alias | component_line | product_specification | 100.0% | 100.0% | 0 |
| 5 | alias | component_line | finish | 100.0% | 100.0% | 0 |
| 5 | alias | component_line | source.page_numbers | 100.0% | 100.0% | 0 |
| 5 | relationship | opening | opening_tag | 100.0% | 100.0% | 0 |
| 5 | relationship | opening | parent_hardware_set_ref | 100.0% | 100.0% | 0 |
| 5 | relationship | opening | hardware_set_refs | 100.0% | 100.0% | 0 |
| 5 | relationship | opening | handing | 100.0% | 100.0% | 0 |
| 5 | relationship | opening | dimensions.width | 58.0% | 58.0% | 0 |
| 5 | relationship | opening | dimensions.height | 42.3% | 42.3% | 0 |
| 5 | relationship | opening | door_material | 32.3% | 32.3% | 0 |
| 5 | relationship | opening | frame_material | 32.3% | 32.3% | 0 |
| 5 | relationship | opening_group | item_ref | 0.0% | 0.0% | 0 |
| 5 | relationship | opening_group | quantity | 100.0% | 100.0% | 0 |
| 5 | relationship | component_line | quantity | 100.0% | 100.0% | 0 |
| 5 | relationship | component_line | product_code | 99.3% | 99.3% | 0 |
| 5 | relationship | component_line | product_specification | 100.0% | 100.0% | 0 |
| 5 | relationship | component_line | finish | 100.0% | 100.0% | 0 |
| 5 | relationship | component_line | source.page_numbers | 100.0% | 100.0% | 0 |
| 10 | baseline | opening | opening_tag | 100.0% | 100.0% | 0 |
| 10 | baseline | opening | parent_hardware_set_ref | 100.0% | 100.0% | 0 |
| 10 | baseline | opening | hardware_set_refs | 100.0% | 100.0% | 0 |
| 10 | baseline | opening | handing | 100.0% | 100.0% | 0 |
| 10 | baseline | opening | dimensions.width | 100.0% | 100.0% | 0 |
| 10 | baseline | opening | dimensions.height | 100.0% | 100.0% | 0 |
| 10 | baseline | opening | door_material | 100.0% | 100.0% | 0 |
| 10 | baseline | opening | frame_material | 100.0% | 100.0% | 0 |
| 10 | baseline | opening_group | item_ref | n/a | 0.0% | 0 |
| 10 | baseline | opening_group | quantity | n/a | 0.0% | 0 |
| 10 | baseline | component_line | quantity | 100.0% | 100.0% | 0 |
| 10 | baseline | component_line | product_code | 99.3% | 99.3% | 0 |
| 10 | baseline | component_line | product_specification | 100.0% | 100.0% | 0 |
| 10 | baseline | component_line | finish | 100.0% | 100.0% | 0 |
| 10 | baseline | component_line | source.page_numbers | 100.0% | 100.0% | 0 |
| 10 | alias | opening | opening_tag | 100.0% | 100.0% | 0 |
| 10 | alias | opening | parent_hardware_set_ref | 100.0% | 100.0% | 0 |
| 10 | alias | opening | hardware_set_refs | 100.0% | 100.0% | 0 |
| 10 | alias | opening | handing | 100.0% | 100.0% | 0 |
| 10 | alias | opening | dimensions.width | 100.0% | 100.0% | 0 |
| 10 | alias | opening | dimensions.height | 100.0% | 100.0% | 0 |
| 10 | alias | opening | door_material | 100.0% | 100.0% | 0 |
| 10 | alias | opening | frame_material | 100.0% | 100.0% | 0 |
| 10 | alias | opening_group | item_ref | 0.0% | 0.0% | 0 |
| 10 | alias | opening_group | quantity | 100.0% | 100.0% | 0 |
| 10 | alias | component_line | quantity | 100.0% | 100.0% | 0 |
| 10 | alias | component_line | product_code | 99.3% | 99.3% | 0 |
| 10 | alias | component_line | product_specification | 100.0% | 100.0% | 0 |
| 10 | alias | component_line | finish | 100.0% | 100.0% | 0 |
| 10 | alias | component_line | source.page_numbers | 100.0% | 100.0% | 0 |
| 10 | relationship | opening | opening_tag | 100.0% | 100.0% | 0 |
| 10 | relationship | opening | parent_hardware_set_ref | 100.0% | 100.0% | 0 |
| 10 | relationship | opening | hardware_set_refs | 100.0% | 100.0% | 0 |
| 10 | relationship | opening | handing | 100.0% | 100.0% | 0 |
| 10 | relationship | opening | dimensions.width | 100.0% | 100.0% | 0 |
| 10 | relationship | opening | dimensions.height | 100.0% | 100.0% | 0 |
| 10 | relationship | opening | door_material | 100.0% | 100.0% | 0 |
| 10 | relationship | opening | frame_material | 100.0% | 100.0% | 0 |
| 10 | relationship | opening_group | item_ref | 0.0% | 0.0% | 0 |
| 10 | relationship | opening_group | quantity | 100.0% | 100.0% | 0 |
| 10 | relationship | component_line | quantity | 100.0% | 100.0% | 0 |
| 10 | relationship | component_line | product_code | 99.3% | 99.3% | 0 |
| 10 | relationship | component_line | product_specification | 100.0% | 100.0% | 0 |
| 10 | relationship | component_line | finish | 100.0% | 100.0% | 0 |
| 10 | relationship | component_line | source.page_numbers | 100.0% | 100.0% | 0 |
| 20 | baseline | opening | opening_tag | 100.0% | 100.0% | 0 |
| 20 | baseline | opening | parent_hardware_set_ref | 100.0% | 100.0% | 0 |
| 20 | baseline | opening | hardware_set_refs | 100.0% | 100.0% | 0 |
| 20 | baseline | opening | handing | 100.0% | 100.0% | 0 |
| 20 | baseline | opening | dimensions.width | 100.0% | 100.0% | 0 |
| 20 | baseline | opening | dimensions.height | 100.0% | 100.0% | 0 |
| 20 | baseline | opening | door_material | 100.0% | 100.0% | 0 |
| 20 | baseline | opening | frame_material | 100.0% | 100.0% | 0 |
| 20 | baseline | opening_group | item_ref | 100.0% | 100.0% | 0 |
| 20 | baseline | opening_group | quantity | 100.0% | 100.0% | 0 |
| 20 | baseline | component_line | quantity | 100.0% | 100.0% | 0 |
| 20 | baseline | component_line | product_code | 99.3% | 99.3% | 0 |
| 20 | baseline | component_line | product_specification | 100.0% | 100.0% | 0 |
| 20 | baseline | component_line | finish | 100.0% | 100.0% | 0 |
| 20 | baseline | component_line | source.page_numbers | 100.0% | 100.0% | 0 |
| 20 | alias | opening | opening_tag | 100.0% | 100.0% | 0 |
| 20 | alias | opening | parent_hardware_set_ref | 100.0% | 100.0% | 0 |
| 20 | alias | opening | hardware_set_refs | 100.0% | 100.0% | 0 |
| 20 | alias | opening | handing | 100.0% | 100.0% | 0 |
| 20 | alias | opening | dimensions.width | 100.0% | 100.0% | 0 |
| 20 | alias | opening | dimensions.height | 100.0% | 100.0% | 0 |
| 20 | alias | opening | door_material | 100.0% | 100.0% | 0 |
| 20 | alias | opening | frame_material | 100.0% | 100.0% | 0 |
| 20 | alias | opening_group | item_ref | 100.0% | 100.0% | 0 |
| 20 | alias | opening_group | quantity | 100.0% | 100.0% | 0 |
| 20 | alias | component_line | quantity | 100.0% | 100.0% | 0 |
| 20 | alias | component_line | product_code | 99.3% | 99.3% | 0 |
| 20 | alias | component_line | product_specification | 100.0% | 100.0% | 0 |
| 20 | alias | component_line | finish | 100.0% | 100.0% | 0 |
| 20 | alias | component_line | source.page_numbers | 100.0% | 100.0% | 0 |
| 20 | relationship | opening | opening_tag | 100.0% | 100.0% | 0 |
| 20 | relationship | opening | parent_hardware_set_ref | 100.0% | 100.0% | 0 |
| 20 | relationship | opening | hardware_set_refs | 100.0% | 100.0% | 0 |
| 20 | relationship | opening | handing | 100.0% | 100.0% | 0 |
| 20 | relationship | opening | dimensions.width | 100.0% | 100.0% | 0 |
| 20 | relationship | opening | dimensions.height | 100.0% | 100.0% | 0 |
| 20 | relationship | opening | door_material | 100.0% | 100.0% | 0 |
| 20 | relationship | opening | frame_material | 100.0% | 100.0% | 0 |
| 20 | relationship | opening_group | item_ref | 100.0% | 100.0% | 0 |
| 20 | relationship | opening_group | quantity | 100.0% | 100.0% | 0 |
| 20 | relationship | component_line | quantity | 100.0% | 100.0% | 0 |
| 20 | relationship | component_line | product_code | 99.3% | 99.3% | 0 |
| 20 | relationship | component_line | product_specification | 100.0% | 100.0% | 0 |
| 20 | relationship | component_line | finish | 100.0% | 100.0% | 0 |
| 20 | relationship | component_line | source.page_numbers | 100.0% | 100.0% | 0 |

## Usage, latency and recovery

| Size | New calls | Input | Cached input | Output | Reasoning output | Raw bytes | Validated bytes | Provider seconds | Slowest seconds | Run wall seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2 | 10 | 132654 | 19968 | 46913 | 0 | 150047 | 150057 | 965.287 | 287.454 | 1091.388 + 115.552 |
| 5 | 4 | 59834 | 0 | 46906 | 0 | 150243 | 150247 | 958.941 | 422.283 | 301.445 + 786.549 |
| 10 | 2 | 35569 | 0 | 48294 | 52 | 155762 | 155764 | 973.148 | 744.899 | 1024.839 |
| 20 | 1 | 23425 | 0 | 48249 | 58 | 155520 | 155502 | 968.704 | 968.704 | 1007.728 |

Provider usage is counted only on fresh, reported calls; reused batches incur no new usage. Cost is unknown where Codex did not report it. Wall time for recovered runs is shown per attempt, not as uninterrupted execution. These experiments were not published to Snowflake.

### First-attempt failures

- 2 sets: #53-54 `extraction_coverage_mismatch:opening_groups`, #55-56 `extraction_coverage_mismatch:opening_groups`, #59-60 `extraction_coverage_mismatch:component_lines,standalone_components`
- 5 sets: #51-55 `codex_usage_limit`, #56-60 `provider_shared_failure_blocked`
- 10 sets: none
- 20 sets: none

## Identifier normalization collisions

- 2 sets: none
- 5 sets: none
- 10 sets: none
- 20 sets: none

## Cross-page evidence checks

| Size | Set #55 pages | CT-65 x 38 in page-31 threshold | Set #59 pages | Set #60 pages |
| --- | --- | --- | --- | --- |
| 2 | [30, 31] | True | [33, 34] | [35, 36] |
| 5 | [30, 31] | True | [33, 34] | [35, 36] |
| 10 | [30, 31] | True | [33, 34] | [35, 36] |
| 20 | [30, 31] | True | [33, 34] | [35, 36] |


## Review notes and per-size audits

Matching counts and source-derived floors do not prove field accuracy. Strict scores include printed group-ID formatting differences; the alias view isolates this effect without changing global opening matching. The relationship view isolates the further effect of set-scoped opening matching. Review product specifications, quantities, source citations and mismatches in the linked detailed audits before selecting any default. A possible gold disagreement requires source-PDF review, not an automatic gold correction. Exact `source.raw_text` mismatches also include differences in Markdown punctuation/table formatting; examine citations and source pages separately.

### Batch size 2

Opening moves (tag, gold set, predicted set): none.
Missing / unexpected opening tags: ['P647.'] / ['P647'].
Sets with most strict field discrepancies: [('59', 487), ('60', 476), ('55', 154), ('53', 42), ('54', 35), ('56', 27)].
Most frequent strict field discrepancies: [(('opening', 'source.raw_text', 'incorrect'), 200), (('component_line', 'source.raw_text', 'incorrect'), 152), (('opening', 'dimensions.height', 'missing_from_prediction'), 114), (('opening', 'dimensions.thickness', 'missing_from_prediction'), 114), (('opening', 'dimensions.raw_text', 'missing_from_prediction'), 114), (('opening', 'door_material', 'missing_from_prediction'), 114), (('opening', 'frame_material', 'missing_from_prediction'), 114), (('opening', 'source.page_numbers', 'incorrect'), 89)].

- [baseline report](2/baseline/report.md) (`v1-675d39adf7d47848815b`; all audit JSONL files in the same directory).
- [alias report](2/alias/report.md) (`v1-0864028c4a3ec9cbaca6`; all audit JSONL files in the same directory).
- [relationship report](2/relationship/report.md) (`v1-39a3d71cd087f41d7726`; all audit JSONL files in the same directory).

### Batch size 5

Opening moves (tag, gold set, predicted set): none.
Missing / unexpected opening tags: none / none.
Sets with most strict field discrepancies: [('60', 422), ('59', 421), ('55', 76), ('57', 52), ('54', 33), ('56', 32)].
Most frequent strict field discrepancies: [(('opening', 'source.raw_text', 'incorrect'), 201), (('component_line', 'source.raw_text', 'incorrect'), 152), (('opening', 'door_material', 'incorrect'), 136), (('opening', 'frame_material', 'incorrect'), 136), (('opening', 'dimensions.height', 'missing_from_prediction'), 116), (('opening', 'dimensions.thickness', 'missing_from_prediction'), 116), (('opening', 'dimensions.raw_text', 'missing_from_prediction'), 116), (('opening', 'dimensions.width', 'missing_from_prediction'), 58)].

- [baseline report](5/baseline/report.md) (`v1-d7b14a605bdc90a62a49`; all audit JSONL files in the same directory).
- [alias report](5/alias/report.md) (`v1-85e2bb54840e27008846`; all audit JSONL files in the same directory).
- [relationship report](5/relationship/report.md) (`v1-c634596d44e482a92b08`; all audit JSONL files in the same directory).

### Batch size 10

Opening moves (tag, gold set, predicted set): none.
Missing / unexpected opening tags: none / none.
Sets with most strict field discrepancies: [('59', 90), ('55', 76), ('60', 73), ('54', 33), ('53', 28), ('57', 22)].
Most frequent strict field discrepancies: [(('opening', 'source.raw_text', 'incorrect'), 201), (('component_line', 'source.raw_text', 'incorrect'), 152), (('component_line', 'size', 'unexpectedly_populated'), 22), (('hardware_set', 'source.raw_text', 'incorrect'), 20), (('opening_group', 'item_ref', 'incorrect'), 20), (('opening_group', 'group_type', 'incorrect'), 20), (('opening_group', 'source.raw_text', 'incorrect'), 20), (('opening', 'description', 'incorrect'), 18)].

- [baseline report](10/baseline/report.md) (`v1-51a6af3da7781602eb40`; all audit JSONL files in the same directory).
- [alias report](10/alias/report.md) (`v1-7b545c67f7d75217b6d2`; all audit JSONL files in the same directory).
- [relationship report](10/relationship/report.md) (`v1-12acbbb454bd9265406f`; all audit JSONL files in the same directory).

### Batch size 20

Opening moves (tag, gold set, predicted set): none.
Missing / unexpected opening tags: none / none.
Sets with most strict field discrepancies: [('60', 73), ('59', 72), ('55', 62), ('53', 28), ('54', 27), ('57', 22)].
Most frequent strict field discrepancies: [(('opening', 'source.raw_text', 'incorrect'), 201), (('component_line', 'source.raw_text', 'incorrect'), 152), (('component_line', 'size', 'unexpectedly_populated'), 22), (('hardware_set', 'source.raw_text', 'incorrect'), 20), (('opening_group', 'group_type', 'incorrect'), 20), (('opening_group', 'source.raw_text', 'incorrect'), 20), (('opening', 'description', 'incorrect'), 18), (('hardware_set', 'notes', 'missing_from_prediction'), 2)].

- [baseline report](20/baseline/report.md) (`v1-a14ee0fd3265177746a9`; all audit JSONL files in the same directory).
- [alias report](20/alias/report.md) (`v1-372a2c3a407bb12a3071`; all audit JSONL files in the same directory).
- [relationship report](20/relationship/report.md) (`v1-f8db4b510b9500aac2af`; all audit JSONL files in the same directory).

Prediction files remain in private `.div8/semantic` checkpoints; links to them inside detailed reports work only in the original local workspace. Audit records contain the original JSON paths, while [inputs.json](inputs.json) pins each prediction hash.

After a separately approved and fully published 90-set document run, evaluate that verified artifact against the unchanged full Bridgeport gold with the same three views. Record its tokens and wall time separately from the evaluation; do not send gold to the extraction provider.

**Gate A:** present these scores and discrepancies for user review. Do not choose a batch-size default or trigger the 90-set document run until the report is accepted.
