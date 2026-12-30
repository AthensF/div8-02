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
        comment 'SHA-256 of the staged bytes observed at run start; reconciled against the registry value.',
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
