-- Read-only. Run before setup or publication. One READY row identifies the raw run to use.
set mart_artifact = 'b630e9084d1fb9568f2721a606ade4af12a774df4378518478a7f89a7b55fb7f_canonical_ab6af04bc3c29dd58a34e8f0400d6074d9f922dbfac4a1463d798f7c97685ffa';

select current_role() as role_name, current_warehouse() as warehouse_name;

with raw as (
    select 'SET' as entity, run_id, artifact_sha256, count(*) as row_count
    from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RAW_HW_SETS
    where artifact_id = $mart_artifact group by run_id, artifact_sha256
    union all
    select 'OPENING', run_id, artifact_sha256, count(*)
    from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RAW_OPENINGS
    where artifact_id = $mart_artifact group by run_id, artifact_sha256
    union all
    select 'GROUP', run_id, artifact_sha256, count(*)
    from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RAW_OPENING_GROUPS
    where artifact_id = $mart_artifact group by run_id, artifact_sha256
    union all
    select 'LINE', run_id, artifact_sha256, count(*)
    from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RAW_COMPONENT_LINES
    where artifact_id = $mart_artifact group by run_id, artifact_sha256
), ownership as (
    select count(distinct run_id) as owner_count, min(run_id) as owner_run_id,
           count(distinct artifact_sha256) as sha_count, min(artifact_sha256) as owner_sha,
           sum(iff(entity = 'SET', row_count, 0)) as sets,
           sum(iff(entity = 'OPENING', row_count, 0)) as openings,
           sum(iff(entity = 'GROUP', row_count, 0)) as opening_groups,
           sum(iff(entity = 'LINE', row_count, 0)) as component_lines
    from raw
), eligible as (
    select a.artifact_id, r.run_id
    from ownership o
    join BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.EXTRACTION_ARTIFACT_REGISTRY a
      on a.artifact_id = $mart_artifact and a.artifact_sha256 = o.owner_sha
    join BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.EXTRACTION_ARTIFACT_REGISTRY p
      on p.artifact_id = a.parent_artifact_id and p.artifact_sha256 = a.raw_artifact_sha256
     and p.artifact_kind = 'raw' and p.source_kind = 'document'
    join BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_RUN r
      on r.artifact_id = a.artifact_id and r.artifact_sha256 = a.artifact_sha256
     and r.run_id = o.owner_run_id
    where o.owner_count = 1 and o.sha_count = 1
      and a.artifact_kind = 'canonical' and a.source_kind = 'document'
      and a.canonical_derivation_id is not null
      and r.status = 'succeeded' and r.finished_at is not null
      and o.sets = r.input_hw_set_count and o.sets = r.output_hw_set_rows
      and o.openings = r.input_opening_count and o.openings = r.output_opening_rows
      and o.opening_groups = r.input_opening_group_count
      and o.opening_groups = r.output_opening_group_rows
      and o.component_lines = r.input_component_line_count
      and o.component_lines = r.output_component_line_rows
)
select iff((select count(*) from eligible) = 1
           and owner_sha = '9586adafc4ba4cf5e9d12b52346bc727bbe5b6944c2e5c3ecc8f6639d09e50e6'
           and sets = 90 and openings = 426 and opening_groups = 26 and component_lines = 731,
           'READY', 'STOP') as preflight,
       owner_run_id, owner_sha, owner_count, sha_count,
       sets, openings, opening_groups, component_lines
from ownership;
