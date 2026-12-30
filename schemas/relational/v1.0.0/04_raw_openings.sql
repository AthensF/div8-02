-- ============================================================================
-- V1 Relational Schema Contract — version 1.0.0
-- File:  04_raw_openings.sql
-- Table: RAW_OPENINGS
-- Grain: one row per tagged opening occurrence per artifact
--        (/hardware_sets/{set_ordinal}/openings/{opening_ordinal}).
--
-- Tagged openings only — opening_groups are a separate table and are never
-- expanded into fabricated opening rows. The enclosing hardware set
-- (parent_hardware_set_ref) is recorded independently of the declared
-- hardware_set_refs array. Dimensions and source evidence are exploded to
-- columns; all values verbatim.
-- ============================================================================

create table if not exists RAW_OPENINGS (
    artifact_id             varchar       not null
        comment 'FK to EXTRACTION_ARTIFACT_REGISTRY: source artifact.',
    source_json_path        varchar       not null
        comment 'RFC 6901 pointer to the opening object.',
    opening_ordinal         number(38,0)  not null
        comment 'Zero-based index within the enclosing set''s openings array.',
    parent_hardware_set_ref varchar       not null
        comment 'Enclosing hardware set (positional parent). Independent of the declared hardware_set_refs array.',
    opening_tag             varchar       not null
        comment 'Opening tag verbatim, e.g. "101A". Business identifier, not unique alone.',
    hardware_set_refs       array         not null
        comment 'Declared hardware set refs verbatim, original order; may be empty.',
    description             varchar       null,
    opening_type            varchar       null
        comment 'SINGLE | PAIR | DOUBLE | OTHER | null; verbatim.',
    handing                 varchar       null,
    door_material           varchar       null,
    frame_material          varchar       null,
    notes                   varchar       null,
    dim_width               number(38,10) null
        comment 'dimensions.width; null when dimensions absent.',
    dim_leaf_widths         array         null
        comment 'dimensions.leaf_widths verbatim order; null when absent.',
    dim_height              number(38,10) null,
    dim_thickness           number(38,10) null,
    dim_unit                varchar       null
        comment 'dimensions.unit verbatim; no unit conversion.',
    dim_raw_text            varchar       null
        comment 'dimensions.raw_text verbatim.',
    source_page_numbers     array         not null
        comment 'Physical one-based PDF page numbers cited for this opening.',
    source_raw_text         varchar       not null
        comment 'Source evidence text, verbatim.',
    run_id                  varchar       not null
        comment 'FK to RELATIONALISATION_RUN: the run that projected this row.',
    artifact_sha256         varchar(64)   not null
        comment 'SHA-256 of the source artifact bytes.',
    constraint pk_raw_openings primary key (artifact_id, source_json_path),
    constraint fk_openings_artifact foreign key (artifact_id)
        references EXTRACTION_ARTIFACT_REGISTRY (artifact_id),
    constraint fk_openings_run foreign key (run_id)
        references RELATIONALISATION_RUN (run_id)
    -- parent_hardware_set_ref -> (artifact_id, hardware_set_ref) of RAW_HW_SETS
    -- is validated by dbt tests: hardware_set_ref is a duplicable business key,
    -- so no UNIQUE constraint exists to hang a declared FK on.
)
comment = 'V1 relational contract v1.0.0: one row per tagged opening occurrence per artifact.';
