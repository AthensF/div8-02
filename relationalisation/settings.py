"""Environment-scoped names, validation and Snowflake connection helpers.

Published contract tables live in the published schema; run-scoped dbt
candidate tables live in the scratch schema. Only the isolated development
namespaces are supported.
"""

import json
import os
import re
from pathlib import Path

import snowflake.connector

IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,254}")
RUN_ID = re.compile(r"[0-9A-Fa-f]{32}")
SHA256 = re.compile(r"[0-9a-f]{64}")
ARTIFACT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,252}")
STAGE_PATH = re.compile(r"@[A-Za-z0-9_.$]+(/[A-Za-z0-9][A-Za-z0-9_.-]*)+/[A-Za-z0-9][A-Za-z0-9_.-]*")

DATABASE = "BOOTCAMP"
PUBLISHED_SCHEMA = "STUDENT_MOMO98_DIV8_REL_DEV"
SCRATCH_SCHEMA = "STUDENT_MOMO98_DIV8_REL_WAP_DEV"
FIXTURE_STAGE_NAME = "RELATIONALISATION_FIXTURE_STAGE"
UPSTREAM_SCHEMA = "STUDENT_MOMO98_DIV8"
UPSTREAM_REGISTRY = "SEMANTIC_EXTRACTION_REGISTRY"
UPSTREAM_STAGE = "SEMANTIC_EXTRACTION_STAGE"

RELATIONAL_SCHEMA_VERSION = "1.0.0"
EXTRACTION_SCHEMA_VERSION = "1.0.0"
ARTIFACT_FILENAME = "hardware_schedule.json"
LINEAGE_FILENAME = "lineage.json"

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = ROOT / "schemas" / "relational" / f"v{RELATIONAL_SCHEMA_VERSION}"
WORK_ROOT = ROOT / ".div8" / "relationalisation"
LOCK_ROOT = Path.home() / ".div8" / "locks" / DATABASE / PUBLISHED_SCHEMA


class RelationalisationError(Exception):
    """A sanitized failure code suitable for logs and the run registry."""


def require_identifier(value, label):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise RelationalisationError(f"invalid_{label}")
    return value


def require_run_id(value):
    if not isinstance(value, str) or not RUN_ID.fullmatch(value):
        raise RelationalisationError("invalid_run_id")
    return value.upper()


def require_sha256(value):
    if not isinstance(value, str) or not SHA256.fullmatch(value):
        raise RelationalisationError("invalid_sha256")
    return value


def require_artifact_id(value):
    if not isinstance(value, str) or not ARTIFACT_ID.fullmatch(value) or ".." in value:
        raise RelationalisationError("invalid_artifact_id")
    return value


def require_stage_path(value):
    allowed = (
        f"@{DATABASE}.{UPSTREAM_SCHEMA}.{UPSTREAM_STAGE}/",
        f"@{DATABASE}.{PUBLISHED_SCHEMA}.{FIXTURE_STAGE_NAME}/",
    )
    if (
        not isinstance(value, str)
        or not STAGE_PATH.fullmatch(value)
        or ".." in value
        or not value.startswith(allowed)
    ):
        raise RelationalisationError("invalid_stage_path")
    if not value.endswith(f"/{ARTIFACT_FILENAME}"):
        raise RelationalisationError("stage_path_not_schedule_artifact")
    return value


def validated_names():
    return (
        require_identifier(DATABASE, "database"),
        require_identifier(PUBLISHED_SCHEMA, "published_schema"),
        require_identifier(SCRATCH_SCHEMA, "scratch_schema"),
    )


def published_namespace():
    database, schema, _ = validated_names()
    return f"{database}.{schema}"


def scratch_namespace():
    database, _, scratch = validated_names()
    return f"{database}.{scratch}"


def published_table(name):
    return f"{published_namespace()}.{require_identifier(name, 'table')}"


def scratch_table(name):
    return f"{scratch_namespace()}.{require_identifier(name, 'table')}"


def candidate_relation(logical, run_id):
    """Physical run-scoped candidate relation name, allowlisted by construction."""
    require_identifier(logical, "candidate_logical_name")
    if logical not in CANDIDATE_LOGICAL_NAMES:
        raise RelationalisationError("unknown_candidate_logical_name")
    return f"{logical.upper()}__{require_run_id(run_id)}"


CANDIDATE_LOGICAL_NAMES = (
    "candidate_hw_sets",
    "candidate_openings",
    "candidate_opening_groups",
    "candidate_component_lines",
)

ENTITY_TABLES = ("RAW_HW_SETS", "RAW_OPENINGS", "RAW_OPENING_GROUPS", "RAW_COMPONENT_LINES")
ENTITY_TO_CANDIDATE = dict(zip(ENTITY_TABLES, CANDIDATE_LOGICAL_NAMES))


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp.chmod(0o600)
    temp.replace(path)


def role_for(purpose):
    """Resolve the runtime role. Environments that provide isolated roles set
    DIV8_REGISTER_ROLE / DIV8_DBT_ROLE / DIV8_PUBLISH_ROLE and they must be
    distinct. Development sandboxes with a single available role fall back to
    SNOWFLAKE_ROLE — a documented limitation, never a silent downgrade."""
    keys = ("PUBLISH", "DBT", "REGISTER")
    explicit = {key: os.getenv(f"DIV8_{key}_ROLE") for key in keys}
    if all(explicit.values()) and len(set(explicit.values())) == len(keys):
        return require_identifier(explicit[purpose], "role").upper()
    fallback = os.getenv("SNOWFLAKE_ROLE")
    if not fallback and not explicit.get(purpose):
        raise RelationalisationError("missing_role_settings")
    return require_identifier(explicit.get(purpose) or fallback, "role").upper()


def connection(purpose="PUBLISH"):
    """Never inherit a setup role or secondary privileges from the interactive session."""

    keys = ("SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER", "SNOWFLAKE_WAREHOUSE", "SNOWFLAKE_PRIVATE_KEY_PATH")
    missing = [name for name in keys if not os.environ.get(name)]
    if missing:
        raise RelationalisationError("missing_connection_settings:" + ",".join(missing))
    account, user, warehouse, key_path = (os.environ[name] for name in keys)
    role = role_for(purpose)
    database, published, _ = validated_names()
    params = {
        "account": account,
        "user": user,
        "role": role,
        "warehouse": warehouse,
        "private_key_file": str(Path(key_path).expanduser()),
        "authenticator": "SNOWFLAKE_JWT",
        "database": database,
        "schema": published,
        "autocommit": True,
        "login_timeout": 30,
        "network_timeout": 60,
    }
    password = os.getenv("DBT_ENV_SECRET_SNOWFLAKE_PRIVATE_KEY_PASSPHRASE")
    if password:
        params["private_key_password"] = password
    conn = snowflake.connector.connect(**params)
    try:
        with conn.cursor() as cursor:
            cursor.execute("use secondary roles none")
            cursor.execute("select current_database(), current_schema(), current_role()")
            if tuple(cursor.fetchone()) != (DATABASE, PUBLISHED_SCHEMA, role):
                raise RelationalisationError("unexpected_session")
        return conn
    except Exception:
        conn.close()
        raise


def rows_as_dicts(cursor):
    return [dict(zip((col.name.lower() for col in cursor.description), row)) for row in cursor.fetchall()]
