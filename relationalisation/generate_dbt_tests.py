"""Generate dbt singular tests for candidate models from the authoritative DDL.

The generated files are committed artifacts derived from
schemas/relational/v1.0.0/; never edit them by hand. The offline test suite
verifies they are byte-identical to regeneration (drift detection).
"""

from .contract import Column, Table, load_contract
from .settings import ENTITY_TABLES, ENTITY_TO_CANDIDATE, ROOT, RelationalisationError

GENERATED_DIR = ROOT / "dbt" / "tests" / "relationalisation"
HEADER = (
    "-- GENERATED from schemas/relational/v1.0.0/ by relationalisation.generate_dbt_tests; do not edit.\n"
)

MODEL_DIR = ROOT / "dbt/models/raw"
ORDINAL_COLUMN = {
    "RAW_HW_SETS": "set_ordinal",
    "RAW_OPENINGS": "opening_ordinal",
    "RAW_OPENING_GROUPS": "group_ordinal",
    "RAW_COMPONENT_LINES": "line_ordinal",
}
INPUT_COUNT_COLUMN = {
    "RAW_HW_SETS": "input_hw_set_count",
    "RAW_OPENINGS": "input_opening_count",
    "RAW_OPENING_GROUPS": "input_opening_group_count",
    "RAW_COMPONENT_LINES": "input_component_line_count",
}
POINTER_MARKER = {
    "RAW_OPENINGS": "/openings/",
    "RAW_OPENING_GROUPS": "/opening_groups/",
    "RAW_COMPONENT_LINES": "/component_lines/",
}
ACCEPTED_VALUES = {
    "RAW_OPENINGS": {"opening_type": ("SINGLE", "PAIR", "DOUBLE", "OTHER")},
    "RAW_HW_SETS": {"quantity_basis": ("PER_OPENING", "PER_SET")},
}


def generate():
    tables = load_contract()
    files = {}
    for table_name in ENTITY_TABLES:
        table = tables[table_name]
        model = ENTITY_TO_CANDIDATE[table_name]
        prefix = f"assert_{model}"
        files[f"{prefix}_required_columns.sql"] = _required_columns(table, model)
        files[f"{prefix}_pk_unique.sql"] = _pk_unique(model)
        files[f"{prefix}_lineage.sql"] = _lineage(model)
        files[f"{prefix}_cardinality.sql"] = _cardinality(table_name, model)
        files[f"{prefix}_ordinal_continuity.sql"] = _ordinal_continuity(table_name, model)
        files[f"{prefix}_pointer_shape.sql"] = _pointer_shape(table_name, model)
        if table_name in ACCEPTED_VALUES:
            files[f"{prefix}_accepted_values.sql"] = _accepted(table_name, model)
        if table_name in POINTER_MARKER:
            files[f"{prefix}_parent_integrity.sql"] = _parent_integrity(table_name, model)
    files["assert_candidate_input.sql"] = """with staged as ({{ rel_staged() }}),
selected as ({{ rel_identity() }})
select 1 as invalid_input
where (select count(*) from selected) <> 1
   or (select count(*) from staged) <> 1
   or (select count(*) from staged where is_array(document:hardware_sets)) <> 1
"""
    files["assert_candidate_child_counts.sql"] = _coverage()
    files["assert_candidate_source_diagnostics.sql"] = """{{ config(severity='warn') }}
-- These are source facts; failure to preserve one of them is blocking in the independent audit.
select 'duplicate_set_ref' as issue, hardware_set_ref as detail
from {{ ref('candidate_hw_sets') }} group by hardware_set_ref having count(*) > 1
union all
select 'duplicate_opening_tag', opening_tag
from {{ ref('candidate_openings') }} group by opening_tag having count(*) > 1
union all
select 'duplicate_group_ref', item_ref
from {{ ref('candidate_opening_groups') }}
group by regexp_replace(source_json_path, '/opening_groups/[0-9]+$', ''), item_ref having count(*) > 1
union all
select 'component_ref_mismatch', source_json_path from {{ ref('candidate_component_lines') }}
where hardware_set_ref <> parent_hardware_set_ref
union all
select 'opening_ref_mismatch', source_json_path from {{ ref('candidate_openings') }}
where not array_contains(parent_hardware_set_ref::variant, hardware_set_refs)
"""
    return {name: HEADER + body for name, body in files.items()}


