-- ============================================================================
-- 05_inspect_relational_tables.sql — browse the published projection
-- Set the artifact and positional set below. Business identifiers may repeat.
-- ============================================================================

use database BOOTCAMP;
use schema STUDENT_MOMO98_DIV8_REL_DEV;
set artifact = 'fixture_gold_bridgeport_v1';
set set_path = '/hardware_sets/0';
set component_path = $set_path || '/component_lines/0';

-- Hardware sets in input order.
select source_json_path, set_ordinal, hardware_set_ref, hardware_set_label,
       quantity_basis, fire_rating_raw, source_page_numbers, run_id
from RAW_HW_SETS
where artifact_id = $artifact
order by set_ordinal;

-- Everything about one hardware set, without cross-array fanout.
select source_json_path, opening_ordinal, opening_tag, hardware_set_refs,
       opening_type, handing, dim_width, dim_height, dim_unit,
       source_page_numbers
from RAW_OPENINGS
where artifact_id = $artifact
  and regexp_replace(source_json_path, '/openings/[0-9]+$', '') = $set_path
order by opening_ordinal;

select source_json_path, group_ordinal, item_ref, quantity, group_type, range_raw
from RAW_OPENING_GROUPS
where artifact_id = $artifact
  and regexp_replace(source_json_path, '/opening_groups/[0-9]+$', '') = $set_path
order by group_ordinal;

select source_json_path, line_ordinal, hardware_set_ref as declared_ref,
       quantity, quantity_unit, component_description, manufacturer,
       product_code, size, finish, provided_by
from RAW_COMPONENT_LINES
where artifact_id = $artifact
  and regexp_replace(source_json_path, '/component_lines/[0-9]+$', '') = $set_path
order by line_ordinal;

-- Trace one component line to its enclosing set occurrence, its JSON pointer
-- and its printed PDF evidence.
select c.source_json_path as component_json_path,
       s.source_json_path as enclosing_set_json_path,
       c.parent_hardware_set_ref,
       c.hardware_set_ref as declared_hardware_set_ref,
       c.quantity, c.quantity_unit, c.component_description,
       c.product_code, c.source_page_numbers, c.source_raw_text,
       c.run_id, c.artifact_sha256
from RAW_COMPONENT_LINES c
join RAW_HW_SETS s
  on s.artifact_id = c.artifact_id
 and s.source_json_path =
     regexp_replace(c.source_json_path, '/component_lines/[^/]+$', '')
where c.artifact_id = $artifact
  and c.source_json_path = $component_path;

-- Duplicate business identifiers are preserved data, surfaced not removed.
select hardware_set_ref, count(*) as occurrences
from RAW_HW_SETS
where artifact_id = $artifact
group by hardware_set_ref
having count(*) > 1;

select opening_tag, count(*) as occurrences
from RAW_OPENINGS
where artifact_id = $artifact
group by opening_tag
having count(*) > 1;

-- Declared-vs-positional reference discrepancies (diagnostic facts).
select source_json_path, parent_hardware_set_ref, hardware_set_ref as declared_ref
from RAW_COMPONENT_LINES
where artifact_id = $artifact
  and hardware_set_ref != parent_hardware_set_ref;

select source_json_path, parent_hardware_set_ref, hardware_set_refs as declared_refs
from RAW_OPENINGS o
where artifact_id = $artifact
  and not array_contains(parent_hardware_set_ref::variant, hardware_set_refs);

-- Latest attempted run; choose another retained run from 04 if desired.
set token = (select run_id from RELATIONALISATION_RUN where artifact_id = $artifact
             order by started_at desc limit 1);
set prefix = 'BOOTCAMP.STUDENT_MOMO98_DIV8_REL_WAP_DEV.CANDIDATE_';
set hs = $prefix || 'HW_SETS__' || $token;
set op = $prefix || 'OPENINGS__' || $token;
set og = $prefix || 'OPENING_GROUPS__' || $token;
set cl = $prefix || 'COMPONENT_LINES__' || $token;
select table_name, created, row_count from BOOTCAMP.information_schema.tables
where table_schema = 'STUDENT_MOMO98_DIV8_REL_WAP_DEV' and endswith(table_name, $token);

-- For a partial build execute only the statements for existing candidates.
select * from identifier($hs) where run_id = $token and artifact_id = $artifact order by set_ordinal;
select * from identifier($op) where run_id = $token and artifact_id = $artifact
order by split_part(source_json_path, '/', 3)::integer, opening_ordinal;
select * from identifier($og) where run_id = $token and artifact_id = $artifact
order by split_part(source_json_path, '/', 3)::integer, group_ordinal;
select * from identifier($cl) where run_id = $token and artifact_id = $artifact
order by split_part(source_json_path, '/', 3)::integer, line_ordinal;
