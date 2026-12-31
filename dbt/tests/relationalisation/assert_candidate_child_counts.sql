-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.
with sets as ({{ rel_sets() }})
select s.set_index, 'openings' as collection
from sets s left join {{ ref('candidate_openings') }} c
  on regexp_replace(c.source_json_path, '/openings/[^/]+$', '') = '/hardware_sets/' || s.set_index
group by s.set_index, array_size(s.set_obj:openings)
having count(c.source_json_path) <> array_size(s.set_obj:openings)
union all
select s.set_index, 'opening_groups' as collection
from sets s left join {{ ref('candidate_opening_groups') }} c
  on regexp_replace(c.source_json_path, '/opening_groups/[^/]+$', '') = '/hardware_sets/' || s.set_index
group by s.set_index, array_size(s.set_obj:opening_groups)
having count(c.source_json_path) <> array_size(s.set_obj:opening_groups)
union all
select s.set_index, 'component_lines' as collection
from sets s left join {{ ref('candidate_component_lines') }} c
  on regexp_replace(c.source_json_path, '/component_lines/[^/]+$', '') = '/hardware_sets/' || s.set_index
group by s.set_index, array_size(s.set_obj:component_lines)
having count(c.source_json_path) <> array_size(s.set_obj:component_lines)
