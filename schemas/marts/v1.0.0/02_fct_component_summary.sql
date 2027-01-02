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
