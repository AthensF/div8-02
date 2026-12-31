-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.
-- Fails when any contract-required column is null in the candidate.
select artifact_id, source_json_path
from {{ ref('candidate_opening_groups') }}
where artifact_id is null
    or source_json_path is null
    or group_ordinal is null
    or parent_hardware_set_ref is null
    or item_ref is null
    or group_type is null
    or source_page_numbers is null
    or source_raw_text is null
    or run_id is null
    or artifact_sha256 is null
