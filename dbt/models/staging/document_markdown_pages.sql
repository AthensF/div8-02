-- Grain: one row per physical PDF page per conversion.
{{ config(
    materialized='incremental',
    incremental_strategy='merge',
    unique_key='page_id',
    full_refresh=false,
    persist_docs={'relation': true},
    static_analysis='off'
) }}
{{ assert_markdown_target() }}

{% set conversion_id = markdown_conversion_id() %}
with staged_pages as (
    select
        $1 as page_object,
        metadata$filename as staged_filename
    from @{{ target.database }}.{{ target.schema }}.div8_markdown_stage/{{ conversion_id }}/bridgeport.pages.jsonl
        (file_format => '{{ target.database }}.{{ target.schema }}.DIV8_MARKDOWN_JSON')
)

select
    page_object:page_id::varchar as page_id,
    page_object:project_id::varchar as project_id,
    page_object:document_id::varchar as document_id,
    page_object:source_pdf_filename::varchar as source_pdf_filename,
    page_object:source_pdf_sha256::varchar as source_pdf_sha256,
    page_object:conversion_id::varchar as conversion_id,
    page_object:renderer::varchar as renderer,
    page_object:renderer_version::varchar as renderer_version,
    page_object:pdf_page_number::integer as pdf_page_number,
    page_object:pdf_page_count::integer as pdf_page_count,
    page_object:markdown::varchar as markdown,
    staged_filename
from staged_pages
