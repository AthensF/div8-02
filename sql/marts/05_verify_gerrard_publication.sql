-- Read-only. Verify the governed Gerrard mart publication with the
-- user-attested PER_OPENING / EA interpretation (config revision 1).
set mart_artifact = '6f57a00e44e87d8cd0db8b05d57d5f1adefc60a940f49c9294b4da84b06c40a4_canonical_33f65b312fa5fa31acfc39c7b3dcdfcef0b4d715aa79606f0d2ce323edc5e8dc';
set mart_run = '646FA8B0374540FC8829B51F494AC02A';
set mart_sha = '165bccda589abb6f4dcd6e725abac0c2c99c2cda95777744d9b109e9bab2b168';
set mart_config = 'A9126FFAF0135931E7763C1B591B3630';
set mart_config_sha = 'a9126ffaf0135931e7763c1b591b3630ceecba5e231e5cf776d69e358441d93e';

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
    having count(*) = 466 and count(distinct run_id) = 1 and count(distinct artifact_sha256) = 1
), checks as (
    select 'canonical_registry_lineage' as check_name,
           count(*) = 1
           and count_if(artifact_kind = 'canonical' and source_kind = 'document'
               and artifact_sha256 = $mart_sha and raw_artifact_sha256 = $mart_sha
               and parent_artifact_id = '6f57a00e44e87d8cd0db8b05d57d5f1adefc60a940f49c9294b4da84b06c40a4'
               and rules_version = '1.0.0'
               and canonical_derivation_id = '33f65b312fa5fa31acfc39c7b3dcdfcef0b4d715aa79606f0d2ce323edc5e8dc') = 1 as ok
    from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.EXTRACTION_ARTIFACT_REGISTRY
    where artifact_id = $mart_artifact
    union all
    select 'relational_counts_match_input', count(*) = 1
           and count_if(status = 'succeeded' and artifact_sha256 = $mart_sha
               and input_hw_set_count = 35 and output_hw_set_rows = 35
               and input_opening_count = 84 and output_opening_rows = 84
               and input_opening_group_count = 0 and output_opening_group_rows = 0
               and input_component_line_count = 466 and output_component_line_rows = 466) = 1
    from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_RUN
    where run_id = $mart_run and artifact_id = $mart_artifact
    union all
    select 'dimension_counts_and_unique_ids', count(*) = 155
           and count(distinct component_id) = 155
           and count_if(identity_status = 'PROVISIONAL') = 76
           and count_if(identity_status = 'UNRESOLVED') = 79
    from dim
    union all
    select 'fact_grain_and_line_coverage', count(*) = 155
           and count(distinct component_id) = 155 and sum(component_line_count) = 466
    from fact
    union all
    select 'fact_references_same_artifact_dimension', count(*) = 155
    from fact f join dim d on f.component_id = d.component_id
    union all
    select 'configured_quantities_complete', count_if(
        quantity_status = 'COMPLETE' and quantity_reason is null
        and unit_bucket = 'V:2:EA' and quantity_unit = 'EA'
        and takeoff_quantity is not null
        and valid_contribution_count = component_line_count
        and override_conflict_count = 0) = 155
           and count(*) = 155
    from fact
    union all
    select 'facts_pin_config_and_current_raw_owner', count(*) = 155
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
    select 'printed_quantities_and_units_still_raw', count(*) = 466
           and count_if(quantity is not null and quantity_unit is null) = 466
    from raw_lines
    union all
    select 'extracted_basis_still_raw', count(*) = 35 and count(quantity_basis) = 0
    from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RAW_HW_SETS
    where artifact_id = $mart_artifact
    union all
    select 'takeoff_matches_independent_per_opening_recomputation',
           (select sum(takeoff_quantity) from fact) =
           (select sum(l.quantity * oc.n)
            from raw_lines l
            join (select parent_hardware_set_ref, count(*) n
                  from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RAW_OPENINGS
                  where artifact_id = $mart_artifact
                  group by 1) oc
              on oc.parent_hardware_set_ref = l.parent_hardware_set_ref)
    union all
    select 'every_line_set_has_enumerated_openings', count(*) = 0
    from raw_lines l
    where not exists (
        select 1 from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RAW_OPENINGS o
        where o.artifact_id = $mart_artifact
          and o.parent_hardware_set_ref = l.parent_hardware_set_ref)
)
select check_name, iff(ok, 'PASS', 'FAIL') as result
from checks order by check_name;

-- Configured takeoff totals per component are governed quantities:
-- printed quantity (each) multiplied by the enumerated openings of the
-- positional parent hardware set. The artifact-wide total is context only;
-- orderable quantities are per component identity.
select sum(takeoff_quantity) as configured_takeoff_total_ea
from BOOTCAMP.STUDENT_MOMO98_DIV8_MART_DEV.FCT_COMPONENT_SUMMARY
where artifact_id = $mart_artifact;
