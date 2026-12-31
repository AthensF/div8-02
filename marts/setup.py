"""Generate reviewable mart DDL from the versioned three-table contract."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = ROOT / "schemas/marts/v1.0.0"
DDL = tuple(sorted(SCHEMA_DIR.glob("[0-9][0-9]_*.sql")))


def setup_sql():
    return (
        "use database BOOTCAMP;\n"
        "create schema if not exists STUDENT_MOMO98_DIV8_MART_DEV;\n"
        "use schema STUDENT_MOMO98_DIV8_MART_DEV;\n\n"
        + "\n\n".join(path.read_text().rstrip() for path in DDL) + "\n"
    )
