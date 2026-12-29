{% macro assert_markdown_target() %}
    {% if target.database | upper != 'BOOTCAMP' or target.schema | upper != 'STUDENT_MOMO98_DIV8' %}
        {{ exceptions.raise_compiler_error('Markdown landing requires BOOTCAMP.STUDENT_MOMO98_DIV8') }}
    {% endif %}
{% endmacro %}

{% macro create_markdown_landing() %}
    {{ assert_markdown_target() }}
    {% call statement('create_markdown_stage', fetch_result=False, auto_begin=False) %}
        create stage if not exists {{ target.database }}.{{ target.schema }}.div8_markdown_stage
            comment = 'Division 08 Markdown landing'
    {% endcall %}
    {% call statement('create_markdown_format', fetch_result=False, auto_begin=False) %}
        create file format if not exists {{ target.database }}.{{ target.schema }}.div8_markdown_json
            type = json comment = 'Division 08 Markdown landing'
    {% endcall %}
{% endmacro %}

{% macro markdown_conversion_id() %}
    {% set value = var('markdown_conversion_id', '') %}
    {% if not modules.re.fullmatch('[0-9a-f]{64}', value | string) %}
        {{ exceptions.raise_compiler_error('Provide a valid markdown_conversion_id (64 lowercase hex characters)') }}
    {% endif %}
    {{ return(value) }}
{% endmacro %}
