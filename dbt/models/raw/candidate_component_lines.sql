-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.
{{ config(materialized='table', transient=true, alias=rel_candidate_alias('candidate_component_lines'), static_analysis='off') }}
with sets as ({{ rel_sets() }})
select
    (s.artifact_id)::VARCHAR as artifact_id,
    ('/hardware_sets/' || s.set_index::varchar || '/component_lines/' || c.index::varchar)::VARCHAR as source_json_path,
    (c.index)::NUMBER(38,0) as line_ordinal,
    (s.set_obj:hardware_set_ref)::VARCHAR as parent_hardware_set_ref,
    (c.value:hardware_set_ref)::VARCHAR as hardware_set_ref,
    (iff(is_null_value(c.value:quantity), null, c.value:quantity))::NUMBER(38,10) as quantity,
    (iff(is_null_value(c.value:quantity_unit), null, c.value:quantity_unit))::VARCHAR as quantity_unit,
    (iff(is_null_value(c.value:component_description), null, c.value:component_description))::VARCHAR as component_description,
    (iff(is_null_value(c.value:manufacturer), null, c.value:manufacturer))::VARCHAR as manufacturer,
    (iff(is_null_value(c.value:product_code), null, c.value:product_code))::VARCHAR as product_code,
    (iff(is_null_value(c.value:product_specification), null, c.value:product_specification))::VARCHAR as product_specification,
    (iff(is_null_value(c.value:size), null, c.value:size))::VARCHAR as size,
    (iff(is_null_value(c.value:finish), null, c.value:finish))::VARCHAR as finish,
    (iff(is_null_value(c.value:provided_by), null, c.value:provided_by))::VARCHAR as provided_by,
    (iff(is_null_value(c.value:notes), null, c.value:notes))::VARCHAR as notes,
    (c.value:source:page_numbers)::ARRAY as source_page_numbers,
    (c.value:source:raw_text)::VARCHAR as source_raw_text,
    (s.run_id)::VARCHAR as run_id,
    (s.artifact_sha256)::VARCHAR(64) as artifact_sha256
from sets s, lateral flatten(input => s.set_obj:component_lines) c
