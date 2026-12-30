-- ============================================================================
-- V1 Relational Schema Contract — version 1.0.0
-- File:  06_raw_component_lines.sql
-- Table: RAW_COMPONENT_LINES
-- Grain: one row per component line occurrence per artifact
--        (/hardware_sets/{set_ordinal}/component_lines/{line_ordinal}).
--
-- Component lines are specification occurrences, not resolved products.
-- Repeated lines are preserved (no deduplication), ordering is preserved via
-- line_ordinal, and quantity stays on the line — component identity
-- resolution is a downstream concern. Both the declared hardware_set_ref
-- field and the positional parent_hardware_set_ref are recorded so that
-- mismatches remain auditable.
-- ============================================================================

create table if not exists RAW_COMPONENT_LINES (
    artifact_id             varchar       not null
        comment 'FK to EXTRACTION_ARTIFACT_REGISTRY: source artifact.',
    source_json_path        varchar       not null
        comment 'RFC 6901 pointer to the component line object.',
    line_ordinal            number(38,0)  not null
        comment 'Zero-based index within the enclosing set''s component_lines array.',
    parent_hardware_set_ref varchar       not null
        comment 'Enclosing hardware set (positional parent). Independent of the declared hardware_set_ref field.',
    hardware_set_ref        varchar       not null
        comment 'Declared set reference field, verbatim. May disagree with the enclosing set — preserved, not corrected.',
    quantity                number(38,10) null
        comment 'Printed quantity; null when unspecified, never inferred.',
    quantity_unit           varchar       null
        comment 'Printed unit, e.g. "EA", "SET"; verbatim.',
    component_description   varchar       null
        comment 'V1 field component_description, verbatim.',
    manufacturer            varchar       null,
    product_code            varchar       null,
    product_specification   varchar       null,
    size                    varchar       null
        comment 'Printed size text, verbatim — not parsed into dimensions.',
    finish                  varchar       null,
    provided_by             varchar       null,
    notes                   varchar       null,
    source_page_numbers     array         not null
        comment 'Physical one-based PDF page numbers cited for this line.',
    source_raw_text         varchar       not null
        comment 'Source evidence text, verbatim.',
    run_id                  varchar       not null
        comment 'FK to RELATIONALISATION_RUN: the run that projected this row.',
    artifact_sha256         varchar(64)   not null
        comment 'SHA-256 of the source artifact bytes.',
    constraint pk_raw_component_lines primary key (artifact_id, source_json_path),
    constraint fk_lines_artifact foreign key (artifact_id)
        references EXTRACTION_ARTIFACT_REGISTRY (artifact_id),
    constraint fk_lines_run foreign key (run_id)
        references RELATIONALISATION_RUN (run_id)
    -- Both set references validated by dbt tests: hardware_set_ref is a
    -- duplicable business key, so no UNIQUE constraint exists for a declared FK.
)
comment = 'V1 relational contract v1.0.0: one row per component line occurrence per artifact.';
