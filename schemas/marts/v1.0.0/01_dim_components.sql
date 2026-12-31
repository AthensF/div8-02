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
