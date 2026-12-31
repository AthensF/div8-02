-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.
-- Parent integrity: the enclosing set occurrence exists and its business
-- reference matches the positional parent_hardware_set_ref carried by the child.
with parents as (
    select artifact_id, source_json_path, hardware_set_ref
    from {{ ref('candidate_hw_sets') }}
),
children as (
    select artifact_id, source_json_path, parent_hardware_set_ref,
           regexp_replace(source_json_path, '/component_lines/[^/]+$', '') as parent_path
    from {{ ref('candidate_component_lines') }}
)
select children.artifact_id, children.source_json_path
from children
left join parents
  on parents.artifact_id = children.artifact_id
 and parents.source_json_path = children.parent_path
where parents.source_json_path is null
   or parents.hardware_set_ref != children.parent_hardware_set_ref
