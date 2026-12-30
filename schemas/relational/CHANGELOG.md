# Relational schema contract — changelog

Versioning is independent of the Pydantic extraction schema, canonicalisation
rules and LLM prompt versions.

## v1.0.0 — proposed

Initial contract.

- `EXTRACTION_ARTIFACT_REGISTRY` — stage-pointer registry for raw and
  canonical artifacts (`artifact_kind`), provenance classes via
  `source_kind`, canonical→raw parentage via `parent_artifact_id` +
  `raw_artifact_sha256`. No payload column.
- `RELATIONALISATION_RUN` — per-run lineage, status, and input/output
  cardinalities recorded separately.
- `RAW_HW_SETS`, `RAW_OPENINGS`, `RAW_OPENING_GROUPS`,
  `RAW_COMPONENT_LINES` — faithful occurrence-level projection keyed by
  `(artifact_id, source_json_path)`; verbatim values, exploded
  `dimensions`/`source`, positional `parent_hardware_set_ref` alongside
  declared refs, ordinals preserve ordering.
- `contract.yaml` — mapping, lineage, permitted/prohibited transformations
  and validation expectations.
- Compatibility: extraction schema `1.0.0`, normalization rules `1.0.0`.

### Compatibility notes

- No prior released version; nothing to migrate.
- Fixture expectations are regression inputs, not production constants.
