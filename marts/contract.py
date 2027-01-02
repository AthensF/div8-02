"""Read the mart physical contract and detect deployed column drift."""

from relationalisation.contract import check_columns, parse_ddl
from relationalisation.settings import rows_as_dicts

from .config import DATABASE, SCHEMA
from .setup import DDL


def load_mart_contract():
    tables = {}
    for path in DDL:
        table = parse_ddl(path.read_text(), path.name)
        tables[table.name] = table
    if set(tables) != {"TAKEOFF_CONFIG", "DIM_COMPONENTS", "FCT_COMPONENT_SUMMARY"}:
        raise ValueError("mart_ddl_table_set_mismatch")
    return tables


def verify_mart_schema(cursor):
    for table in load_mart_contract().values():
        cursor.execute(
            f"""select column_name, ordinal_position, data_type, character_maximum_length,
            numeric_precision, numeric_scale, is_nullable from {DATABASE}.information_schema.columns
            where table_schema=%s and table_name=%s order by ordinal_position""",
            (SCHEMA, table.name),
        )
        check_columns(table, rows_as_dicts(cursor))
