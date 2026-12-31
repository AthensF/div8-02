{{ config(materialized='table', transient=true, alias=mart_alias('dim_components'), static_analysis='off') }}
with scope as ({{ mart_scope() }}),
lines as (
    select l.*
    from {{ source('relationalisation', 'raw_component_lines') }} l
    join scope s on s.artifact_id=l.artifact_id and s.run_id=l.run_id
                and s.artifact_sha256=l.artifact_sha256
)
select distinct
    {{ mart_identity('l') }}::varchar as component_id,
    l.component_description, l.manufacturer, l.product_code,
    l.product_specification, l.size, l.finish,
    iff(l.product_code is null, 'UNRESOLVED', 'PROVISIONAL')::varchar as identity_status,
    l.artifact_id::varchar as identity_scope_artifact_id,
    '1.0.0'::varchar as identity_rule_version
from lines l
