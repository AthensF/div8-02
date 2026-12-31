-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.
with staged as ({{ rel_staged() }}),
selected as ({{ rel_identity() }})
select 1 as invalid_input
where (select count(*) from selected) <> 1
   or (select count(*) from staged) <> 1
   or (select count(*) from staged where is_array(document:hardware_sets)) <> 1