def _coverage():
    parts = []
    for table, marker in POINTER_MARKER.items():
        parts.append(f"""select s.set_index, '{marker.strip("/")}' as collection
from sets s left join {{{{ ref('{ENTITY_TO_CANDIDATE[table]}') }}}} c
  on regexp_replace(c.source_json_path, '{marker}[^/]+$', '') = '/hardware_sets/' || s.set_index
group by s.set_index, array_size(s.set_obj:{marker.strip("/")})
having count(c.source_json_path) <> array_size(s.set_obj:{marker.strip("/")})""")
    return "with sets as ({{ rel_sets() }})\n" + "\nunion all\n".join(parts) + "\n"


def generate_models():
    models = {}
    for table, spec in load_contract().items():
        if table not in ENTITY_TABLES: #skips the realisation table and artifact table
            continue
        model = ENTITY_TO_CANDIDATE[table]
        marker = POINTER_MARKER.get(table)
        pointer = "'/hardware_sets/' || s.set_index::varchar"
        child = ""
        if marker:
            pointer += f" || '{marker}' || c.index::varchar"
            child = f", lateral flatten(input => s.set_obj:{marker.strip('/')}) c"
        fields = {
            "source_json_path": pointer,
            ORDINAL_COLUMN[table]: "c.index" if marker else "s.set_index",
            "parent_hardware_set_ref": "s.set_obj:hardware_set_ref",
            **{name: f"s.{name}" for name in ("artifact_id", "run_id", "artifact_sha256")},
        }
        select = []
        for col in spec.columns:
            expr = fields.get(col.name)
            if not expr:
                path = col.name
                if path.startswith("dim_"):
                    path = "dimensions:" + path[4:]
                elif path.startswith("source_"):
                    path = "source:" + path[7:]
                expr = ("c.value:" if marker else "s.set_obj:") + path
                if col.nullable:
                    expr = f"iff(is_null_value({expr}), null, {expr})"
            select.append(f"    ({expr})::{col.snowflake_type} as {col.name}")
        models[f"{model}.sql"] = (
            HEADER
            + "{{ config(materialized='table', transient=true, alias=rel_candidate_alias('"
            + model
            + "'), static_analysis='off') }}\nwith sets as ({{ rel_sets() }})\nselect\n"
            + ",\n".join(select)
            + f"\nfrom sets s{child}\n"
        )
    return models


def verify_generated():
    for folder, generated in ((GENERATED_DIR, generate()), (MODEL_DIR, generate_models())):
        if set(generated) != {p.name for p in folder.glob("*.sql")} or any(
            (folder / name).read_text() != body for name, body in generated.items()
        ):
            raise RelationalisationError("dbt_contract_drift")


def _required_columns(table, model):
    required = [c.name for c in table.columns if not c.nullable]
    conditions = "\n    or ".join(f"{name} is null" for name in required)
    return f"""-- Fails when any contract-required column is null in the candidate.
select artifact_id, source_json_path
from {{{{ ref('{model}') }}}}
where {conditions}
"""


def _pk_unique(model):
    return f"""-- Occurrence-level primary key uniqueness.
select artifact_id, source_json_path, count(*) as occurrences
from {{{{ ref('{model}') }}}}
group by artifact_id, source_json_path
having count(*) > 1
"""


def _lineage(model):
    return f"""-- Every candidate row carries exactly the selected run lineage.
select artifact_id, source_json_path
from {{{{ ref('{model}') }}}}
where artifact_id != '{{{{ rel_artifact_id() }}}}'
   or run_id != '{{{{ rel_run_id() }}}}'
   or artifact_sha256 != '{{{{ rel_artifact_sha256() }}}}'
"""


def _cardinality(table_name, model):
    column = INPUT_COUNT_COLUMN[table_name]
    return f"""-- Output rows reconcile with the verified input cardinality on the run.
with actual as (
    select count(*) as rows_written
    from {{{{ ref('{model}') }}}}
),
expected as (
    select max({column}) as expected_rows, count(*) as attempts
    from {{{{ rel_run_table() }}}}
    where run_id = '{{{{ rel_run_id() }}}}'
      and artifact_id = '{{{{ rel_artifact_id() }}}}'
)
select actual.rows_written, expected.expected_rows
from actual, expected
where expected.attempts <> 1 or expected.expected_rows is null
   or actual.rows_written != expected.expected_rows
"""


