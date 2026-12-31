select artifact_id,component_id,unit_bucket
from {{ ref('fct_component_summary') }}
where component_line_count < 1 or hardware_set_count < 1
   or hardware_set_count > component_line_count
   or valid_contribution_count < 0 or valid_contribution_count > component_line_count
   or override_conflict_count < 0
   or (unit_bucket='N:' and quantity_unit is not null)
   or (unit_bucket <> 'N:' and (quantity_unit is null or unit_bucket <>
       'V:' || length(quantity_unit)::varchar || ':' || quantity_unit))
   or (quantity_status='UNKNOWN' and (valid_contribution_count <> 0 or takeoff_quantity is not null))
   or (quantity_status='COMPLETE' and
       (valid_contribution_count <> component_line_count or takeoff_quantity is null or quantity_unit is null))
   or (quantity_status='PARTIAL' and (valid_contribution_count=0 or takeoff_quantity is null))
   or quantity_status not in ('UNKNOWN','PARTIAL','COMPLETE')
