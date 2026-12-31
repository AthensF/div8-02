-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.
-- Accepted values preserved verbatim; null is always permitted.
select artifact_id, source_json_path
from {{ ref('candidate_openings') }}
where (opening_type is not null and opening_type not in ('SINGLE', 'PAIR', 'DOUBLE', 'OTHER'))
