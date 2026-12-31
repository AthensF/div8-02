-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.
-- Every candidate row carries exactly the selected run lineage.
select artifact_id, source_json_path
from {{ ref('candidate_component_lines') }}
where artifact_id != '{{ rel_artifact_id() }}'
   or run_id != '{{ rel_run_id() }}'
   or artifact_sha256 != '{{ rel_artifact_sha256() }}'
