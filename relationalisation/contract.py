"""Read the physical contract, then check Snowflake without ever migrating it."""

import hashlib
import re
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from .settings import (
    DATABASE,
    ENTITY_TABLES,
    ENTITY_TO_CANDIDATE,
    PUBLISHED_SCHEMA,
    SCHEMA_DIR,
    SCRATCH_SCHEMA,
    RelationalisationError,
    candidate_relation,
    published_namespace,
    rows_as_dicts,
)

DDL_FILES = tuple(sorted(p.name for p in SCHEMA_DIR.glob("[0-9][0-9]_*.sql")))


@dataclass(frozen=True)
class Column:
    name: str
    snowflake_type: str
    nullable: bool

    @property
    def type_name(self):
        return self.snowflake_type.split("(")[0].lower()


@dataclass(frozen=True)
class Table:
    name: str
    columns: tuple
    primary_key: tuple
    foreign_keys: tuple

    @property
    def column_names(self):
        return tuple(c.name for c in self.columns)

    def column(self, name):
        return self.columns[self.column_names.index(name)]


def parse_ddl(text, filename):
    statements = sqlglot.parse(text, read="snowflake")
    if len(statements) != 1 or not isinstance(statements[0], exp.Create) or statements[0].kind != "TABLE":
        raise RelationalisationError(f"unsupported_ddl:{filename}")
    schema = statements[0].this
    columns, pk, fks = [], (), []
    for item in schema.expressions:
        if isinstance(item, exp.ColumnDef):
            kind = item.args["kind"].sql(dialect="snowflake").replace(" ", "")
            kind = kind.replace("DECIMAL", "NUMBER").replace("TIMESTAMPTZ", "TIMESTAMP_TZ")
            if not re.fullmatch(r"VARCHAR(\(\d+\))?|NUMBER\(\d+,\d+\)|ARRAY|TIMESTAMP_TZ", kind):
                raise RelationalisationError(f"unsupported_type:{kind}")
            constraints = [c.kind for c in item.constraints]
            nulls = [c for c in constraints if isinstance(c, exp.NotNullColumnConstraint)]
            if len(nulls) != 1 or any(
                not isinstance(c, (exp.NotNullColumnConstraint, exp.CommentColumnConstraint))
                for c in constraints
            ):
                raise RelationalisationError("unsupported_column_constraint")
            columns.append(Column(item.name.lower(), kind, bool(nulls[0].args.get("allow_null"))))
            continue
        if not isinstance(item, exp.Constraint) or len(item.expressions) != 1:
            raise RelationalisationError("unsupported_table_constraint")
        key = item.expressions[0]
        if isinstance(key, exp.PrimaryKey) and not pk:
            pk = tuple(c.name.lower() for c in key.expressions)
        elif isinstance(key, exp.ForeignKey):
            ref = key.args["reference"].this
            if len(key.expressions) != 1 or len(ref.expressions) != 1:
                raise RelationalisationError("unsupported_composite_fk")
            fks.append(
                (key.expressions[0].name.upper(), ref.this.name.upper(), ref.expressions[0].name.upper())
            )
        elif not isinstance(key, exp.CheckColumnConstraint):
            raise RelationalisationError("unsupported_key")
    table = Table(schema.this.name.upper(), tuple(columns), pk, tuple(fks))
    if not pk or not set(pk) <= set(table.column_names) or len(set(table.column_names)) != len(columns):
        raise RelationalisationError("invalid_contract")
    return table


def load_contract(schema_dir=SCHEMA_DIR):
    tables = {}
    for filename in DDL_FILES:
        table = parse_ddl((schema_dir / filename).read_text(), filename)
        tables[table.name] = table
    if len(DDL_FILES) != 6 or set(tables) != {
        "EXTRACTION_ARTIFACT_REGISTRY",
        "RELATIONALISATION_RUN",
        *ENTITY_TABLES,
    }:
        raise RelationalisationError("ddl_table_set_mismatch")
    return tables


def contract_digest():
    return hashlib.sha256(b"\0".join((SCHEMA_DIR / name).read_bytes() for name in DDL_FILES)).hexdigest()


def check_columns(table, actual, candidate=False):
    if len(actual) != len(table.columns):
        raise RelationalisationError(f"column_count_drift:{table.name}")
    for index, (column, row) in enumerate(zip(table.columns, actual), 1):
        kind = row["data_type"]
        if kind in ("TEXT", "VARCHAR", "STRING"):
            size = row["character_maximum_length"]
            kind = "VARCHAR" if size == 16777216 else f"VARCHAR({size})"
        if kind in ("NUMBER", "DECIMAL", "NUMERIC"):
            kind = f"NUMBER({row['numeric_precision']},{row['numeric_scale']})"
        if (
            row["column_name"] != column.name.upper()
            or index != row["ordinal_position"]
            or kind != column.snowflake_type
            or (not candidate and (row["is_nullable"] == "YES") != column.nullable)
        ):
            raise RelationalisationError(f"column_drift:{table.name}.{column.name}")


def verify_schema(cursor, run_id=None):
    tables = load_contract()
    for table in tables.values():
        names = [(PUBLISHED_SCHEMA, table.name)]
        if run_id and table.name in ENTITY_TABLES:
            names.append((SCRATCH_SCHEMA, candidate_relation(ENTITY_TO_CANDIDATE[table.name], run_id)))
        for schema, name in names:
            cursor.execute(
                f"""select column_name, ordinal_position, data_type, character_maximum_length,
                numeric_precision, numeric_scale, is_nullable from {DATABASE}.information_schema.columns
                where table_schema=%s and table_name=%s order by ordinal_position""",
                (schema, name),
            )
            check_columns(table, rows_as_dicts(cursor), schema == SCRATCH_SCHEMA)
    cursor.execute(f"show primary keys in schema {published_namespace()}")
    primary = rows_as_dicts(cursor)
    cursor.execute(f"show imported keys in schema {published_namespace()}")
    foreign = rows_as_dicts(cursor)
    for name, table in tables.items():
        pk = tuple(
            r["column_name"].lower()
            for r in sorted(primary, key=lambda r: int(r["key_sequence"]))
            if r["table_name"] == name
        )
        fk = [
            (r["fk_column_name"], r["pk_table_name"], r["pk_column_name"])
            for r in foreign
            if r["fk_table_name"] == name
            and r["pk_schema_name"] == PUBLISHED_SCHEMA
            and r["pk_database_name"] == DATABASE
        ]
        if pk != table.primary_key or sorted(fk) != sorted(table.foreign_keys):
            raise RelationalisationError(f"key_drift:{name}")
