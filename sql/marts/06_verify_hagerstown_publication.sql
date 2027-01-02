-- Read-only. Verify the governed Hagerstown mart publication with the
-- user-attested PER_OPENING / EA interpretation (config revision 1).
set mart_artifact = '2245d97784fbb730974965b1d19c4eb44820d07f4720b27d08501b57dfcfdea9_canonical_4312cb6a3895295b7b802fcabbc8dd98e0f18c10fe2f61f6bff8cd0060c15a79';
set mart_run = 'B383DEDC22084A75833B97DC05E19A6B';
set mart_sha = '8480b4bee769de4becc0687d2a12c552495ec6ceacd5bd0efe0bed6d911ffa18';
set mart_config = '249FD1230598E809AF076BE1BCCDC65E';
set mart_config_sha = '249fd1230598e809af076be1bccdc65e55c3e50794bd23efe65a50618a007937';

with dim as (
    select *
    from BOOTCAMP.STUDENT_MOMO98_DIV8_MART_DEV.DIM_COMPONENTS
    where identity_scope_artifact_id = $mart_artifact
), fact as (
    select *
    from BOOTCAMP.STUDENT_MOMO98_DIV8_MART_DEV.FCT_COMPONENT_SUMMARY
    where artifact_id = $mart_artifact
), raw_lines as (
    select *
    from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RAW_COMPONENT_LINES
    where artifact_id = $mart_artifact
), raw_owner as (
    select min(run_id) as run_id, min(artifact_sha256) as artifact_sha256
    from raw_lines
    having count(*) = 398 and count(distinct run_id) = 1 and count(distinct artifact_sha256) = 1
), opening_counts as (
    select regexp_replace(source_json_path, '/openings/[0-9]+$', '') as set_path,
           count(*) as opening_count
    from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RAW_OPENINGS
    where artifact_id = $mart_artifact and run_id = $mart_run and artifact_sha256 = $mart_sha
    group by 1
), contributions as (
    select l.*, l.quantity * o.opening_count as extended_ea
    from raw_lines l left join opening_counts o
      on o.set_path = regexp_replace(l.source_json_path, '/component_lines/[0-9]+$', '')
), checks as (
    select 'canonical_registry_lineage' as check_name,
           count(*) = 1
           and count_if(artifact_kind = 'canonical' and source_kind = 'document'
               and artifact_sha256 = $mart_sha and raw_artifact_sha256 = $mart_sha
               and parent_artifact_id = '2245d97784fbb730974965b1d19c4eb44820d07f4720b27d08501b57dfcfdea9'
               and rules_version = '1.0.0'
               and canonical_derivation_id = '4312cb6a3895295b7b802fcabbc8dd98e0f18c10fe2f61f6bff8cd0060c15a79') = 1 as ok
    from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.EXTRACTION_ARTIFACT_REGISTRY
    where artifact_id = $mart_artifact
    union all
    select 'relational_counts_match_input', count(*) = 1
           and count_if(status = 'succeeded' and artifact_sha256 = $mart_sha
               and input_hw_set_count = 44 and output_hw_set_rows = 44
               and input_opening_count = 103 and output_opening_rows = 103
               and input_opening_group_count = 0 and output_opening_group_rows = 0
               and input_component_line_count = 398 and output_component_line_rows = 398) = 1
    from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_RUN
    where run_id = $mart_run and artifact_id = $mart_artifact
    union all
    select 'dimension_counts_and_unique_ids', count(*) = 100
           and count(distinct component_id) = 100
           and count_if(identity_status = 'PROVISIONAL') = 79
           and count_if(identity_status = 'UNRESOLVED') = 21
    from dim
    union all
    select 'fact_grain_and_line_coverage', count(*) = 100
           and count(distinct component_id) = 100 and sum(component_line_count) = 398
    from fact
    union all
    select 'fact_references_same_artifact_dimension', count(*) = 100
    from fact f join dim d on f.component_id = d.component_id
    union all
    select 'configured_quantities_complete', count_if(
        quantity_status = 'COMPLETE' and quantity_reason is null
        and unit_bucket = 'V:2:EA' and quantity_unit = 'EA'
        and takeoff_quantity is not null
        and valid_contribution_count = component_line_count
        and override_conflict_count = 0) = 100
           and count(*) = 100
    from fact
    union all
    select 'facts_pin_config_and_current_raw_owner', count(*) = 100
    from fact f join raw_owner o
      on f.source_relational_run_id = o.run_id and f.artifact_sha256 = o.artifact_sha256
    where f.config_revision_id = $mart_config
      and f.config_revision_sha256 = $mart_config_sha
      and o.run_id = $mart_run and o.artifact_sha256 = $mart_sha
    union all
    select 'config_revision_activated_with_attestation', count(*) = 1
           and count_if(revision_number = 1 and scope_key = 'ARTIFACT'
               and quantity_basis_override = 'PER_OPENING'
               and quantity_unit_override = 'EA'
               and config_revision_id = $mart_config
               and revision_sha256 = $mart_config_sha
               and activated_at is not null
               and reason is not null and configured_by is not null) = 1
    from BOOTCAMP.STUDENT_MOMO98_DIV8_MART_DEV.TAKEOFF_CONFIG
    where artifact_id = $mart_artifact
    union all
    select 'raw_quantities_and_units', count(*) = 398 and count(quantity) = 398
           and sum(quantity) = 564 and count_if(quantity_unit = 'EA') = 383
           and count_if(quantity_unit is null and component_description = 'POWER SUPPLY'
                        and provided_by = 'DIV. 28') = 15
    from raw_lines
    union all
    select 'raw_basis_per_opening', count(*) = 44 and count_if(quantity_basis = 'PER_OPENING') = 44
    from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RAW_HW_SETS
    where artifact_id = $mart_artifact and run_id = $mart_run and artifact_sha256 = $mart_sha
    union all
    select 'enumerated_openings', count(*) = 44 and sum(opening_count) = 103 from opening_counts
    union all
    select 'independent_per_opening_total', count(extended_ea) = 398
           and sum(iff(quantity_unit = 'EA', extended_ea, 0)) = 1202
           and sum(iff(quantity_unit is null, extended_ea, 0)) = 37
           and sum(extended_ea) = 1239 and sum(extended_ea) = (select sum(takeoff_quantity) from fact)
    from contributions
    union all
    select 'division_28_power_supplies', count(*) = 15 and sum(f.takeoff_quantity) = 37
    from fact f join dim d on f.component_id = d.component_id
    where d.component_description = 'POWER SUPPLY' and d.product_specification = '(BY DIV. 28)'
)
select check_name, iff(ok, 'PASS', 'FAIL') as result
from checks order by check_name;

-- Reconciliation across identities, including Division 28, not a purchasing total.
select sum(takeoff_quantity) as configured_takeoff_total_ea
from BOOTCAMP.STUDENT_MOMO98_DIV8_MART_DEV.FCT_COMPONENT_SUMMARY
where artifact_id = $mart_artifact;
