-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.
{{ config(materialized='table', transient=true, alias=rel_candidate_alias('candidate_hw_sets'), static_analysis='off') }}
with sets as ({{ rel_sets() }})
select
    (s.artifact_id)::VARCHAR as artifact_id,
    ('/hardware_sets/' || s.set_index::varchar)::VARCHAR as source_json_path,
    (s.set_index)::NUMBER(38,0) as set_ordinal,
    (s.set_obj:hardware_set_ref)::VARCHAR as hardware_set_ref,
    (s.set_obj:hardware_set_label)::VARCHAR as hardware_set_label,
    (iff(is_null_value(s.set_obj:description), null, s.set_obj:description))::VARCHAR as description,
    (iff(is_null_value(s.set_obj:fire_rating_raw), null, s.set_obj:fire_rating_raw))::VARCHAR as fire_rating_raw,
    (iff(is_null_value(s.set_obj:quantity_basis), null, s.set_obj:quantity_basis))::VARCHAR as quantity_basis,
    (iff(is_null_value(s.set_obj:operational_description), null, s.set_obj:operational_description))::VARCHAR as operational_description,
    (iff(is_null_value(s.set_obj:notes), null, s.set_obj:notes))::VARCHAR as notes,
    (s.set_obj:source:page_numbers)::ARRAY as source_page_numbers,
    (s.set_obj:source:raw_text)::VARCHAR as source_raw_text,
    (s.run_id)::VARCHAR as run_id,
    (s.artifact_sha256)::VARCHAR(64) as artifact_sha256
from sets s
