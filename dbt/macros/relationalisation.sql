{% macro assert_relationalisation_target() %}
    {# Candidates are transient run-scoped tables in the scratch schema only. #}
    {% if target.name != 'rel_dev' or target.database | upper != 'BOOTCAMP'
          or target.schema | upper != 'STUDENT_MOMO98_DIV8_REL_WAP_DEV'
          or target.role | upper != env_var('DIV8_DBT_ROLE') | upper
          or rel_database() != 'BOOTCAMP' or rel_published_schema() != 'STUDENT_MOMO98_DIV8_REL_DEV' %}
        {{ exceptions.raise_compiler_error('Relationalisation candidates require BOOTCAMP.STUDENT_MOMO98_DIV8_REL_WAP_DEV') }}
    {% endif %}
{% endmacro %}

{% macro rel_var_validated(name, pattern) %}
    {% set value = var(name, '') %}
    {% if not modules.re.fullmatch(pattern, value | string) %}
        {{ exceptions.raise_compiler_error('Provide a valid ' ~ name ~ ' matching ' ~ pattern) }}
    {% endif %}
    {{ return(value | string) }}
{% endmacro %}

{% macro rel_run_id() %}
    {{ return(rel_var_validated('rel_run_id', '[0-9A-Fa-f]{32}') | upper) }}
{% endmacro %}

{% macro rel_artifact_id() %}
    {{ return(rel_var_validated('rel_artifact_id', '[A-Za-z0-9][A-Za-z0-9_.-]{0,252}')) }}
{% endmacro %}

{% macro rel_artifact_sha256() %}
    {{ return(rel_var_validated('rel_artifact_sha256', '[0-9a-f]{64}')) }}
{% endmacro %}

{% macro rel_stage_path() %}
    {% set path = rel_var_validated('rel_stage_path', '@[A-Za-z0-9_.$]+(/[A-Za-z0-9][A-Za-z0-9_.-]*)+/hardware_schedule\\.json') %}
    {% if '..' in path or not (path.startswith('@BOOTCAMP.STUDENT_MOMO98_DIV8.SEMANTIC_EXTRACTION_STAGE/')
         or path.startswith('@BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_FIXTURE_STAGE/')) %}
        {{ exceptions.raise_compiler_error('rel_stage_path must not contain traversal') }}
    {% endif %}
    {{ return(path) }}
{% endmacro %}

{% macro rel_database() %}
    {{ return(rel_var_validated('rel_database', '[A-Za-z][A-Za-z0-9_]{0,254}') | upper) }}
{% endmacro %}

{% macro rel_published_schema() %}
    {{ return(rel_var_validated('rel_published_schema', '[A-Za-z][A-Za-z0-9_]{0,254}') | upper) }}
{% endmacro %}

{% macro rel_run_table() %}
    {{ return(source('relationalisation', 'relationalisation_run')) }}
{% endmacro %}

{% macro rel_registry_table() %}
    {{ return(source('relationalisation', 'extraction_artifact_registry')) }}
{% endmacro %}

{% macro rel_json_format() %}
    {{ return(rel_database() ~ '.' ~ rel_published_schema() ~ '.RELATIONALISATION_JSON') }}
{% endmacro %}

{% macro rel_candidate_alias(logical) %}
    {# Evaluated at parse time for every dbt invocation, including unrelated
       markdown runs: never raise here. Missing/invalid input yields a
       deterministic placeholder that cannot collide with a real run id
       (hex-only, 32 chars); strict validation happens in the model body,
       which is only compiled when the model is actually selected. #}
    {% if logical not in ['candidate_hw_sets', 'candidate_openings', 'candidate_opening_groups', 'candidate_component_lines'] %}
        {{ return('INVALID_CANDIDATE__' ~ logical | upper) }}
    {% endif %}
    {% set run_token = var('rel_run_id', '') %}
    {% if modules.re.fullmatch('[0-9A-Fa-f]{32}', run_token | string) %}
        {{ return(logical | upper ~ '__' ~ run_token | upper) }}
    {% endif %}
    {{ return(logical | upper ~ '__NOT_A_RUN') }}
{% endmacro %}

{% macro rel_staged() %}
    {{ assert_relationalisation_target() }}
    select $1 as document
    from {{ rel_stage_path() }} (file_format => '{{ rel_json_format() }}')
    where metadata$filename = '{{ rel_stage_path().split("/", 1)[1] }}'
{% endmacro %}

{% macro rel_identity() %}
    select r.run_id, r.artifact_id, r.artifact_sha256
    from {{ rel_run_table() }} r
    join {{ rel_registry_table() }} a
      on a.artifact_id = r.artifact_id and a.artifact_sha256 = r.artifact_sha256
    where r.run_id = '{{ rel_run_id() }}' and r.status = 'running'
      and r.artifact_id = '{{ rel_artifact_id() }}'
      and r.artifact_sha256 = '{{ rel_artifact_sha256() }}'
      and a.stage_path = '{{ rel_stage_path() }}'
{% endmacro %}

{% macro rel_sets() %}
    with staged as ({{ rel_staged() }}),
    selected as ({{ rel_identity() }})
    select selected.*, f.index as set_index, f.value as set_obj
    from selected, staged, lateral flatten(input => staged.document:hardware_sets) f
    where (select count(*) from staged) = 1 and (select count(*) from selected) = 1
{% endmacro %}
