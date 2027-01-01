-- Read-only. Inspect setup metadata first; run the data checks after gated publication.
set mart_artifact = 'b630e9084d1fb9568f2721a606ade4af12a774df4378518478a7f89a7b55fb7f_canonical_ab6af04bc3c29dd58a34e8f0400d6074d9f922dbfac4a1463d798f7c97685ffa';
-- Update if the reviewed PER_SET / EA configuration changes.
set mart_revision = '38A4EF63E2F2838CF3565EA4ACCD0316';

-- Expect three non-transient base tables. No rows means missing or not visible to this role.
select table_name, table_type, is_transient
from BOOTCAMP.information_schema.tables
where table_schema = 'STUDENT_MOMO98_DIV8_MART_DEV'
  and table_name in ('TAKEOFF_CONFIG', 'DIM_COMPONENTS', 'FCT_COMPONENT_SUMMARY')
order by table_name;

select table_name, ordinal_position, column_name, data_type,
       numeric_precision, numeric_scale, is_nullable
from BOOTCAMP.information_schema.columns
where table_schema = 'STUDENT_MOMO98_DIV8_MART_DEV'
  and table_name in ('TAKEOFF_CONFIG', 'DIM_COMPONENTS', 'FCT_COMPONENT_SUMMARY')
order by table_name, ordinal_position;

-- Candidate tables are transient and separate from the published tables.
select table_name, is_transient, created
from BOOTCAMP.information_schema.tables
where table_schema = 'STUDENT_MOMO98_DIV8_MART_DEV'
  and regexp_like(table_name, '(DIM_COMPONENTS|FCT_COMPONENT_SUMMARY)__[0-9A-F]{32}')
order by created desc, table_name;

select revision_number, config_revision_id, scope_key, quantity_basis_override,
       quantity_unit_override, reason, configured_by, activated_at, revision_sha256
from BOOTCAMP.STUDENT_MOMO98_DIV8_MART_DEV.TAKEOFF_CONFIG
where artifact_id = $mart_artifact
order by revision_number desc, scope_key;

-- All checks should PASS for the approved Bridgeport PER_SET / EA revision.
with cfg as (
    select *
    from BOOTCAMP.STUDENT_MOMO98_DIV8_MART_DEV.TAKEOFF_CONFIG
    where artifact_id = $mart_artifact
    qualify revision_number = max(revision_number) over ()
), dim as (
    select *
    from BOOTCAMP.STUDENT_MOMO98_DIV8_MART_DEV.DIM_COMPONENTS
    where identity_scope_artifact_id = $mart_artifact
), fact as (
    select *
    from BOOTCAMP.STUDENT_MOMO98_DIV8_MART_DEV.FCT_COMPONENT_SUMMARY
    where artifact_id = $mart_artifact
), raw_lines as (
    select run_id, artifact_sha256, quantity, quantity_unit
    from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RAW_COMPONENT_LINES
    where artifact_id = $mart_artifact
), checks as (
    select 'active_per_set_ea_config' as check_name,
           count(*) = 1 and count_if(config_revision_id = $mart_revision
               and scope_key = 'ARTIFACT' and quantity_basis_override = 'PER_SET'
               and quantity_unit_override = 'EA' and activated_at is not null) = 1 as ok
    from cfg
    union all
    select 'dimension_counts_and_unique_ids', count(*) = 172
           and count(distinct component_id) = 172
           and count_if(identity_status = 'PROVISIONAL' and product_code is not null) = 120
           and count_if(identity_status = 'UNRESOLVED' and product_code is null) = 52
    from dim
    union all
    select 'fact_grain_and_line_coverage', count(*) = 172
           and count(distinct component_id) = 172 and sum(component_line_count) = 731
    from fact
    union all
    select 'fact_references_same_artifact_dimension', count(*) = 172
    from fact f join dim d on f.component_id = d.component_id
    union all
    select 'all_fact_quantities_complete_in_ea', count_if(
        quantity_status = 'COMPLETE' and takeoff_quantity is not null and quantity_unit = 'EA'
        and unit_bucket = 'V:2:EA' and quantity_reason is null
        and valid_contribution_count = component_line_count and override_conflict_count = 0) = 172
    from fact
    union all
    select 'per_set_totals_match_printed_sum', sum(takeoff_quantity) = 23363
           and sum(takeoff_quantity) = (select sum(quantity) from raw_lines)
    from fact
    union all
    select 'facts_pin_config_id_and_digest', count(*) = 172
    from fact f join cfg c on f.config_revision_id = c.config_revision_id
        and f.config_revision_sha256 = c.revision_sha256 and c.scope_key = 'ARTIFACT'
    union all
    select 'facts_pin_current_successful_raw_owner', count(*) = 172
    from fact f
    join BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_RUN r
      on r.artifact_id = f.artifact_id and r.run_id = f.source_relational_run_id
     and r.artifact_sha256 = f.artifact_sha256
    cross join (
        select min(run_id) as run_id, min(artifact_sha256) as sha
        from raw_lines
        having count(*) = 731 and count(distinct run_id) = 1 and count(distinct artifact_sha256) = 1
    ) o
    where r.status = 'succeeded' and r.finished_at is not null
      and r.run_id = o.run_id and r.artifact_sha256 = o.sha
    union all
    select 'printed_quantities_and_units_still_raw', count(*) = 731
           and count_if(quantity is not null and quantity_unit is null) = 731
    from raw_lines
    union all
    select 'extracted_basis_still_raw', count(*) = 90 and count(quantity_basis) = 0
    from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RAW_HW_SETS
    where artifact_id = $mart_artifact
)
select check_name, iff(ok, 'PASS', 'FAIL') as result
from checks order by check_name;

-- Spot check the exact identities; do not group or join solely on product_code.
select d.product_code, d.product_specification, f.takeoff_quantity, f.quantity_unit,
       f.hardware_set_count, f.component_line_count, f.quantity_status, f.component_id
from BOOTCAMP.STUDENT_MOMO98_DIV8_MART_DEV.DIM_COMPONENTS d
join BOOTCAMP.STUDENT_MOMO98_DIV8_MART_DEV.FCT_COMPONENT_SUMMARY f
  on f.component_id = d.component_id and f.artifact_id = d.identity_scope_artifact_id
where f.artifact_id = $mart_artifact
  and d.product_code in ('W511', 'B660', 'RX-MEL-24-R-C', '24-R')
order by d.product_code, d.product_specification;
