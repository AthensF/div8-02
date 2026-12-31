-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.
{{ config(severity='warn') }}
-- These are source facts; failure to preserve one of them is blocking in the independent audit.
select 'duplicate_set_ref' as issue, hardware_set_ref as detail
from {{ ref('candidate_hw_sets') }} group by hardware_set_ref having count(*) > 1
union all
select 'duplicate_opening_tag', opening_tag
from {{ ref('candidate_openings') }} group by opening_tag having count(*) > 1
union all
select 'duplicate_group_ref', item_ref
from {{ ref('candidate_opening_groups') }}
group by regexp_replace(source_json_path, '/opening_groups/[0-9]+$', ''), item_ref having count(*) > 1
union all
select 'component_ref_mismatch', source_json_path from {{ ref('candidate_component_lines') }}
where hardware_set_ref <> parent_hardware_set_ref
union all
select 'opening_ref_mismatch', source_json_path from {{ ref('candidate_openings') }}
where not array_contains(parent_hardware_set_ref::variant, hardware_set_refs)
