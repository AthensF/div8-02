with selected as ({{ mart_scope() }})
select c.artifact_id, c.config_revision_id
from {{ source('mart_config', 'takeoff_config') }} c
join selected s on s.artifact_id=c.artifact_id and s.config_revision_id=c.config_revision_id
where c.activated_at is null or c.revision_sha256 <> s.config_revision_sha256
group by c.artifact_id,c.config_revision_id
union all
select c.artifact_id,c.config_revision_id
from {{ source('mart_config', 'takeoff_config') }} c
join selected s on s.artifact_id=c.artifact_id and s.config_revision_id=c.config_revision_id
group by c.artifact_id,c.config_revision_id,c.scope_key
having count(*) <> 1
union all
select artifact_id,config_revision_id from {{ ref('fct_component_summary') }}
where (config_revision_id='NO_CONFIG' and config_revision_sha256 is not null)
   or (config_revision_id <> 'NO_CONFIG' and config_revision_sha256 is null)
group by artifact_id,config_revision_id
union all
select c.artifact_id,c.config_revision_id
from {{ source('mart_config', 'takeoff_config') }} c
join selected s on s.artifact_id=c.artifact_id and s.config_revision_id=c.config_revision_id
where c.scope_key <> 'ARTIFACT'
  and not exists (
      select 1 from {{ source('relationalisation', 'raw_hw_sets') }} p
      where p.artifact_id=c.artifact_id and p.run_id=s.run_id
        and p.source_json_path=c.scope_key)
group by c.artifact_id,c.config_revision_id
