-- Snowflake target tables. PK, UNIQUE and FK constraints on standard tables
-- are informational; the Python transformer validates the exported rows.
CREATE TABLE IF NOT EXISTS hardware_sets (
    hardware_set_id VARCHAR NOT NULL,
    hardware_set_ref VARCHAR NOT NULL,
    hardware_set_label VARCHAR NOT NULL,
    description VARCHAR,
    fire_rating_raw VARCHAR,
    quantity_basis VARCHAR,
    operational_description VARCHAR,
    notes VARCHAR,
    project_id VARCHAR NOT NULL,
    document_ref VARCHAR NOT NULL,
    document_revision VARCHAR,
    snapshot_id VARCHAR NOT NULL,
    extraction_run_id VARCHAR,
    source_json_path VARCHAR NOT NULL,
    source_page_numbers ARRAY NOT NULL,
    source_raw_text VARCHAR NOT NULL,
    PRIMARY KEY (hardware_set_id),
    UNIQUE (snapshot_id, hardware_set_ref)
);

CREATE TABLE IF NOT EXISTS openings (
    opening_id VARCHAR NOT NULL,
    hardware_set_id VARCHAR NOT NULL,
    record_kind VARCHAR NOT NULL,
    opening_tag VARCHAR,
    item_ref VARCHAR,
    group_type VARCHAR,
    range_raw VARCHAR,
    group_quantity DECFLOAT,
    description VARCHAR,
    opening_type VARCHAR,
    handing VARCHAR,
    door_material VARCHAR,
    frame_material VARCHAR,
    notes VARCHAR,
    dimension_width DECFLOAT,
    dimension_leaf_widths ARRAY,
    dimension_height DECFLOAT,
    dimension_thickness DECFLOAT,
    dimension_unit VARCHAR,
    dimension_raw_text VARCHAR,
    project_id VARCHAR NOT NULL,
    document_ref VARCHAR NOT NULL,
    document_revision VARCHAR,
    snapshot_id VARCHAR NOT NULL,
    extraction_run_id VARCHAR,
    source_json_path VARCHAR NOT NULL,
    source_page_numbers ARRAY NOT NULL,
    source_raw_text VARCHAR NOT NULL,
    PRIMARY KEY (opening_id),
    UNIQUE (snapshot_id, source_json_path),
    FOREIGN KEY (hardware_set_id) REFERENCES hardware_sets (hardware_set_id)
);

CREATE TABLE IF NOT EXISTS components (
    component_id VARCHAR NOT NULL,
    identity_status VARCHAR NOT NULL,
    manufacturer VARCHAR,
    product_code VARCHAR,
    finish VARCHAR,
    size VARCHAR,
    product_specification VARCHAR,
    quantity DECFLOAT,
    PRIMARY KEY (component_id)
);

CREATE TABLE IF NOT EXISTS component_lines (
    component_line_id VARCHAR NOT NULL,
    hardware_set_id VARCHAR NOT NULL,
    component_id VARCHAR NOT NULL,
    line_ordinal NUMBER(38, 0) NOT NULL,
    hardware_set_ref VARCHAR NOT NULL,
    quantity DECFLOAT,
    quantity_unit VARCHAR,
    component_description VARCHAR,
    manufacturer VARCHAR,
    product_code VARCHAR,
    finish VARCHAR,
    size VARCHAR,
    product_specification VARCHAR,
    provided_by VARCHAR,
    notes VARCHAR,
    quantity_basis VARCHAR,
    project_id VARCHAR NOT NULL,
    document_ref VARCHAR NOT NULL,
    document_revision VARCHAR,
    snapshot_id VARCHAR NOT NULL,
    extraction_run_id VARCHAR,
    source_json_path VARCHAR NOT NULL,
    source_page_numbers ARRAY NOT NULL,
    source_raw_text VARCHAR NOT NULL,
    PRIMARY KEY (component_line_id),
    UNIQUE (hardware_set_id, line_ordinal),
    FOREIGN KEY (hardware_set_id) REFERENCES hardware_sets (hardware_set_id),
    FOREIGN KEY (component_id) REFERENCES components (component_id)
);

-- Landing-file format only; no stage, COPY, or deployment is performed here.
CREATE FILE FORMAT IF NOT EXISTS div08_csv
    TYPE = CSV
    SKIP_HEADER = 1
    FIELD_OPTIONALLY_ENCLOSED_BY = '"'
    ESCAPE_UNENCLOSED_FIELD = NONE
    NULL_IF = ('\\N')
    EMPTY_FIELD_AS_NULL = FALSE
    TRIM_SPACE = FALSE
    MULTI_LINE = TRUE
    ENCODING = 'UTF8';