def _ordinal_continuity(table_name, model):
    ordinal = ORDINAL_COLUMN[table_name]
    if table_name == "RAW_HW_SETS":
        grouping = "artifact_id"
    else:
        marker = POINTER_MARKER[table_name]
        grouping = f"artifact_id, regexp_replace(source_json_path, '{marker}[^/]+$', '')"
    return f"""-- Ordinals form a contiguous zero-based sequence per parent array.
with bounds as (
    select {grouping.split(",")[0]},
           count(*) as rows_present,
           count(distinct {ordinal}) as distinct_ordinals,
           min({ordinal}) as first_ordinal,
           max({ordinal}) as last_ordinal
    from {{{{ ref('{model}') }}}}
    group by {grouping}
)
select *
from bounds
where first_ordinal != 0
   or rows_present != distinct_ordinals
   or rows_present != last_ordinal + 1
"""


def _pointer_shape(table_name, model):
    if table_name == "RAW_HW_SETS":
        pattern = r"^/hardware_sets/[0-9]+$"
    else:
        marker = POINTER_MARKER[table_name].strip("/")
        pattern = rf"^/hardware_sets/[0-9]+/{marker}/[0-9]+$"
    return f"""-- Source JSON paths are zero-based RFC 6901 array pointers of the right shape.
select artifact_id, source_json_path
from {{{{ ref('{model}') }}}}
where not regexp_like(source_json_path, '{pattern}')
   or {ORDINAL_COLUMN[table_name]}::varchar != regexp_replace(source_json_path, '^.*/', '')
"""


def _accepted(table_name, model):
    parts = []
    for column, values in ACCEPTED_VALUES[table_name].items():
        allowed = ", ".join(f"'{value}'" for value in values)
        parts.append(f"({column} is not null and {column} not in ({allowed}))")
    condition = "\n    or ".join(parts)
    return f"""-- Accepted values preserved verbatim; null is always permitted.
select artifact_id, source_json_path
from {{{{ ref('{model}') }}}}
where {condition}
"""


def _parent_integrity(table_name, model):
    marker = POINTER_MARKER[table_name]
    return f"""-- Parent integrity: the enclosing set occurrence exists and its business
-- reference matches the positional parent_hardware_set_ref carried by the child.
with parents as (
    select artifact_id, source_json_path, hardware_set_ref
    from {{{{ ref('candidate_hw_sets') }}}}
),
children as (
    select artifact_id, source_json_path, parent_hardware_set_ref,
           regexp_replace(source_json_path, '{marker}[^/]+$', '') as parent_path
    from {{{{ ref('{model}') }}}}
)
select children.artifact_id, children.source_json_path
from children
left join parents
  on parents.artifact_id = children.artifact_id
 and parents.source_json_path = children.parent_path
where parents.source_json_path is null
   or parents.hardware_set_ref != children.parent_hardware_set_ref
"""


def write_generated(out_dir=GENERATED_DIR):
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, content in sorted(generate().items()):
        path = out_dir / name
        if not path.exists() or path.read_text() != content:
            path.write_text(content)
        written.append(path)
    return written


if __name__ == "__main__":
    for path in write_generated():
        print(path)
    for name, content in generate_models().items():
        (MODEL_DIR / name).write_text(content)

# UNUSED variable ====

