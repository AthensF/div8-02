use database BOOTCAMP;
use schema STUDENT_MOMO98_DIV8_MART_DEV;
set artifact = 'b630e9084d1fb9568f2721a606ade4af12a774df4378518478a7f89a7b55fb7f_canonical_ab6af04bc3c29dd58a34e8f0400d6074d9f922dbfac4a1463d798f7c97685ffa';

select d.component_id, d.identity_status, d.product_code, d.component_description,
       d.product_specification, sum(f.component_line_count) as component_line_count,
       array_agg(distinct f.quantity_status) as quantity_statuses,
       max(f.config_revision_id) as config_revision_id
from DIM_COMPONENTS d
join FCT_COMPONENT_SUMMARY f on f.component_id=d.component_id
  and f.artifact_id=d.identity_scope_artifact_id
where d.identity_scope_artifact_id=$artifact
group by d.component_id, d.identity_status, d.product_code, d.component_description,
         d.product_specification
having sum(f.component_line_count)=1
order by d.identity_status, d.product_code, d.component_id;

select a.component_id as first_id, b.component_id as candidate_id,
       a.product_code, a.manufacturer,
       a.component_description as first_description, b.component_description as candidate_description,
       a.product_specification as first_specification,
       b.product_specification as candidate_specification,
       a.size as first_size, b.size as candidate_size,
       a.finish as first_finish, b.finish as candidate_finish,
       iff(a.component_description is distinct from b.component_description,1,0)
       + iff(a.manufacturer is distinct from b.manufacturer,1,0)
       + iff(a.product_specification is distinct from b.product_specification,1,0)
       + iff(a.size is distinct from b.size,1,0)
       + iff(a.finish is distinct from b.finish,1,0) as different_fields
from DIM_COMPONENTS a
join DIM_COMPONENTS b on a.identity_scope_artifact_id=b.identity_scope_artifact_id
  and a.product_code=b.product_code and a.component_id < b.component_id
where a.identity_scope_artifact_id=$artifact and a.product_code is not null
order by different_fields, a.product_code, a.component_id, b.component_id;

select component_description, manufacturer, product_specification, size, finish,
       count(*) as distinct_unresolved_occurrences, array_agg(component_id) as component_ids
from DIM_COMPONENTS
where identity_scope_artifact_id=$artifact and identity_status='UNRESOLVED'
group by component_description, manufacturer, product_specification, size, finish
having count(*) > 1
order by distinct_unresolved_occurrences desc;

select quantity_status, quantity_reason, quantity_unit, config_revision_id,
       count(*) as component_buckets, sum(component_line_count) as contributing_lines,
       sum(override_conflict_count) as flagged_conflicts
from FCT_COMPONENT_SUMMARY
where artifact_id=$artifact
group by quantity_status, quantity_reason, quantity_unit, config_revision_id
order by flagged_conflicts desc, quantity_status;

select l.source_json_path, l.component_description, l.manufacturer,
       l.product_code, l.product_specification, l.size, l.finish,
       l.quantity as printed_quantity, l.quantity_unit as printed_unit,
       s.quantity_basis as extracted_basis, l.source_page_numbers, l.source_raw_text
from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RAW_COMPONENT_LINES l
join BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RAW_HW_SETS s
  on s.artifact_id=l.artifact_id and s.run_id=l.run_id
 and s.source_json_path=regexp_replace(l.source_json_path, '/component_lines/[0-9]+$', '')
where l.artifact_id=$artifact and (l.product_code in ('8400','25-R-L-NL')
                                    or l.product_code is null)
order by l.product_code, l.source_json_path;

with active as (
    select * from TAKEOFF_CONFIG
    where artifact_id=$artifact and activated_at is not null
    qualify revision_number=max(revision_number) over (partition by artifact_id)
),
artifact as (select * from active where scope_key='ARTIFACT'),
sets as (
    select raw.source_json_path, raw.quantity_basis as extracted_basis,
           a.quantity_basis_override as artifact_basis,
           cfg.quantity_basis_override as set_basis,
           a.quantity_unit_override as artifact_unit,
           cfg.quantity_unit_override as set_unit,
           a.config_revision_id, a.revision_sha256
    from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RAW_HW_SETS raw
    join artifact a on a.artifact_id=raw.artifact_id
    left join active cfg on cfg.artifact_id=raw.artifact_id
                        and cfg.scope_key=raw.source_json_path
    where raw.artifact_id=$artifact
)
select l.source_json_path, s.config_revision_id, s.revision_sha256,
       s.extracted_basis, s.artifact_basis, s.set_basis,
       coalesce(s.set_basis,s.artifact_basis,s.extracted_basis) as effective_basis,
       l.quantity_unit as extracted_unit, s.artifact_unit, s.set_unit,
       coalesce(s.set_unit,s.artifact_unit,l.quantity_unit) as effective_unit,
       l.source_page_numbers, l.source_raw_text
from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RAW_COMPONENT_LINES l
join sets s on s.source_json_path=
  regexp_replace(l.source_json_path,'/component_lines/[0-9]+$','')
where l.artifact_id=$artifact and
    (s.extracted_basis is not null and
       (s.set_basis is distinct from s.extracted_basis and s.set_basis is not null
        or s.artifact_basis is distinct from s.extracted_basis and s.artifact_basis is not null)
     or s.artifact_basis is not null and s.set_basis is not null
        and s.artifact_basis is distinct from s.set_basis
     or l.quantity_unit is not null and
        (s.set_unit is distinct from l.quantity_unit and s.set_unit is not null
         or s.artifact_unit is distinct from l.quantity_unit and s.artifact_unit is not null)
     or s.artifact_unit is not null and s.set_unit is not null
        and s.artifact_unit is distinct from s.set_unit)
order by l.source_json_path;
