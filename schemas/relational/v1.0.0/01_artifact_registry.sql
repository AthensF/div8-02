-- ============================================================================
-- V1 Relational Schema Contract — version 1.0.0
-- File:  01_artifact_registry.sql
-- Table: EXTRACTION_ARTIFACT_REGISTRY
-- Grain: one row per immutable extraction artifact (raw or canonical).
--
-- Registry only: identity, lineage, hashes and the stage pointer. Artifact
-- bytes live exclusively in a Snowflake stage; there is deliberately no
-- payload column. Registration (this table) and relationalisation
-- (RELATIONALISATION_RUN) are distinct events.
--
-- Execute inside the intended database.schema (e.g.
-- BOOTCAMP.STUDENT_MOMO98_DIV8, or the fixture schema for development
-- fixtures). Snowflake does not enforce PK/FK/CHECK constraints; they are
-- declared for documentation and enforced by dbt tests.
-- IF NOT EXISTS covers initial creation only — schema changes after release
-- must land via schemas/relational/migrations/, never by editing this file.
-- ============================================================================

create table if not exists EXTRACTION_ARTIFACT_REGISTRY (
    artifact_id               varchar       not null
        comment 'Unique artifact identity. extraction_id for published artifacts; a fixture-namespaced id for development fixtures.',
    artifact_kind             varchar       not null
        comment 'Payload derivation level: raw | canonical.',
    source_kind               varchar       not null
        comment 'Provenance and isolation class: document | experiment | fixture_gold | fixture_prediction.',
    parent_artifact_id        varchar       null
        comment 'Raw parent artifact for canonical artifacts; null for raw artifacts. Preserves the canonical->raw relationship.',
    canonical_derivation_id   varchar       null
        comment 'Deterministic derivation id from the normalizer audit (canonical only).',
    raw_artifact_sha256       varchar(64)   null
        comment 'SHA-256 of the raw parent bytes recorded by the canonicalizer; audit evidence, canonical only.',
    artifact_sha256           varchar(64)   not null
        comment 'SHA-256 of the staged artifact bytes (canonical hash when artifact_kind = canonical).',
    artifact_bytes            number(38,0)  null
        comment 'Byte size of the staged artifact object.',
    extraction_schema_version varchar       not null
        comment 'Pydantic extraction schema version the payload validates against, e.g. 1.0.0.',
    rules_version             varchar       null
        comment 'Normalization rules version applied; canonical artifacts only.',
    markdown_conversion_id    varchar       null
        comment 'Upstream markdown conversion id, when the artifact descends from one.',
    extraction_id             varchar       null
        comment 'SEMANTIC_EXTRACTION_REGISTRY id; null for fixtures.',
    airflow_run_id            varchar       null
        comment 'Airflow run that produced the artifact; provenance only.',
    prompt_version            varchar       null
        comment 'Extraction prompt version; lineage only, never branched on.',
    provider                  varchar       null
        comment 'LLM provider; lineage only, never branched on.',
    model                     varchar       null
        comment 'Model identifier; lineage only, never branched on.',
    stage_path                varchar       not null
        comment 'Fully qualified stage path of the immutable JSON object; the only copy of the bytes.',
    registered_by             varchar       null
        comment 'Registering process: extraction_pipeline | canonicalizer | fixture_loader | manual.',
    registered_at             timestamp_tz  not null
        comment 'Registry write time. Registration is not relationalisation.',
    constraint pk_extraction_artifact_registry primary key (artifact_id),
    constraint fk_artifact_parent foreign key (parent_artifact_id)
        references EXTRACTION_ARTIFACT_REGISTRY (artifact_id),
    constraint chk_artifact_kind check (artifact_kind in ('raw', 'canonical')),
    constraint chk_source_kind check
        (source_kind in ('document', 'experiment', 'fixture_gold', 'fixture_prediction')),
    constraint chk_canonical_parent check
        (artifact_kind = 'raw' or parent_artifact_id is not null)
)
comment = 'V1 relational contract v1.0.0: registry of immutable extraction artifacts (stage pointers, hashes, lineage).';
