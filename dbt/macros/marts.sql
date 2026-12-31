{% macro mart_var(name, pattern) %}
    {% set value = var(name, '') | string %}
    {% if not modules.re.fullmatch(pattern, value) %}
        {{ exceptions.raise_compiler_error('Invalid ' ~ name) }}
    {% endif %}
    {{ return(value) }}
{% endmacro %}

{% macro mart_guard() %}
    {% if target.name != 'marts_dev' or target.database | upper != 'BOOTCAMP'
          or target.schema | upper != 'STUDENT_MOMO98_DIV8_MART_DEV'
          or target.role | upper != env_var('DIV8_MART_ROLE', 'UNCONFIGURED') | upper
          or env_var('DIV8_MART_ROLE', 'UNCONFIGURED') == 'UNCONFIGURED' %}
        {{ exceptions.raise_compiler_error('Mart candidates require an explicit mart role and isolated target') }}
    {% endif %}
    {% set _ = mart_var('mart_artifact_id', '[A-Za-z0-9][A-Za-z0-9_.-]{0,252}') %}
    {% set _ = mart_var('mart_run_id', '[0-9A-F]{32}') %}
    {% set _ = mart_var('mart_source_run_id', '[0-9A-F]{32}') %}
    {% set _ = mart_var('mart_artifact_sha256', '[0-9a-f]{64}') %}
    {% set _ = mart_var('mart_config_revision_id', 'NO_CONFIG|[0-9A-F]{32}') %}
    {% set _ = mart_var('mart_config_sha256', 'NO_CONFIG|[0-9a-f]{64}') %}
    {% if (var('mart_config_revision_id') == 'NO_CONFIG') != (var('mart_config_sha256') == 'NO_CONFIG') %}
        {{ exceptions.raise_compiler_error('Config revision/hash must both be NO_CONFIG or both explicit') }}
    {% endif %}
{% endmacro %}

{% macro mart_alias(model) %}
    {% set token = var('mart_run_id', '') %}
    {% if modules.re.fullmatch('[0-9A-F]{32}', token | string) %}
        {{ return(model | upper ~ '__' ~ token) }}
    {% endif %}
    {{ return(model | upper ~ '__NOT_A_RUN') }}
{% endmacro %}

{% macro mart_encode(value) %}
    iff({{ value }} is null, '-1:', length({{ value }})::varchar || ':' || {{ value }})
{% endmacro %}

{% macro mart_identity(alias) %}
    iff({{ alias }}.product_code is null,
        'U:' || sha2_hex({{ mart_encode("'1.0.0'") }} || '|' ||
                         {{ mart_encode(alias ~ '.artifact_id') }} || '|' ||
                         {{ mart_encode(alias ~ '.source_json_path') }}, 256),
        'P:' || sha2_hex({{ mart_encode("'1.0.0'") }} || '|' ||
                         {{ mart_encode(alias ~ '.artifact_id') }} || '|' ||
                         {{ mart_encode(alias ~ '.component_description') }} || '|' ||
                         {{ mart_encode(alias ~ '.manufacturer') }} || '|' ||
                         {{ mart_encode(alias ~ '.product_code') }} || '|' ||
                         {{ mart_encode(alias ~ '.product_specification') }} || '|' ||
                         {{ mart_encode(alias ~ '.size') }} || '|' ||
                         {{ mart_encode(alias ~ '.finish') }}, 256))
{% endmacro %}

{% macro mart_unit_bucket(value) %}
    iff({{ value }} is null, 'N:', 'V:' || length({{ value }})::varchar || ':' || {{ value }})
{% endmacro %}

