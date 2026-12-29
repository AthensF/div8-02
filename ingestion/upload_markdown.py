"""Preflight, upload, or verify Bridgeport Markdown in Snowflake."""

import argparse
import json
import os
from contextlib import closing
from pathlib import Path

from .arrival import WORK, conversion_id_valid, event_id_valid
from .pdf_to_markdown import MARKDOWN, PAGES

DATABASE = "BOOTCAMP"
SCHEMA = "STUDENT_MOMO98_DIV8"
NAMESPACE = f"{DATABASE}.{SCHEMA}"
STAGE_NAME = "DIV8_MARKDOWN_STAGE"
FORMAT_NAME = "DIV8_MARKDOWN_JSON"
TABLE_NAME = "DOCUMENT_MARKDOWN_PAGES"
STAGE = f"@{NAMESPACE}.{STAGE_NAME}"
LANDING_COMMENT = "Division 08 Markdown landing"
TABLE_COMMENT = "Division 08 Markdown landing: one row per physical PDF page per conversion."


def connection():
    import snowflake.connector

    keys = ("SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER", "SNOWFLAKE_ROLE",
            "SNOWFLAKE_WAREHOUSE", "SNOWFLAKE_PRIVATE_KEY_PATH")
    missing = [name for name in keys if not os.environ.get(name)]
    if missing:
        raise ValueError("Missing connection setting(s): " + ", ".join(missing))
    account, user, role, warehouse, key_path = (os.environ[name] for name in keys)
    params = {
        "account": account, "user": user, "role": role, "warehouse": warehouse,
        "private_key_file": str(Path(key_path).expanduser()),
        "authenticator": "SNOWFLAKE_JWT", "database": DATABASE, "schema": SCHEMA,
        "login_timeout": 30, "network_timeout": 60,
    }
    password = os.getenv("DBT_ENV_SECRET_SNOWFLAKE_PRIVATE_KEY_PASSPHRASE")
    if password:
        params["private_key_password"] = password
    return snowflake.connector.connect(**params)


def _rows(cursor):
    return [dict(zip((col.name.lower() for col in cursor.description), row)) for row in cursor.fetchall()]


def assert_target_session(cursor):
    cursor.execute("select current_database(), current_schema(), current_warehouse(), current_role()")
    expected = (DATABASE, SCHEMA, os.environ["SNOWFLAKE_WAREHOUSE"], os.environ["SNOWFLAKE_ROLE"])
    if tuple((value or "").upper() for value in cursor.fetchone()) != tuple(v.upper() for v in expected):
        raise ValueError(f"Unexpected Snowflake session context; expected {NAMESPACE} and configured warehouse/role")


def preflight(cursor):
    assert_target_session(cursor)
    for kind, name, comment in (
        ("STAGES", STAGE_NAME, LANDING_COMMENT),
        ("FILE FORMATS", FORMAT_NAME, LANDING_COMMENT),
        ("OBJECTS", TABLE_NAME, TABLE_COMMENT),
    ):
        cursor.execute(f"show {kind} like '{name}' in schema {NAMESPACE}")
        for row in _rows(cursor):
            if row["name"].upper() == name and (
                row["comment"] != comment or (kind == "OBJECTS" and row["kind"] != "TABLE")
            ):
                raise ValueError(f"{NAMESPACE}.{name} exists but is not a Division 08 landing object")


def _stage_files(cursor, conversion_id):
    cursor.execute(f"list {STAGE}/{conversion_id}/")
    return {row["name"].rsplit("/", 1)[-1] for row in _rows(cursor)}


def _check_stage(cursor, conversion_id):
    if not {MARKDOWN, PAGES} <= _stage_files(cursor, conversion_id):
        raise ValueError("Expected both Markdown and JSONL in the staged conversion")


def upload(cursor, conversion_id, directory):
    for name in (MARKDOWN, PAGES):
        with (directory / name).open("rb") as stream:
            cursor.execute(f"put file:///upload/{name} {STAGE}/{conversion_id}/ "
                           "auto_compress=false overwrite=false", file_stream=stream)
            result = _rows(cursor)
        if len(result) != 1 or result[0]["status"].upper() not in {"UPLOADED", "SKIPPED"}:
            raise ValueError(f"Snowflake PUT did not upload or reuse {name}")
        print(f"{name}: {result[0]['status']}")
    _check_stage(cursor, conversion_id)


def verify(cursor, conversion_id, directory):
    from tempfile import TemporaryDirectory

    _check_stage(cursor, conversion_id)
    with TemporaryDirectory() as temp:
        cursor.execute(f"get {STAGE}/{conversion_id}/{MARKDOWN} file://{temp}/")
        if (Path(temp) / MARKDOWN).read_bytes() != (directory / MARKDOWN).read_bytes():
            raise ValueError("Staged Markdown differs from the local artifact")

    expected = [json.loads(line) for line in (directory / PAGES).read_text(encoding="utf-8").splitlines()]
    cursor.execute(f"select page_id, pdf_page_number, markdown, source_pdf_sha256 "
                   f"from {NAMESPACE}.{TABLE_NAME} where conversion_id = %s order by pdf_page_number",
                   (conversion_id,))
    actual = cursor.fetchall()
    fields = ("page_id", "pdf_page_number", "markdown", "source_pdf_sha256")
    if actual != [tuple(row[field] for field in fields) for row in expected]:
        raise ValueError("Snowflake page rows differ from the local conversion")
    print(f"Verified staged Markdown and {len(expected)} Snowflake page rows")


def main():
    from snowflake.connector.errors import Error

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preflight", "upload", "verify"))
    parser.add_argument("--conversion-id")
    parser.add_argument("--output", type=Path, help="Directory containing the conversion directory")
    parser.add_argument("--event-id", help="Alternatively, use the specified Airflow event workspace")
    args = parser.parse_args()
    directory = None
    if args.action != "preflight":
        if not conversion_id_valid(args.conversion_id) or (args.output is None) == (args.event_id is None):
            parser.error("provide a valid --conversion-id and exactly one of --output or --event-id")
        if args.event_id is not None and not event_id_valid(args.event_id):
            parser.error("invalid event ID")
        directory = (args.output if args.output is not None else WORK / args.event_id) / args.conversion_id

    try:
        with closing(connection()) as conn, closing(conn.cursor()) as cursor:
            preflight(cursor)
            if args.action == "preflight":
                print(f"Verified Snowflake session: {NAMESPACE}")
            elif args.action == "upload":
                upload(cursor, args.conversion_id, directory)
            else:
                verify(cursor, args.conversion_id, directory)
    except Error as error:
        parser.exit(1, f"Snowflake {args.action} failed ({error.__class__.__name__}, "
                       f"code {error.errno}, SQLSTATE {error.sqlstate}).\n")
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
