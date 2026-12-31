-- Run before and after a failure drill. Compare the entire result, including run IDs.
use schema BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV;
set artifact = 'fixture_gold_bridgeport_v1';

with snapshot as (
    select 'sets' as entity, count(*) as n, count(distinct source_json_path) as paths,
           hash_agg(*) as fingerprint, min(run_id) as first_run, max(run_id) as last_run
    from RAW_HW_SETS where artifact_id = $artifact
    union all
    select 'openings', count(*), count(distinct source_json_path), hash_agg(*), min(run_id), max(run_id)
    from RAW_OPENINGS where artifact_id = $artifact
    union all
    select 'groups', count(*), count(distinct source_json_path), hash_agg(*), min(run_id), max(run_id)
    from RAW_OPENING_GROUPS where artifact_id = $artifact
    union all
    select 'lines', count(*), count(distinct source_json_path), hash_agg(*), min(run_id), max(run_id)
    from RAW_COMPONENT_LINES where artifact_id = $artifact
), latest as (
    select run_id,
           object_construct('sets', input_hw_set_count, 'openings', input_opening_count,
                            'groups', input_opening_group_count, 'lines', input_component_line_count) as inputs,
           object_construct('sets', output_hw_set_rows, 'openings', output_opening_rows,
                            'groups', output_opening_group_rows, 'lines', output_component_line_rows) as outputs
    from RELATIONALISATION_RUN where artifact_id = $artifact and status = 'succeeded'
    qualify row_number() over (order by finished_at desc) = 1
)
select s.*, r.run_id, get(r.inputs, s.entity)::integer as expected, get(r.outputs, s.entity)::integer as reported,
       coalesce(s.n = expected and s.n = reported and s.paths = s.n
           and (s.n = 0 or (s.first_run = r.run_id and s.last_run = r.run_id)), false) as reconciled
from snapshot s left join latest r on true order by s.entity;

-- Positional integrity. Expect no rows, even when two sets share a business ref.
with children as (
    select source_json_path, parent_hardware_set_ref, run_id from RAW_OPENINGS where artifact_id = $artifact
    union all
    select source_json_path, parent_hardware_set_ref, run_id from RAW_OPENING_GROUPS where artifact_id = $artifact
    union all
    select source_json_path, parent_hardware_set_ref, run_id from RAW_COMPONENT_LINES where artifact_id = $artifact
)
select c.* from children c left join RAW_HW_SETS s
  on s.artifact_id = $artifact and s.run_id = c.run_id
 and s.source_json_path = regexp_replace(c.source_json_path, '/[^/]+/[0-9]+$', '')
where s.source_json_path is null or s.hardware_set_ref <> c.parent_hardware_set_ref;

-- Gold-specific per-set reconciliation, including empty arrays. Expect no rows.
with expected as (
    select '/hardware_sets/' || f.index::varchar as pointer, array_size(f.value:openings) as openings,
           array_size(f.value:opening_groups) as grouped, array_size(f.value:component_lines) as components
    from @STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_FIXTURE_STAGE/40ddb40038f84422399938540229124406a8b43133a33d17e5a45b5bc30f6d71/hardware_schedule.json
       (file_format => 'STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_JSON') s,
       lateral flatten(input => s.$1:hardware_sets) f
), occurrences as (
    select source_json_path as pointer, 'set' as kind from RAW_HW_SETS where artifact_id = $artifact
    union all
    select regexp_replace(source_json_path, '/openings/[0-9]+$', ''), 'opening' from RAW_OPENINGS where artifact_id = $artifact
    union all
    select regexp_replace(source_json_path, '/opening_groups/[0-9]+$', ''), 'group' from RAW_OPENING_GROUPS where artifact_id = $artifact
    union all
    select regexp_replace(source_json_path, '/component_lines/[0-9]+$', ''), 'line' from RAW_COMPONENT_LINES where artifact_id = $artifact
), actual as (
    select pointer, sum(iff(kind='set',1,0)) as sets, sum(iff(kind='opening',1,0)) as openings,
           sum(iff(kind='group',1,0)) as grouped, sum(iff(kind='line',1,0)) as components
    from occurrences group by pointer
)
select e.*, a.* from expected e full outer join actual a on e.pointer = a.pointer
where $artifact = 'fixture_gold_bridgeport_v1' and
      (e.pointer is null or a.pointer is null or a.sets <> 1 or e.openings <> a.openings
       or e.grouped <> a.grouped or e.components <> a.components);
