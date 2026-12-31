-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.
-- Ordinals form a contiguous zero-based sequence per parent array.
with bounds as (
    select artifact_id,
           count(*) as rows_present,
           count(distinct line_ordinal) as distinct_ordinals,
           min(line_ordinal) as first_ordinal,
           max(line_ordinal) as last_ordinal
    from {{ ref('candidate_component_lines') }}
    group by artifact_id, regexp_replace(source_json_path, '/component_lines/[^/]+$', '')
)
select *
from bounds
where first_ordinal != 0
   or rows_present != distinct_ordinals
   or rows_present != last_ordinal + 1
