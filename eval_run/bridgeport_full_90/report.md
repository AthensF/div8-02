# Full Bridgeport 90-set retrospective evaluation

This evaluates only the **hash-verified successfully published** document. Neither gold nor canonical JSON was part of the extraction prompt. Scoring is deterministic and offline; `source.raw_text` is omitted only from the supplemental business-field score, never from entity matching or original audits. Both gold and prediction use the same versioned group-ID normalization (1.0.0).

- Published raw artifact: `@BOOTCAMP.STUDENT_MOMO98_DIV8.SEMANTIC_EXTRACTION_STAGE/bridgeport/4e544be1d0b52b63cd710162b6f3566b0d18b8fd56545cf4c990b9e674de4092/1.0.0/1.0.0/b630e9084d1fb9568f2721a606ade4af12a774df4378518478a7f89a7b55fb7f/hardware_schedule.json`; SHA-256 `3ed20d92bb63fb84b6a4804e3c99a8083ebfde3fe7324149cb2551e1db2ceb45`.
- Gold SHA-256 `40ddb40038f84422399938540229124406a8b43133a33d17e5a45b5bc30f6d71`; canonical gold/prediction SHA-256 `23b821b5fbe3833667ffedc29dbf61566747e38a28d211cbd0bf519f8105e9cf` / `9586adafc4ba4cf5e9d12b52346bc727bbe5b6944c2e5c3ecc8f6639d09e50e6`.
- Group IDs changed: gold 0, prediction 24. No collisions.

## Quality

| Matcher | Sets F1 | Openings F1 | Groups F1 | Lines F1 | All fields strict | Excluding source.raw_text | Business E2E recall |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 100.0% | 100.0% | 92.3% | 99.5% | 89.4% | 97.3% | 98.4% |
| relationship_only | 100.0% | 100.0% | 92.3% | 99.5% | 89.4% | 97.3% | 98.4% |

The `relationship_only` view requires each opening tag to match within its enclosing set; it does not change group IDs or canonicalization. Opening tag detection F1 100.0%; set assignment 426/426 (100.0%); correctly assigned recall 100.0%.
Missing tags: `[]`; extra tags: `[]`; cross-set moves: `[]`; ambiguous tags: `[]`.

## Field discrepancies with physical PDF pages

Every strict discrepancy has a page-linked row with **gold and predicted pages independently**, JSON pointers, readable-canonical JSON line links, set references and both values. `source.raw_text` rows remain available for spot checking but are marked `business_relevant: false`; a second report contains only business-field discrepancies.

- baseline: 1553 strict discrepancy rows (424 business-field); [all page-linked rows](baseline/field_discrepancies.md); [business rows](baseline/business_field_discrepancies.md); [JSONL](baseline/field_discrepancies.jsonl); [full evaluator report](baseline/report.md).
- baseline most frequent business fields: [('notes', 122), ('description', 97), ('size', 79), ('group_type', 28), ('quantity', 12), ('source.page_numbers', 12), ('parent_hardware_set_ref', 12), ('hardware_set_ref', 8), ('provided_by', 8), ('product_code', 8)].
- relationship_only: 1553 strict discrepancy rows (424 business-field); [all page-linked rows](relationship_only/field_discrepancies.md); [business rows](relationship_only/business_field_discrepancies.md); [JSONL](relationship_only/field_discrepancies.jsonl); [full evaluator report](relationship_only/report.md).
- relationship_only most frequent business fields: [('notes', 122), ('description', 97), ('size', 79), ('group_type', 28), ('quantity', 12), ('source.page_numbers', 12), ('parent_hardware_set_ref', 12), ('hardware_set_ref', 8), ('provided_by', 8), ('product_code', 8)].

## Fresh inference and recovery

| Calls | Input | Cached input | Output | Reasoning output | Raw JSON bytes | Validated JSON bytes | Provider seconds | Slowest seconds | Attempt wall seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 5 | 95355 | 0 | 153312 | 138 | 496569 | 496487 | 3079.258 | 1076.096 | 7415.419 + 913.153 |

- `bridgeport_document_20_20261229`: failed; wall 7415.419 seconds.
  - #1–20: succeeded; provider 686.481 seconds; reuse origin `None`; error `None`.
  - #21–40: succeeded; provider 490.438 seconds; reuse origin `None`; error `None`.
  - #41–60: succeeded; provider 1076.096 seconds; reuse origin `None`; error `None`.
  - #61–80: failed; provider 1.768 seconds; reuse origin `None`; error `codex_usage_limit`.
  - #81–90: failed; provider None seconds; reuse origin `None`; error `provider_shared_failure_blocked`.
- `bridgeport_document_20_resume_1908_20261229`: succeeded; wall 913.153 seconds.
  - #1–20: succeeded; provider 0 seconds; reuse origin `1ed21e6c61f4384322320f3f0a994fd2d6422fd654851ad10debd0fc6716f195`; error `None`.
  - #21–40: succeeded; provider 0 seconds; reuse origin `33c9f49c175ca36b96da0ef38a0b9e377ac78566f4f3aefaa273d0069a2093e5`; error `None`.
  - #41–60: succeeded; provider 0 seconds; reuse origin `d5f1b43def31f064fedbb41a671fe8c8b5600ae9ec313b5850176f442fab297b`; error `None`.
  - #61–80: succeeded; provider 678.033 seconds; reuse origin `None`; error `None`.
  - #81–90: succeeded; provider 148.21 seconds; reuse origin `None`; error `None`.

Usage excludes reused calls; unknown token/cost fields remain null where the provider did not report them. This full-document quality check is retrospective, not a prompt input. Inspect the cited PDF pages before adjudicating possible gold disagreements.
