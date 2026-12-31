-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.
-- Occurrence-level primary key uniqueness.
select artifact_id, source_json_path, count(*) as occurrences
from {{ ref('candidate_component_lines') }}
group by artifact_id, source_json_path
having count(*) > 1
