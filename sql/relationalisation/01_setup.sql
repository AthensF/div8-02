-- ============================================================================
-- 01_setup.sql — V1 relationalisation development sandbox (REVIEW BEFORE RUN)
--
-- GENERATED WORKSHEET: the six table definitions between the generated
-- markers are verbatim copies of schemas/relational/v1.0.0/. Regenerate with:
--   .venv/bin/python -m relationalisation.generate_setup_sql
--
-- Fresh install only. The block stops on collision. Snowflake DDL commits
-- individually: inspect any partial install, never use this as a migration.
-- ============================================================================

-- 1. Select the approved setup role and warehouse in Snowsight first.
select current_role(), current_warehouse();
use secondary roles none;
use database BOOTCAMP;

-- 2. Preflight: these schemas must not already exist with other content.
show schemas like 'STUDENT_MOMO98_DIV8_REL_DEV' in database BOOTCAMP;
show schemas like 'STUDENT_MOMO98_DIV8_REL_WAP_DEV' in database BOOTCAMP;

-- 3. Isolated schemas: published contract tables vs dbt candidate scratch.
execute immediate $$
declare
    collisions integer;
    occupied exception (-20001, 'Sandbox already exists or context is incorrect. Stop and inspect.');
begin
    select count(*) into :collisions from BOOTCAMP.information_schema.schemata
    where schema_name in ('STUDENT_MOMO98_DIV8_REL_DEV', 'STUDENT_MOMO98_DIV8_REL_WAP_DEV');
    if (collisions <> 0 or current_database() <> 'BOOTCAMP' or current_warehouse() is null) then
        raise occupied;
    end if;
create schema BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV
    comment = 'V1 relationalisation development: six DDL-owned contract tables';
create schema BOOTCAMP.STUDENT_MOMO98_DIV8_REL_WAP_DEV
    comment = 'V1 relationalisation development: transient run-scoped dbt candidates only';

-- 4. Fixture-only stage for explicitly approved development fixtures.
--    Production document artifacts are never uploaded here; they are read
--    from the upstream extraction stage.
create stage BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_FIXTURE_STAGE
    comment = 'V1 relationalisation development fixtures: content-addressed hardware schedules';

-- 5. JSON file format for direct stage reads in the candidate models.
create file format BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_JSON
    type = json multi_line = true strip_null_values = false allow_duplicate = false
    comment = 'V1 relationalisation: hardware schedule stage reads';

-- 6. The six authoritative contract tables, verbatim from the versioned DDL.
use schema BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV;

-- >>> generated from schemas/relational/v1.0.0/01_artifact_registry.sql — do not edit inline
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
-- BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV for development fixtures).
-- Snowflake standard tables enforce NOT NULL and CHECK, not PK/FK.
-- IF NOT EXISTS covers initial creation only — schema changes after release
-- must land via schemas/relational/migrations/, never by editing this file.
-- ============================================================================

create table if not exists EXTRACTION_ARTIFACT_REGISTRY (
    artifact_id               varchar       not null
        comment 'Raw extraction ID, parent-scoped canonical derivation or namespaced development fixture ID.',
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
        comment 'Downloaded artifact byte count, not the stage LIST size.',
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
-- <<< end 01_artifact_registry.sql

-- >>> generated from schemas/relational/v1.0.0/02_relationalisation_run.sql — do not edit inline
-- ============================================================================
-- V1 Relational Schema Contract — version 1.0.0
-- File:  02_relationalisation_run.sql
-- Table: RELATIONALISATION_RUN
-- Grain: one row per relationalisation run (one attempt to project one
--        artifact into the RAW_* tables).
--
-- Records each run independently: input artifact identity and hash, code
-- lineage, execution status, timestamps, and — separately — the input JSON
-- cardinalities and the output relational row counts. Counts are structural
-- and operational metadata, not extracted domain facts.
--
-- Snowflake does not enforce PK/FK constraints; dbt tests enforce them.
-- ============================================================================

create table if not exists RELATIONALISATION_RUN (
    run_id                     varchar       not null
        comment 'Unique relationalisation run identity.',
    artifact_id                varchar       not null
        comment 'Artifact projected in this run; FK to EXTRACTION_ARTIFACT_REGISTRY.',
    artifact_sha256            varchar(64)   not null
        comment 'Expected registered SHA-256, recorded before verification so mismatches are auditable.',
    relational_schema_version  varchar       not null
        comment 'Relational contract version applied by this run, e.g. 1.0.0.',
    extraction_schema_version  varchar       null
        comment 'Extraction schema version read off the artifact.',
    git_sha                    varchar       null
        comment 'Repository commit of the relationalisation code.',
    dbt_invocation_id          varchar       null
        comment 'dbt invocation_id when the run executes under dbt.',
    runner                     varchar       null
        comment 'Executing entry point, e.g. dbt run-operation or a manual script.',
    input_hw_set_count         number(38,0)  null
        comment 'Structural input count: length of /hardware_sets in the source JSON.',
    input_opening_count        number(38,0)  null
        comment 'Structural input count: sum of openings array lengths.',
    input_opening_group_count  number(38,0)  null
        comment 'Structural input count: sum of opening_groups array lengths.',
    input_component_line_count number(38,0)  null
        comment 'Structural input count: sum of component_lines array lengths.',
    output_hw_set_rows         number(38,0)  null
        comment 'Rows written to RAW_HW_SETS by this run.',
    output_opening_rows        number(38,0)  null
        comment 'Rows written to RAW_OPENINGS by this run.',
    output_opening_group_rows  number(38,0)  null
        comment 'Rows written to RAW_OPENING_GROUPS by this run.',
    output_component_line_rows number(38,0)  null
        comment 'Rows written to RAW_COMPONENT_LINES by this run.',
    status                     varchar       not null
        comment 'running | succeeded | failed.',
    error_code                 varchar       null
        comment 'Sanitized failure code when status = failed.',
    started_at                 timestamp_tz  not null,
    finished_at                timestamp_tz  null,
    constraint pk_relationalisation_run primary key (run_id),
    constraint fk_run_artifact foreign key (artifact_id)
        references EXTRACTION_ARTIFACT_REGISTRY (artifact_id)
)
comment = 'V1 relational contract v1.0.0: one row per relationalisation run; input cardinalities and output row counts recorded separately.';
-- <<< end 02_relationalisation_run.sql

-- >>> generated from schemas/relational/v1.0.0/03_raw_hw_sets.sql — do not edit inline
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
-- <<< end 03_raw_hw_sets.sql

-- >>> generated from schemas/relational/v1.0.0/04_raw_openings.sql — do not edit inline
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
-- <<< end 04_raw_openings.sql

-- >>> generated from schemas/relational/v1.0.0/05_raw_opening_groups.sql — do not edit inline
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
-- <<< end 05_raw_opening_groups.sql

-- >>> generated from schemas/relational/v1.0.0/06_raw_component_lines.sql — do not edit inline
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
-- <<< end 06_raw_component_lines.sql
end;
$$;

-- 7. Verification: exactly these six tables, nothing else.
show tables in schema BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV;

select table_name, table_type
from BOOTCAMP.information_schema.tables
where table_schema = 'STUDENT_MOMO98_DIV8_REL_DEV'
order by table_name;

-- Column shape cross-check for one entity table (repeat per table as needed):
select ordinal_position, column_name, data_type, is_nullable
from BOOTCAMP.information_schema.columns
where table_schema = 'STUDENT_MOMO98_DIV8_REL_DEV' and table_name = 'RAW_COMPONENT_LINES'
order by ordinal_position;
