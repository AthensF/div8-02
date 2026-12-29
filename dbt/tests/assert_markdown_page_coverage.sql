-- A missing current conversion also fails, even if earlier conversions exist.
{% set conversion_id = markdown_conversion_id() %}
with coverage as (
    select
        count(*) as rows_loaded,
        count(distinct pdf_page_number) as distinct_pages,
        min(pdf_page_number) as first_page,
        max(pdf_page_number) as last_page,
        min(pdf_page_count) as expected_pages,
        max(pdf_page_count) as max_expected_pages
    from {{ ref('document_markdown_pages') }}
    where conversion_id = '{{ conversion_id }}'
)

select *
from coverage
where rows_loaded = 0
   or rows_loaded != distinct_pages
   or first_page != 1
   or last_page != expected_pages
   or rows_loaded != expected_pages
   or expected_pages != max_expected_pages