{% macro mart_scope() %}
    {{ mart_guard() }}
    select a.artifact_id, a.artifact_sha256, r.run_id,
           '{{ mart_var('mart_config_revision_id', 'NO_CONFIG|[0-9A-F]{32}') }}' as config_revision_id,
           iff('{{ var('mart_config_sha256') }}'='NO_CONFIG', null,
               '{{ var('mart_config_sha256') }}') as config_revision_sha256
    from {{ source('relationalisation', 'extraction_artifact_registry') }} a
    join {{ source('relationalisation', 'relationalisation_run') }} r
      on r.artifact_id=a.artifact_id and r.artifact_sha256=a.artifact_sha256
    where a.artifact_id='{{ var('mart_artifact_id') }}'
      and a.artifact_sha256='{{ var('mart_artifact_sha256') }}'
      and a.artifact_kind='canonical' and a.source_kind='document'
      and a.parent_artifact_id is not null and a.canonical_derivation_id is not null
      and exists (
        select 1 from {{ source('relationalisation', 'extraction_artifact_registry') }} parent
        where parent.artifact_id=a.parent_artifact_id
          and parent.artifact_sha256=a.raw_artifact_sha256
          and parent.artifact_kind='raw' and parent.source_kind=a.source_kind)
      and r.run_id='{{ var('mart_source_run_id') }}' and r.status='succeeded'
      and r.finished_at is not null
      and r.input_hw_set_count=r.output_hw_set_rows
      and r.input_opening_count=r.output_opening_rows
      and r.input_opening_group_count=r.output_opening_group_rows
      and r.input_component_line_count=r.output_component_line_rows
      and r.output_hw_set_rows=(
        select count(*) from {{ source('relationalisation', 'raw_hw_sets') }} s
        where s.artifact_id=a.artifact_id and s.run_id=r.run_id
          and s.artifact_sha256=a.artifact_sha256)
      and r.output_component_line_rows=(
        select count(*) from {{ source('relationalisation', 'raw_component_lines') }} l
        where l.artifact_id=a.artifact_id and l.run_id=r.run_id
          and l.artifact_sha256=a.artifact_sha256)
      and r.output_opening_rows=(
        select count(*) from {{ source('relationalisation', 'raw_openings') }} o
        where o.artifact_id=a.artifact_id and o.run_id=r.run_id
          and o.artifact_sha256=a.artifact_sha256)
      and r.output_opening_group_rows=(
        select count(*) from {{ source('relationalisation', 'raw_opening_groups') }} g
        where g.artifact_id=a.artifact_id and g.run_id=r.run_id
          and g.artifact_sha256=a.artifact_sha256)
      and not exists (
        select 1 from {{ source('relationalisation', 'raw_component_lines') }} l
        where l.artifact_id=a.artifact_id
          and (l.run_id != r.run_id or l.artifact_sha256 != a.artifact_sha256))
      and not exists (
        select 1 from {{ source('relationalisation', 'raw_hw_sets') }} s
        where s.artifact_id=a.artifact_id
          and (s.run_id != r.run_id or s.artifact_sha256 != a.artifact_sha256))
      and not exists (
        select 1 from {{ source('relationalisation', 'raw_openings') }} o
        where o.artifact_id=a.artifact_id
          and (o.run_id != r.run_id or o.artifact_sha256 != a.artifact_sha256))
      and not exists (
        select 1 from {{ source('relationalisation', 'raw_opening_groups') }} g
        where g.artifact_id=a.artifact_id
          and (g.run_id != r.run_id or g.artifact_sha256 != a.artifact_sha256))
      and (
        ('{{ var('mart_config_revision_id') }}'='NO_CONFIG' and not exists (
          select 1 from {{ source('mart_config', 'takeoff_config') }} c
          where c.artifact_id=a.artifact_id and c.activated_at is not null))
        or
        ('{{ var('mart_config_revision_id') }}' != 'NO_CONFIG' and exists (
          select 1 from {{ source('mart_config', 'takeoff_config') }} c
          where c.artifact_id=a.artifact_id and c.scope_key='ARTIFACT'
            and c.config_revision_id='{{ var('mart_config_revision_id') }}'
            and c.revision_sha256='{{ var('mart_config_sha256') }}'
            and c.activated_at is not null
            and c.revision_number=(select max(revision_number)
                from {{ source('mart_config', 'takeoff_config') }} latest
                where latest.artifact_id=a.artifact_id
                  and latest.activated_at is not null)))
      )
{% endmacro %}
