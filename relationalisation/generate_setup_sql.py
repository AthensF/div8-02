"""Generate sql/relationalisation/01_setup.sql from the authoritative DDL files.

Snowsight cannot include local files, so the six table definitions are
embedded verbatim between generated markers. The offline test suite verifies
the worksheet is byte-identical to regeneration, preventing a second editable
copy of the physical schema.
"""

from .contract import DDL_FILES
from .settings import (
    DATABASE,
    FIXTURE_STAGE_NAME,
    PUBLISHED_SCHEMA,
    ROOT,
    SCHEMA_DIR,
    SCRATCH_SCHEMA,
)

SETUP_PATH = ROOT / "sql" / "relationalisation" / "01_setup.sql"


def generate_setup_sql():
    blocks = []
    for filename in DDL_FILES:
        payload = (SCHEMA_DIR / filename).read_text(encoding="utf-8").strip()
        blocks.append(
            f"-- >>> generated from schemas/relational/v1.0.0/{filename} — do not edit inline\n"
            f"{payload}\n"
            f"-- <<< end {filename}"
        )
    ddl_section = "\n\n".join(blocks)
    return f"""-- ============================================================================
-- 01_setup.sql — V1 relationalisation development sandbox (REVIEW BEFORE RUN)
--
-- GENERATED WORKSHEET: the six table definitions between the generated
-- markers are verbatim copies of schemas/relational/v1.0.0/. Regenerate with:
--   .venv/bin/python -m relationalisation.generate_setup_sql
--
-- Fresh install only. The block stops on collision. Snowflake DDL commits
-- individually: inspect any partial install, never use this as a migration.
-- ============================================================================

-- 1. Select the approved setup role and warehouse in Snowsight first.
select current_role(), current_warehouse();
use secondary roles none;
use database {DATABASE};

-- 2. Preflight: these schemas must not already exist with other content.
show schemas like '{PUBLISHED_SCHEMA}' in database {DATABASE};
show schemas like '{SCRATCH_SCHEMA}' in database {DATABASE};

-- 3. Isolated schemas: published contract tables vs dbt candidate scratch.
execute immediate $$
declare
    collisions integer;
    occupied exception (-20001, 'Sandbox already exists or context is incorrect. Stop and inspect.');
begin
    select count(*) into :collisions from {DATABASE}.information_schema.schemata
    where schema_name in ('{PUBLISHED_SCHEMA}', '{SCRATCH_SCHEMA}');
    if (collisions <> 0 or current_database() <> '{DATABASE}' or current_warehouse() is null) then
        raise occupied;
    end if;
create schema {DATABASE}.{PUBLISHED_SCHEMA}
    comment = 'V1 relationalisation development: six DDL-owned contract tables';
create schema {DATABASE}.{SCRATCH_SCHEMA}
    comment = 'V1 relationalisation development: transient run-scoped dbt candidates only';

-- 4. Fixture-only stage for explicitly approved development fixtures.
--    Production document artifacts are never uploaded here; they are read
--    from the upstream extraction stage.
create stage {DATABASE}.{PUBLISHED_SCHEMA}.{FIXTURE_STAGE_NAME}
    comment = 'V1 relationalisation development fixtures: content-addressed hardware schedules';

-- 5. JSON file format for direct stage reads in the candidate models.
create file format {DATABASE}.{PUBLISHED_SCHEMA}.RELATIONALISATION_JSON
    type = json multi_line = true strip_null_values = false allow_duplicate = false
    comment = 'V1 relationalisation: hardware schedule stage reads';

-- 6. The six authoritative contract tables, verbatim from the versioned DDL.
use schema {DATABASE}.{PUBLISHED_SCHEMA};

{ddl_section}
end;
$$;

-- 7. Verification: exactly these six tables, nothing else.
show tables in schema {DATABASE}.{PUBLISHED_SCHEMA};

select table_name, table_type
from {DATABASE}.information_schema.tables
where table_schema = '{PUBLISHED_SCHEMA}'
order by table_name;

-- Column shape cross-check for one entity table (repeat per table as needed):
select ordinal_position, column_name, data_type, is_nullable
from {DATABASE}.information_schema.columns
where table_schema = '{PUBLISHED_SCHEMA}' and table_name = 'RAW_COMPONENT_LINES'
order by ordinal_position;
"""


def write_setup_sql():
    SETUP_PATH.parent.mkdir(parents=True, exist_ok=True)
    content = generate_setup_sql()
    if not SETUP_PATH.exists() or SETUP_PATH.read_text() != content:
        SETUP_PATH.write_text(content)
    return SETUP_PATH


if __name__ == "__main__":
    print(write_setup_sql())
