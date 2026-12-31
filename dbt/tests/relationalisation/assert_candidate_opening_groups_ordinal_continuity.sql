-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.
-- Ordinals form a contiguous zero-based sequence per parent array.
with bounds as (
    select artifact_id,
           count(*) as rows_present,
           count(distinct group_ordinal) as distinct_ordinals,
           min(group_ordinal) as first_ordinal,
           max(group_ordinal) as last_ordinal
    from {{ ref('candidate_opening_groups') }}
    group by artifact_id, regexp_replace(source_json_path, '/opening_groups/[^/]+$', '')
)
select *
from bounds
where first_ordinal != 0
   or rows_present != distinct_ordinals
   or rows_present != last_ordinal + 1
