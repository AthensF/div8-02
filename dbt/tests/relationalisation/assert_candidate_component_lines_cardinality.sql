-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.
-- Output rows reconcile with the verified input cardinality on the run.
with actual as (
    select count(*) as rows_written
    from {{ ref('candidate_component_lines') }}
),
expected as (
    select max(input_component_line_count) as expected_rows, count(*) as attempts
    from {{ rel_run_table() }}
    where run_id = '{{ rel_run_id() }}'
      and artifact_id = '{{ rel_artifact_id() }}'
)
select actual.rows_written, expected.expected_rows
from actual, expected
where expected.attempts <> 1 or expected.expected_rows is null
   or actual.rows_written != expected.expected_rows
