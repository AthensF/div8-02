select component_id from {{ ref('dim_components') }}
group by component_id having count(*) <> 1
union all
select component_id from {{ ref('dim_components') }}
where (identity_status='UNRESOLVED' and (product_code is not null or not startswith(component_id,'U:')))
   or (identity_status='PROVISIONAL' and (product_code is null or not startswith(component_id,'P:')))
   or identity_status not in ('UNRESOLVED','PROVISIONAL')
union all
select f.component_id from {{ ref('fct_component_summary') }} f
left join {{ ref('dim_components') }} d
  on d.component_id=f.component_id and d.identity_scope_artifact_id=f.artifact_id
where d.component_id is null
