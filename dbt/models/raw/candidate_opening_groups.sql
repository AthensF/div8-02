-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.
{{ config(materialized='table', transient=true, alias=rel_candidate_alias('candidate_opening_groups'), static_analysis='off') }}
with sets as ({{ rel_sets() }})
select
    (s.artifact_id)::VARCHAR as artifact_id,
    ('/hardware_sets/' || s.set_index::varchar || '/opening_groups/' || c.index::varchar)::VARCHAR as source_json_path,
    (c.index)::NUMBER(38,0) as group_ordinal,
    (s.set_obj:hardware_set_ref)::VARCHAR as parent_hardware_set_ref,
    (c.value:item_ref)::VARCHAR as item_ref,
    (iff(is_null_value(c.value:quantity), null, c.value:quantity))::NUMBER(38,10) as quantity,
    (c.value:group_type)::VARCHAR as group_type,
    (iff(is_null_value(c.value:range_raw), null, c.value:range_raw))::VARCHAR as range_raw,
    (iff(is_null_value(c.value:description), null, c.value:description))::VARCHAR as description,
    (iff(is_null_value(c.value:handing), null, c.value:handing))::VARCHAR as handing,
    (iff(is_null_value(c.value:door_material), null, c.value:door_material))::VARCHAR as door_material,
    (iff(is_null_value(c.value:frame_material), null, c.value:frame_material))::VARCHAR as frame_material,
    (iff(is_null_value(c.value:dimensions:width), null, c.value:dimensions:width))::NUMBER(38,10) as dim_width,
    (iff(is_null_value(c.value:dimensions:leaf_widths), null, c.value:dimensions:leaf_widths))::ARRAY as dim_leaf_widths,
    (iff(is_null_value(c.value:dimensions:height), null, c.value:dimensions:height))::NUMBER(38,10) as dim_height,
    (iff(is_null_value(c.value:dimensions:thickness), null, c.value:dimensions:thickness))::NUMBER(38,10) as dim_thickness,
    (iff(is_null_value(c.value:dimensions:unit), null, c.value:dimensions:unit))::VARCHAR as dim_unit,
    (iff(is_null_value(c.value:dimensions:raw_text), null, c.value:dimensions:raw_text))::VARCHAR as dim_raw_text,
    (c.value:source:page_numbers)::ARRAY as source_page_numbers,
    (c.value:source:raw_text)::VARCHAR as source_raw_text,
    (s.run_id)::VARCHAR as run_id,
    (s.artifact_sha256)::VARCHAR(64) as artifact_sha256
from sets s, lateral flatten(input => s.set_obj:opening_groups) c
