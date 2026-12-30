-- ============================================================================
-- V1 Relational Schema Contract — version 1.0.0
-- File:  03_raw_hw_sets.sql
-- Table: RAW_HW_SETS
-- Grain: one row per hardware set occurrence per artifact
--        (/hardware_sets/{set_ordinal}).
--
-- Faithful relational projection of the V1 extraction JSON: values verbatim,
-- nulls preserved, ordering preserved via set_ordinal. No aggregation or
-- semantic interpretation; calculated coverage metrics live in
-- RELATIONALISATION_RUN and dbt tests, not here.
--
-- hardware_set_ref is a business identifier, not part of the primary key:
-- duplicate refs within one artifact are preserved and surfaced by tests.
-- ============================================================================

create table if not exists RAW_HW_SETS (
    artifact_id             varchar       not null
        comment 'FK to EXTRACTION_ARTIFACT_REGISTRY: source artifact.',
    source_json_path        varchar       not null
        comment 'RFC 6901 pointer to the set object, e.g. /hardware_sets/12.',
    set_ordinal             number(38,0)  not null
        comment 'Zero-based index within /hardware_sets; preserves input ordering.',
    hardware_set_ref        varchar       not null
        comment 'Business identifier verbatim, e.g. "8". Not unique on its own.',
    hardware_set_label      varchar       not null
        comment 'Printed label verbatim, e.g. "Heading #8".',
    description             varchar       null,
    fire_rating_raw         varchar       null
        comment 'Fire rating as printed at set level; never propagated to openings.',
    quantity_basis          varchar       null
        comment 'PER_OPENING | PER_SET | null; preserved verbatim, never inferred.',
    operational_description varchar       null,
    notes                   varchar       null,
    source_page_numbers     array         not null
        comment 'Physical one-based PDF page numbers cited for this set, verbatim order.',
    source_raw_text         varchar       not null
        comment 'Source evidence text, verbatim.',
    run_id                  varchar       not null
        comment 'FK to RELATIONALISATION_RUN: the run that projected this row.',
    artifact_sha256         varchar(64)   not null
        comment 'SHA-256 of the source artifact bytes.',
    constraint pk_raw_hw_sets primary key (artifact_id, source_json_path),
    constraint fk_hw_sets_artifact foreign key (artifact_id)
        references EXTRACTION_ARTIFACT_REGISTRY (artifact_id),
    constraint fk_hw_sets_run foreign key (run_id)
        references RELATIONALISATION_RUN (run_id)
)
comment = 'V1 relational contract v1.0.0: one row per hardware set occurrence per artifact.';
