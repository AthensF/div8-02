-- ============================================================================
-- V1 Relational Schema Contract — version 1.0.0
-- File:  05_raw_opening_groups.sql
-- Table: RAW_OPENING_GROUPS
-- Grain: one row per opening group occurrence per artifact
--        (/hardware_sets/{set_ordinal}/opening_groups/{group_ordinal}).
--
-- Grouped opening references (e.g. "Item #150") are kept separate from
-- tagged openings and are never expanded into physical door identifiers.
-- item_ref is preserved verbatim; identifier canonicalisation is an
-- artifact-level concern handled upstream, never a column-level rewrite.
-- ============================================================================

create table if not exists RAW_OPENING_GROUPS (
    artifact_id             varchar       not null
        comment 'FK to EXTRACTION_ARTIFACT_REGISTRY: source artifact.',
    source_json_path        varchar       not null
        comment 'RFC 6901 pointer to the group object.',
    group_ordinal           number(38,0)  not null
        comment 'Zero-based index within the enclosing set''s opening_groups array.',
    parent_hardware_set_ref varchar       not null
        comment 'Enclosing hardware set (positional parent).',
    item_ref                varchar       not null
        comment 'Group identifier verbatim, e.g. "Item #150" or "150". Never canonicalised here.',
    quantity                number(38,10) null
        comment 'Printed group quantity; null when unspecified, never inferred.',
    group_type              varchar       not null
        comment 'Group classification as printed, e.g. "ITEM".',
    range_raw               varchar       null
        comment 'Raw range/reference text when printed, verbatim.',
    description             varchar       null,
    handing                 varchar       null,
    door_material           varchar       null,
    frame_material          varchar       null,
    dim_width               number(38,10) null,
    dim_leaf_widths         array         null,
    dim_height              number(38,10) null,
    dim_thickness           number(38,10) null,
    dim_unit                varchar       null,
    dim_raw_text            varchar       null,
    source_page_numbers     array         not null
        comment 'Physical one-based PDF page numbers cited for this group.',
    source_raw_text         varchar       not null
        comment 'Source evidence text, verbatim.',
    run_id                  varchar       not null
        comment 'FK to RELATIONALISATION_RUN: the run that projected this row.',
    artifact_sha256         varchar(64)   not null
        comment 'SHA-256 of the source artifact bytes.',
    constraint pk_raw_opening_groups primary key (artifact_id, source_json_path),
    constraint fk_groups_artifact foreign key (artifact_id)
        references EXTRACTION_ARTIFACT_REGISTRY (artifact_id),
    constraint fk_groups_run foreign key (run_id)
        references RELATIONALISATION_RUN (run_id)
)
comment = 'V1 relational contract v1.0.0: one row per opening group occurrence per artifact; never expanded into openings.';
