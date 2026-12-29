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
    {% call statement('create_semantic_batch_registry', fetch_result=False, auto_begin=False) %}
        create table if not exists {{ target.database }}.{{ target.schema }}.semantic_extraction_batch_registry (
            batch_id varchar not null primary key,
            extraction_id varchar,
            airflow_run_id varchar not null,
            markdown_conversion_id varchar not null,
            mode varchar not null,
            batch_size number(38, 0) not null,
            batch_ordinal number(38, 0) not null,
            first_set_ref varchar not null,
            last_set_ref varchar not null,
            set_refs varchar not null,
            fingerprint varchar not null,
            markdown_sha256 varchar not null,
            prompt_version varchar not null,
            prompt_template_sha256 varchar not null,
            prompt_sha256 varchar not null,
            schema_version varchar not null,
            schema_sha256 varchar not null,
            provider_schema_sha256 varchar not null,
            provider varchar not null,
            model varchar not null,
            provider_settings varchar not null,
            input_tokens number(38, 0),
            cached_input_tokens number(38, 0),
            output_tokens number(38, 0),
            reasoning_output_tokens number(38, 0),
            cost_usd number(20, 8),
            expected varchar,
            observed varchar,
            raw_json_bytes number(38, 0),
            validated_json_bytes number(38, 0),
            elapsed_seconds float,
            artifact_sha256 varchar,
            reused_from varchar,
            status varchar not null,
            error_code varchar,
            initial_validation_error varchar,
            started_at timestamp_tz,
            finished_at timestamp_tz
        ) comment = 'Semantic extraction: one metadata row per batch attempt'
    {% endcall %}
    {% call statement('upgrade_semantic_batch_registry', fetch_result=False, auto_begin=False) %}
        alter table {{ target.database }}.{{ target.schema }}.semantic_extraction_batch_registry
            add column if not exists initial_validation_error varchar
    {% endcall %}
{% endmacro %}
