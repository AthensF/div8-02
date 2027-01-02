# Relational schema contract — v1.0.0

Physical contract for projecting V1 `HardwareSchedule` extraction JSON into
typed Snowflake tables. Guiding principle: **faithful relational projection,
without additional semantic interpretation.**

Authority split:

| Representation | Authority |
|---|---|
| `semantic_extraction/schemas/v1.py` (Pydantic) | Extraction structure |
| `0*.sql` in this directory | Physical relational schema |
| `contract.yaml` | Mapping and validation semantics |
| This README | Architectural rationale |
| `eval_set/bridgeport/v1.0_eval_bridgeport.json` | Evaluation/regression fixture |
| `../migrations/` | Schema version transitions |

## Table roles

| Role | Tables | Purpose |
|---|---|---|
| Artifact registry | `EXTRACTION_ARTIFACT_REGISTRY` | One row per immutable artifact: identity, hashes, lineage, stage pointer. |
| Operational run | `RELATIONALISATION_RUN` | One row per relationalisation attempt: code lineage, status, input/output cardinalities. |
| Raw entity | `RAW_HW_SETS`, `RAW_OPENINGS`, `RAW_OPENING_GROUPS`, `RAW_COMPONENT_LINES` | Faithful row-per-occurrence projection of the artifact JSON. |

## Registration, relationalisation, projection

Three distinct events:

1. **Registration** writes one `EXTRACTION_ARTIFACT_REGISTRY` row after the
   upstream gates pass (extraction registry `succeeded`, and for canonical
   artifacts a trusted publisher receipt, verified staged lineage and raw-parent checks).
   Registration validates the bytes but does not publish relational rows.
2. **Relationalisation** opens a `RELATIONALISATION_RUN` row, reads the staged
   bytes via `stage_path`, projects entities into the `RAW_*` tables tagged
   with `run_id`, and records input cardinalities versus output row counts.
3. **Projection** is the mapping itself — declared in `contract.yaml` and the
   `RAW_*` DDL — not an event.

## Stage-and-pointer storage

Artifact bytes live only in a Snowflake stage. The registry is a pointer and
hash table — no `payload VARIANT` column. Raw and canonical artifacts are
distinct rows with distinct identities and paths. Their hashes may match
only when replay of the pinned normalization rule proves a byte-identical
derivation and agrees with the verified lineage. `parent_artifact_id` +
`raw_artifact_sha256` preserve the canonical→raw relationship. Parse models
read the staged file directly (same var-resolved stage pattern as
`document_markdown_pages`).

## Source fidelity vs artifact fidelity

- **Artifact fidelity**: the registry/hash chain proves *which bytes* were
  projected (`artifact_sha256` on the registry, the run, and every raw row).
- **Source fidelity**: `source_page_numbers` + `source_raw_text` preserve the
  document evidence each entity cited, verbatim, for audit and evaluation.

## Why openings and opening groups are separate tables

The V1 extraction keeps `openings` (tagged doors) and `opening_groups`
(`Item #N` references) as separate arrays. Expanding groups into opening rows
would fabricate door identifiers that do not exist in the source; merging
openings into groups would lose tag-level fidelity. Two tables preserve
exactly what the document says; any group↔opening reconciliation is a
downstream business decision.

## Structural computation vs semantic interpretation

Permitted (structural): array flattening, object explosion to columns,
JSON-pointer generation, ordinal capture, positional parent derivation,
cardinality counting into run metadata.

Prohibited (semantic): identifier canonicalisation, group expansion,
quantity/basis inference, component identity resolution, business-key
deduplication, procurement math, classification. These belong to
canonicalisation (artifact level, versioned rules) or downstream marts —
never this layer.

## Occurrence-level primary keys

Every raw table is keyed by `(artifact_id, source_json_path)`. Business
identifiers (`hardware_set_ref`, `opening_tag`, `item_ref`) may legitimately
repeat inside one artifact — the schedule itself can be inconsistent — so
they are business keys surfaced by tests, not uniqueness constraints. The
occurrence key makes duplication, ordering and provenance lossless.

## Boundary with downstream transformations

This contract stops at faithful projection. Staging models
(`stg_*`), dimensions (`dim_hw_sets`, `dim_components`), and facts
(`fct_openings`, `fct_component_summary`) are downstream layers that may
resolve component identities, join groups to openings, and roll up
quantities under explicit, versioned rules. `components` (resolved product
identities) deliberately does not exist at this layer.

## Outstanding questions and known limitations

- **Fixture isolation**: development schema and fixture-only stage. dbt writes
  run-scoped scratch tables. Only a passing audit permits transactional promotion
  of all four projections. Retain all run metadata, latest success per artifact.
  Child coverage uses the enclosing pointer, never the duplicable set ref.
- **Multi-set openings**: `hardware_set_refs` arrays may name several sets;
  the raw layer preserves the array verbatim. A junction table is a staging
  decision, deferred.
- **Quantity semantics**: `PER_OPENING` vs `PER_SET` interpretation and any
  rollup belong to `fct_component_summary` — unresolved and out of scope here.
- **Snowflake standard tables** enforce NOT NULL and CHECK. Validate PK/FK
  independently. See the [WAP runbook](../../../relationalisation/README.md).
