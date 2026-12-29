{% macro create_semantic_landing() %}
    {{ assert_markdown_target() }}
    {% call statement('create_semantic_stage', fetch_result=False, auto_begin=False) %}
        create stage if not exists {{ target.database }}.{{ target.schema }}.semantic_extraction_stage
            comment = 'Semantic extraction: validated JSON artifacts'
    {% endcall %}
    {% call statement('create_semantic_registry', fetch_result=False, auto_begin=False) %}
        -- Grain: one row per semantic extraction attempt.
        create table if not exists {{ target.database }}.{{ target.schema }}.semantic_extraction_registry (
            extraction_id varchar not null primary key,
            markdown_conversion_id varchar not null,
            airflow_run_id varchar not null,
            project_id varchar,
            document_id varchar,
            source_pdf_sha256 varchar,
            markdown_sha256 varchar,
            prompt_version varchar not null,
            prompt_template_sha256 varchar,
            prompt_sha256 varchar,
            schema_version varchar not null,
            schema_sha256 varchar,
            provider varchar not null,
            model varchar not null,
            provider_settings varchar,
            input_tokens number(38, 0),
            cached_input_tokens number(38, 0),
            output_tokens number(38, 0),
            reasoning_output_tokens number(38, 0),
            cost_usd number(20, 8),
            stage_path varchar,
            artifact_sha256 varchar,
            status varchar not null,
            error_code varchar,
            created_at timestamp_tz not null,
            started_at timestamp_tz,
            finished_at timestamp_tz
        ) comment = 'Semantic extraction: one row per extraction attempt'
    {% endcall %}
{% endmacro %}
