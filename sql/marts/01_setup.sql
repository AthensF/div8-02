use database BOOTCAMP;
create schema if not exists STUDENT_MOMO98_DIV8_MART_DEV;
use schema STUDENT_MOMO98_DIV8_MART_DEV;

create table if not exists TAKEOFF_CONFIG (
    artifact_id varchar not null,
    config_revision_id varchar not null,
    revision_number number(38,0) not null,
    scope_key varchar not null,
    quantity_basis_override varchar null,
    quantity_unit_override varchar null,
    reason varchar not null,
    configured_by varchar not null,
    configured_at timestamp_tz not null,
    activated_at timestamp_tz null,
    revision_sha256 varchar(64) not null,
    constraint pk_takeoff_config primary key (artifact_id, config_revision_id, scope_key),
    constraint fk_takeoff_artifact foreign key (artifact_id)
        references BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.EXTRACTION_ARTIFACT_REGISTRY (artifact_id),
    constraint chk_takeoff_basis check (quantity_basis_override in ('PER_SET','PER_OPENING')),
    constraint chk_takeoff_scope check (scope_key = 'ARTIFACT' or regexp_like(scope_key, '^/hardware_sets/(0|[1-9][0-9]*)$'))
);

create table if not exists DIM_COMPONENTS (
    component_id varchar not null,
    component_description varchar null,
    manufacturer varchar null,
    product_code varchar null,
    product_specification varchar null,
    size varchar null,
    finish varchar null,
    identity_status varchar not null,
    identity_scope_artifact_id varchar not null,
    identity_rule_version varchar not null,
    constraint pk_dim_components primary key (component_id),
    constraint fk_component_artifact foreign key (identity_scope_artifact_id)
        references BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.EXTRACTION_ARTIFACT_REGISTRY (artifact_id),
    constraint chk_identity_status check (identity_status in ('MODEL_BACKED','PROVISIONAL','UNRESOLVED'))
);

create table if not exists FCT_COMPONENT_SUMMARY (
    artifact_id varchar not null,
    component_id varchar not null,
    unit_bucket varchar not null,
    quantity_unit varchar null,
    takeoff_quantity number(38,10) null,
    quantity_status varchar not null,
    hardware_set_count number(38,0) not null,
    component_line_count number(38,0) not null,
    valid_contribution_count number(38,0) not null,
    override_conflict_count number(38,0) not null,
    quantity_reason varchar null,
    source_relational_run_id varchar not null,
    artifact_sha256 varchar(64) not null,
    identity_rule_version varchar not null,
    quantity_rule_version varchar not null,
    config_revision_id varchar not null,
    config_revision_sha256 varchar(64) null,
    constraint pk_fct_component_summary primary key (artifact_id, component_id, unit_bucket),
    constraint fk_summary_component foreign key (component_id) references DIM_COMPONENTS (component_id),
    constraint fk_summary_artifact foreign key (artifact_id)
        references BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.EXTRACTION_ARTIFACT_REGISTRY (artifact_id),
    constraint fk_summary_run foreign key (source_relational_run_id)
        references BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_RUN (run_id),
    constraint chk_quantity_status check (quantity_status in ('COMPLETE','PARTIAL','UNKNOWN'))
);
