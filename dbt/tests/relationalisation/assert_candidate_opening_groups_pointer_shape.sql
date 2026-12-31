-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.
-- Source JSON paths are zero-based RFC 6901 array pointers of the right shape.
select artifact_id, source_json_path
from {{ ref('candidate_opening_groups') }}
where not regexp_like(source_json_path, '^/hardware_sets/[0-9]+/opening_groups/[0-9]+$')
   or group_ordinal::varchar != regexp_replace(source_json_path, '^.*/', '')
