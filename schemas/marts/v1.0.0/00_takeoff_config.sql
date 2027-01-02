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
