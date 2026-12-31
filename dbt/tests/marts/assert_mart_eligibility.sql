with selected as ({{ mart_scope() }})
select 1 as invalid_scope where (select count(*) from selected) <> 1
   or (select count(*) from {{ ref('fct_component_summary') }}) <> (
       select count(*) from (
           select artifact_id, component_id, unit_bucket
           from {{ ref('fct_component_summary') }}
           group by artifact_id, component_id, unit_bucket))
   or (select coalesce(sum(component_line_count),0) from {{ ref('fct_component_summary') }}) <> (
       select count(*) from {{ source('relationalisation', 'raw_component_lines') }} l
       join selected s on s.artifact_id=l.artifact_id and s.run_id=l.run_id
                      and s.artifact_sha256=l.artifact_sha256)
