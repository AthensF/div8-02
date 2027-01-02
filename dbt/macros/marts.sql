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
    {# Aggregate the pinned input before joining; Snowflake rejected the nested correlated scope checks. #}
    {% set tables = [('raw_hw_sets', 'hw_set'), ('raw_openings', 'opening'),
                     ('raw_opening_groups', 'opening_group'), ('raw_component_lines', 'component_line')] %}
    select a.artifact_id, a.artifact_sha256, r.run_id,
           '{{ var('mart_config_revision_id') }}' as config_revision_id,
           iff('{{ var('mart_config_sha256') }}'='NO_CONFIG', null,
               '{{ var('mart_config_sha256') }}') as config_revision_sha256
    from {{ source('relationalisation', 'extraction_artifact_registry') }} a
    join {{ source('relationalisation', 'relationalisation_run') }} r
      on r.artifact_id=a.artifact_id and r.artifact_sha256=a.artifact_sha256
    {% for table, key in tables %}
    cross join (
        select count(*) as total_rows,
               count(case when run_id='{{ var('mart_source_run_id') }}'
                   and artifact_sha256='{{ var('mart_artifact_sha256') }}' then 1 end) as owned_rows
        from {{ source('relationalisation', table) }}
        where artifact_id='{{ var('mart_artifact_id') }}'
    ) as {{ key }}_counts
    {% endfor %}
    cross join (
        select max(revision_number) as latest_revision,
               max(case when scope_key='ARTIFACT'
                   and config_revision_id='{{ var('mart_config_revision_id') }}'
                   and revision_sha256='{{ var('mart_config_sha256') }}'
                   then revision_number end) as pinned_revision
        from {{ source('mart_config', 'takeoff_config') }}
        where artifact_id='{{ var('mart_artifact_id') }}' and activated_at is not null
    ) as cfg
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
    {% for table, key in tables %}
      and r.input_{{ key }}_count=r.output_{{ key }}_rows
      and r.output_{{ key }}_rows={{ key }}_counts.total_rows
      and {{ key }}_counts.total_rows={{ key }}_counts.owned_rows
    {% endfor %}
    {% if var('mart_config_revision_id') == 'NO_CONFIG' %}
      and cfg.latest_revision is null
    {% else %}
      and cfg.latest_revision=cfg.pinned_revision
    {% endif %}
{% endmacro %}
