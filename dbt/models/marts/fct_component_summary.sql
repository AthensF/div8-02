{{ config(materialized='table', transient=true, alias=mart_alias('fct_component_summary'), static_analysis='off') }}
with scope as ({{ mart_scope() }}),
sets as (
    select s.*
    from {{ source('relationalisation', 'raw_hw_sets') }} s
    join scope a on a.artifact_id=s.artifact_id and a.run_id=s.run_id
                and a.artifact_sha256=s.artifact_sha256
),
opening_counts as (
    select o.artifact_id, o.run_id,
           regexp_replace(o.source_json_path, '/openings/[0-9]+$', '') as set_path,
           count(distinct o.source_json_path) as opening_count
    from {{ source('relationalisation', 'raw_openings') }} o
    join scope a on a.artifact_id=o.artifact_id and a.run_id=o.run_id
                and a.artifact_sha256=o.artifact_sha256
    group by o.artifact_id, o.run_id, set_path
),
config as (
    select c.*
    from {{ source('mart_config', 'takeoff_config') }} c
    join scope a on a.artifact_id=c.artifact_id
       and a.config_revision_id=c.config_revision_id
       and a.config_revision_sha256=c.revision_sha256
    where c.activated_at is not null
),
interpreted as (
    select l.artifact_id, l.source_json_path, s.source_json_path as set_path,
           a.run_id, a.artifact_sha256, a.config_revision_id, a.config_revision_sha256,
           {{ mart_identity('l') }}::varchar as component_id,
           coalesce(cs.quantity_basis_override, ca.quantity_basis_override, s.quantity_basis) as basis,
           coalesce(cs.quantity_unit_override, ca.quantity_unit_override, l.quantity_unit) as effective_unit,
           l.quantity,
           coalesce(o.opening_count, 0) as opening_count,
           iff(s.quantity_basis is not null
               and coalesce(cs.quantity_basis_override, ca.quantity_basis_override) is not null
               and coalesce(cs.quantity_basis_override, ca.quantity_basis_override) <> s.quantity_basis,
               1, 0)
           + iff(cs.quantity_basis_override is not null and ca.quantity_basis_override is not null
                 and cs.quantity_basis_override <> ca.quantity_basis_override, 1, 0)
           + iff(l.quantity_unit is not null
                 and coalesce(cs.quantity_unit_override, ca.quantity_unit_override) is not null
                 and coalesce(cs.quantity_unit_override, ca.quantity_unit_override) <> l.quantity_unit,
                 1, 0)
           + iff(cs.quantity_unit_override is not null and ca.quantity_unit_override is not null
                 and cs.quantity_unit_override <> ca.quantity_unit_override, 1, 0) as conflict_count
    from {{ source('relationalisation', 'raw_component_lines') }} l
    join scope a on a.artifact_id=l.artifact_id and a.run_id=l.run_id
                and a.artifact_sha256=l.artifact_sha256
    join sets s on s.artifact_id=l.artifact_id and s.run_id=l.run_id
        and s.source_json_path=regexp_replace(l.source_json_path, '/component_lines/[0-9]+$', '')
        and s.hardware_set_ref=l.parent_hardware_set_ref
    left join opening_counts o on o.artifact_id=s.artifact_id and o.run_id=s.run_id
        and o.set_path=s.source_json_path
    left join config ca on ca.artifact_id=l.artifact_id and ca.scope_key='ARTIFACT'
    left join config cs on cs.artifact_id=l.artifact_id and cs.scope_key=s.source_json_path
),
contributions as (
    select i.*,
           {{ mart_unit_bucket('i.effective_unit') }}::varchar as unit_bucket,
           case when i.effective_unit is null then 'missing_unit'
                when i.basis is null or i.basis not in ('PER_SET','PER_OPENING') then 'unknown_basis'
                when i.quantity is null then 'missing_quantity'
                when i.basis='PER_OPENING' and i.opening_count=0 then 'openings_not_enumerated'
           end as reason,
           case when i.effective_unit is null or i.basis is null or i.basis not in ('PER_SET','PER_OPENING') or i.quantity is null
                     or (i.basis='PER_OPENING' and i.opening_count=0) then null
                when i.basis='PER_OPENING' then i.quantity * i.opening_count
                else i.quantity end::number(38,10) as contribution
    from interpreted i
),
identity_coverage as (
    select component_id, count_if(effective_unit is null) as missing_unit_count
    from contributions group by component_id
),
summary as (
    select c.artifact_id, c.component_id, c.unit_bucket,
           max(c.effective_unit) as quantity_unit,
           sum(c.contribution)::number(38,10) as takeoff_quantity,
           count(distinct c.set_path) as hardware_set_count,
           count(*) as component_line_count,
           count(c.contribution) as valid_contribution_count,
           sum(c.conflict_count) as override_conflict_count,
           min(c.reason) as quantity_reason,
           max(c.run_id) as source_relational_run_id,
           max(c.artifact_sha256) as artifact_sha256,
           max(c.config_revision_id) as config_revision_id,
           max(c.config_revision_sha256) as config_revision_sha256,
           max(coverage.missing_unit_count) as missing_unit_count
    from contributions c
    join {{ ref('dim_components') }} d
      on d.component_id=c.component_id and d.identity_scope_artifact_id=c.artifact_id
    join identity_coverage coverage on coverage.component_id=c.component_id
    group by c.artifact_id, c.component_id, c.unit_bucket
)
select artifact_id, component_id, unit_bucket, quantity_unit, takeoff_quantity,
       case when valid_contribution_count=0 then 'UNKNOWN'
            when valid_contribution_count=component_line_count and missing_unit_count=0 then 'COMPLETE'
            else 'PARTIAL' end::varchar as quantity_status,
       hardware_set_count::number(38,0) as hardware_set_count,
       component_line_count::number(38,0) as component_line_count,
       valid_contribution_count::number(38,0) as valid_contribution_count,
       override_conflict_count::number(38,0) as override_conflict_count,
       iff(missing_unit_count>0 and quantity_reason is null and valid_contribution_count>0,
           'unknown_unit_elsewhere', quantity_reason)::varchar as quantity_reason,
       source_relational_run_id::varchar as source_relational_run_id,
       artifact_sha256::varchar(64) as artifact_sha256,
       '1.0.0'::varchar as identity_rule_version,
       '1.0.0'::varchar as quantity_rule_version,
       config_revision_id::varchar as config_revision_id,
       config_revision_sha256::varchar(64) as config_revision_sha256
from summary
