-- ============================================================================
-- 04_inspect_runs.sql — relationalisation run history and failure inspection
-- ============================================================================

use database BOOTCAMP;
use schema STUDENT_MOMO98_DIV8_REL_DEV;

-- All runs, newest first: status, counts, invocation lineage.
select run_id, artifact_id, artifact_sha256, status, error_code,
       input_hw_set_count, input_opening_count,
       input_opening_group_count, input_component_line_count,
       output_hw_set_rows, output_opening_rows,
       output_opening_group_rows, output_component_line_rows,
       relational_schema_version, git_sha, dbt_invocation_id, runner,
       started_at, finished_at,
       datediff('second', started_at, finished_at) as elapsed_seconds
from RELATIONALISATION_RUN
order by started_at desc;

-- Failed attempts with their sanitized error codes.
select run_id, artifact_id, error_code, started_at, finished_at
from RELATIONALISATION_RUN
where status = 'failed'
order by started_at desc;

-- Attempts stuck in running (interrupted before finalisation).
select run_id, artifact_id, runner, started_at
from RELATIONALISATION_RUN
where status = 'running'
order by started_at;

-- Input vs output reconciliation for successful runs.
select run_id, artifact_id,
       input_hw_set_count, output_hw_set_rows,
       input_opening_count, output_opening_rows,
       input_opening_group_count, output_opening_group_rows,
       input_component_line_count, output_component_line_rows
from RELATIONALISATION_RUN
where status = 'succeeded'
  and (input_hw_set_count != output_hw_set_rows
    or input_opening_count != output_opening_rows
    or input_opening_group_count != output_opening_group_rows
    or input_component_line_count != output_component_line_rows);
-- Expected: zero rows. Any row here is a reconciliation breach.