load_contract_unused = (
    {
    'EXTRACTION_ARTIFACT_REGISTRY': Table(
        name='EXTRACTION_ARTIFACT_REGISTRY',
        columns=(
        Column('artifact_id', 'VARCHAR', False),
        Column('artifact_kind', 'VARCHAR', False),
        Column('source_kind', 'VARCHAR', False),
        Column('parent_artifact_id', 'VARCHAR', True),
        Column('canonical_derivation_id', 'VARCHAR', True),
        Column('raw_artifact_sha256', 'VARCHAR(64)', True),
        Column('artifact_sha256', 'VARCHAR(64)', False),
        Column('artifact_bytes', 'NUMBER(38,0)', True),
        Column('extraction_schema_version', 'VARCHAR', False),
        Column('rules_version', 'VARCHAR', True),
        Column('markdown_conversion_id', 'VARCHAR', True),
        Column('extraction_id', 'VARCHAR', True),
        Column('airflow_run_id', 'VARCHAR', True),
        Column('prompt_version', 'VARCHAR', True),
        Column('provider', 'VARCHAR', True),
        Column('model', 'VARCHAR', True),
        Column('stage_path', 'VARCHAR', False),
        Column('registered_by', 'VARCHAR', True),
        Column('registered_at', 'TIMESTAMP_TZ', False)
        ),
        primary_key=('artifact_id',),
        foreign_keys=(
        ('PARENT_ARTIFACT_ID', 'EXTRACTION_ARTIFACT_REGISTRY', 'ARTIFACT_ID'),
        )
    ),

    'RELATIONALISATION_RUN': Table(
        name='RELATIONALISATION_RUN',
        columns=(
        Column('run_id', 'VARCHAR', False),
        Column('artifact_id', 'VARCHAR', False),
        Column('artifact_sha256', 'VARCHAR(64)', False),
        Column('relational_schema_version', 'VARCHAR', False),
        Column('extraction_schema_version', 'VARCHAR', True),
        Column('git_sha', 'VARCHAR', True),
        Column('dbt_invocation_id', 'VARCHAR', True),
        Column('runner', 'VARCHAR', True),
        Column('input_hw_set_count', 'NUMBER(38,0)', True),
        Column('input_opening_count', 'NUMBER(38,0)', True),
        Column('input_opening_group_count', 'NUMBER(38,0)', True),
        Column('input_component_line_count', 'NUMBER(38,0)', True),
        Column('output_hw_set_rows', 'NUMBER(38,0)', True),
        Column('output_opening_rows', 'NUMBER(38,0)', True),
        Column('output_opening_group_rows', 'NUMBER(38,0)', True),
        Column('output_component_line_rows', 'NUMBER(38,0)', True),
        Column('status', 'VARCHAR', False),
        Column('error_code', 'VARCHAR', True),
        Column('started_at', 'TIMESTAMP_TZ', False),
        Column('finished_at', 'TIMESTAMP_TZ', True)
        ),
        primary_key=('run_id',),
        foreign_keys=(
        ('ARTIFACT_ID', 'EXTRACTION_ARTIFACT_REGISTRY', 'ARTIFACT_ID'),
        )
    ),

    'RAW_HW_SETS': Table(
        name='RAW_HW_SETS',
        columns=(
        Column('artifact_id', 'VARCHAR', False),
        Column('source_json_path', 'VARCHAR', False),
        Column('set_ordinal', 'NUMBER(38,0)', False),
        Column('hardware_set_ref', 'VARCHAR', False),
        Column('hardware_set_label', 'VARCHAR', False),
        Column('description', 'VARCHAR', True),
        Column('fire_rating_raw', 'VARCHAR', True),
        Column('quantity_basis', 'VARCHAR', True),
        Column('operational_description', 'VARCHAR', True),
        Column('notes', 'VARCHAR', True),
        Column('source_page_numbers', 'ARRAY', False),
        Column('source_raw_text', 'VARCHAR', False),
        Column('run_id', 'VARCHAR', False),
        Column('artifact_sha256', 'VARCHAR(64)', False)
        ),
        primary_key=('artifact_id', 'source_json_path'),
        foreign_keys=(
        ('ARTIFACT_ID', 'EXTRACTION_ARTIFACT_REGISTRY', 'ARTIFACT_ID'),
        ('RUN_ID', 'RELATIONALISATION_RUN', 'RUN_ID')
        )
    ),

    'RAW_OPENINGS': Table(
        name='RAW_OPENINGS',
        columns=(
        Column('artifact_id', 'VARCHAR', False),
        Column('source_json_path', 'VARCHAR', False),
        Column('opening_ordinal', 'NUMBER(38,0)', False),
        Column('parent_hardware_set_ref', 'VARCHAR', False),
        Column('opening_tag', 'VARCHAR', False),
        Column('hardware_set_refs', 'ARRAY', False),
        Column('description', 'VARCHAR', True),
        Column('opening_type', 'VARCHAR', True),
        Column('handing', 'VARCHAR', True),
        Column('door_material', 'VARCHAR', True),
        Column('frame_material', 'VARCHAR', True),
        Column('notes', 'VARCHAR', True),
        Column('dim_width', 'NUMBER(38,10)', True),
        Column('dim_leaf_widths', 'ARRAY', True),
        Column('dim_height', 'NUMBER(38,10)', True),
        Column('dim_thickness', 'NUMBER(38,10)', True),
        Column('dim_unit', 'VARCHAR', True),
        Column('dim_raw_text', 'VARCHAR', True),
        Column('source_page_numbers', 'ARRAY', False),
        Column('source_raw_text', 'VARCHAR', False),
        Column('run_id', 'VARCHAR', False),
        Column('artifact_sha256', 'VARCHAR(64)', False)
        ),
        primary_key=('artifact_id', 'source_json_path'),
        foreign_keys=(
        ('ARTIFACT_ID', 'EXTRACTION_ARTIFACT_REGISTRY', 'ARTIFACT_ID'),
        ('RUN_ID', 'RELATIONALISATION_RUN', 'RUN_ID')
        )
    ),

    'RAW_OPENING_GROUPS': Table(
        name='RAW_OPENING_GROUPS',
        columns=(
        Column('artifact_id', 'VARCHAR', False),
        Column('source_json_path', 'VARCHAR', False),
        Column('group_ordinal', 'NUMBER(38,0)', False),
        Column('parent_hardware_set_ref', 'VARCHAR', False),
        Column('item_ref', 'VARCHAR', False),
        Column('quantity', 'NUMBER(38,10)', True),
        Column('group_type', 'VARCHAR', False),
        Column('range_raw', 'VARCHAR', True),
        Column('description', 'VARCHAR', True),
        Column('handing', 'VARCHAR', True),
        Column('door_material', 'VARCHAR', True),
        Column('frame_material', 'VARCHAR', True),
        Column('dim_width', 'NUMBER(38,10)', True),
        Column('dim_leaf_widths', 'ARRAY', True),
        Column('dim_height', 'NUMBER(38,10)', True),
        Column('dim_thickness', 'NUMBER(38,10)', True),
        Column('dim_unit', 'VARCHAR', True),
        Column('dim_raw_text', 'VARCHAR', True),
        Column('source_page_numbers', 'ARRAY', False),
        Column('source_raw_text', 'VARCHAR', False),
        Column('run_id', 'VARCHAR', False),
        Column('artifact_sha256', 'VARCHAR(64)', False)
        ),
        primary_key=('artifact_id', 'source_json_path'),
        foreign_keys=(
        ('ARTIFACT_ID', 'EXTRACTION_ARTIFACT_REGISTRY', 'ARTIFACT_ID'),
        ('RUN_ID', 'RELATIONALISATION_RUN', 'RUN_ID')
        )
    ),

    'RAW_COMPONENT_LINES': Table(
        name='RAW_COMPONENT_LINES',
        columns=(
        Column('artifact_id', 'VARCHAR', False),
        Column('source_json_path', 'VARCHAR', False),
        Column('line_ordinal', 'NUMBER(38,0)', False),
        Column('parent_hardware_set_ref', 'VARCHAR', False),
        Column('hardware_set_ref', 'VARCHAR', False),
        Column('quantity', 'NUMBER(38,10)', True),
        Column('quantity_unit', 'VARCHAR', True),
        Column('component_description', 'VARCHAR', True),
        Column('manufacturer', 'VARCHAR', True),
        Column('product_code', 'VARCHAR', True),
        Column('product_specification', 'VARCHAR', True),
        Column('size', 'VARCHAR', True),
        Column('finish', 'VARCHAR', True),
        Column('provided_by', 'VARCHAR', True),
        Column('notes', 'VARCHAR', True),
        Column('source_page_numbers', 'ARRAY', False),
        Column('source_raw_text', 'VARCHAR', False),
        Column('run_id', 'VARCHAR', False),
        Column('artifact_sha256', 'VARCHAR(64)', False)
        ),
        primary_key=('artifact_id', 'source_json_path'),
        foreign_keys=(
        ('ARTIFACT_ID', 'EXTRACTION_ARTIFACT_REGISTRY', 'ARTIFACT_ID'),
        ('RUN_ID', 'RELATIONALISATION_RUN', 'RUN_ID')
        )
    )
    }
)