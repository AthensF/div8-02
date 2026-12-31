-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.
-- Accepted values preserved verbatim; null is always permitted.
select artifact_id, source_json_path
from {{ ref('candidate_hw_sets') }}
where (quantity_basis is not null and quantity_basis not in ('PER_OPENING', 'PER_SET'))
