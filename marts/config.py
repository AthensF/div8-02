"""Immutable, user-attested quantity interpretation revisions."""

import hashlib
import json
import re
from datetime import UTC, datetime

from relationalisation.settings import require_artifact_id, rows_as_dicts

from .project import SET_PATH, MartError

DATABASE = "BOOTCAMP"
SCHEMA = "STUDENT_MOMO98_DIV8_MART_DEV"
TABLE = f"{DATABASE}.{SCHEMA}.TAKEOFF_CONFIG"
RAW = "BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV"
REVISION = re.compile(r"[0-9A-F]{32}\Z")
FIELDS = ("quantity_basis_override", "quantity_unit_override", "reason", "configured_by")


def _entry(value):
    if not isinstance(value, dict) or set(value) != set(FIELDS):
        raise MartError("invalid_config_entry")
    basis, unit, reason, actor = (value[field] for field in FIELDS)
    if basis is not None and basis not in ("PER_SET", "PER_OPENING"):
        raise MartError("invalid_basis_override")
    if unit is not None and (not isinstance(unit, str) or not unit.strip()):
        raise MartError("invalid_unit_override")
    if any(not isinstance(v, str) or not v.strip() for v in (reason, actor)):
        raise MartError("missing_config_provenance")
    return dict(value)


def make_revision(artifact_id, entries):
    require_artifact_id(artifact_id)
    if not isinstance(entries, dict) or "ARTIFACT" not in entries or not entries:
        raise MartError("missing_artifact_config")
    validated = {}
    for scope, entry in entries.items():
        if scope != "ARTIFACT" and not SET_PATH.fullmatch(scope):
            raise MartError("invalid_set_scope")
        validated[scope] = _entry(entry)
    payload = json.dumps([artifact_id, sorted(validated.items())], separators=(",", ":"),
                         ensure_ascii=False, sort_keys=True)
    sha = hashlib.sha256(payload.encode()).hexdigest()
    return {"artifact_id": artifact_id, "config_revision_id": sha[:32].upper(),
            "revision_sha256": sha, "entries": validated}


def current_revision(cursor, artifact_id):
    """Return the highest completely activated immutable snapshot, or None."""
    require_artifact_id(artifact_id)
    cursor.execute(
        f"""select artifact_id,config_revision_id,revision_number,scope_key,
        quantity_basis_override,quantity_unit_override,reason,configured_by,
        activated_at,revision_sha256 from {TABLE}
        where artifact_id=%s and activated_at is not null
        order by revision_number desc,scope_key""", (artifact_id,)
    )
    rows = rows_as_dicts(cursor)
    if not rows:
        return None
    highest = rows[0]["revision_number"]
    selected = [row for row in rows if row["revision_number"] == highest]
    if len({r["config_revision_id"] for r in selected}) != 1:
        raise MartError("ambiguous_config_revision")
    entries = {row["scope_key"]: {key: row[key] for key in FIELDS} for row in selected}
    if len(entries) != len(selected) or len({r["activated_at"] for r in selected}) != 1:
        raise MartError("incomplete_config_revision")
    revision = make_revision(artifact_id, entries)
    if any(
        row["revision_sha256"] != revision["revision_sha256"]
        or row["config_revision_id"] != revision["config_revision_id"]
        for row in selected
    ):
        raise MartError("config_digest_mismatch")
    revision["revision_number"] = highest
    return revision


def activate(cursor, artifact_id, entries):
    """Append an entire revision transactionally; caller holds the artifact lock."""
    revision = make_revision(artifact_id, entries)
    cursor.execute(
        f"select artifact_kind,source_kind from {RAW}.EXTRACTION_ARTIFACT_REGISTRY "
        "where artifact_id=%s", (artifact_id,)
    )
    if cursor.fetchall() != [("canonical", "document")]:
        raise MartError("ineligible_config_artifact")
    cursor.execute(
        f"""select count(*)
        from {RAW}.EXTRACTION_ARTIFACT_REGISTRY a
        join {RAW}.RELATIONALISATION_RUN r on r.artifact_id=a.artifact_id
          and r.artifact_sha256=a.artifact_sha256
        where a.artifact_id=%s and a.artifact_kind='canonical' and a.source_kind='document'
          and a.parent_artifact_id is not null and a.canonical_derivation_id is not null
          and exists (
              select 1 from {RAW}.EXTRACTION_ARTIFACT_REGISTRY parent
              where parent.artifact_id=a.parent_artifact_id
                and parent.artifact_sha256=a.raw_artifact_sha256
                and parent.artifact_kind='raw' and parent.source_kind=a.source_kind)
          and r.status='succeeded' and r.finished_at is not null
          and r.input_hw_set_count=r.output_hw_set_rows
          and r.input_opening_count=r.output_opening_rows
          and r.input_opening_group_count=r.output_opening_group_rows
          and r.input_component_line_count=r.output_component_line_rows
          and r.output_hw_set_rows=(
              select count(*) from {RAW}.RAW_HW_SETS s
              where s.artifact_id=a.artifact_id and s.run_id=r.run_id
                and s.artifact_sha256=a.artifact_sha256)
          and r.output_opening_rows=(
              select count(*) from {RAW}.RAW_OPENINGS o
              where o.artifact_id=a.artifact_id and o.run_id=r.run_id
                and o.artifact_sha256=a.artifact_sha256)
          and r.output_opening_group_rows=(
              select count(*) from {RAW}.RAW_OPENING_GROUPS g
              where g.artifact_id=a.artifact_id and g.run_id=r.run_id
                and g.artifact_sha256=a.artifact_sha256)
          and r.output_component_line_rows=(
              select count(*) from {RAW}.RAW_COMPONENT_LINES l
              where l.artifact_id=a.artifact_id and l.run_id=r.run_id
                and l.artifact_sha256=a.artifact_sha256)
          and not exists (
              select 1 from {RAW}.RAW_HW_SETS s
              where s.artifact_id=a.artifact_id
                and (s.run_id <> r.run_id or s.artifact_sha256 <> a.artifact_sha256))
          and not exists (
              select 1 from {RAW}.RAW_OPENINGS o
              where o.artifact_id=a.artifact_id
                and (o.run_id <> r.run_id or o.artifact_sha256 <> a.artifact_sha256))
          and not exists (
              select 1 from {RAW}.RAW_OPENING_GROUPS g
              where g.artifact_id=a.artifact_id
                and (g.run_id <> r.run_id or g.artifact_sha256 <> a.artifact_sha256))
          and not exists (
              select 1 from {RAW}.RAW_COMPONENT_LINES l
              where l.artifact_id=a.artifact_id
                and (l.run_id <> r.run_id or l.artifact_sha256 <> a.artifact_sha256))""",
        (artifact_id,),
    )
    if cursor.fetchone()[0] == 0:
        raise MartError("config_requires_published_artifact")
    cursor.execute(f"select source_json_path from {RAW}.RAW_HW_SETS where artifact_id=%s",
                   (artifact_id,))
    valid_paths = {row[0] for row in cursor.fetchall()}
    if any(key != "ARTIFACT" and key not in valid_paths for key in entries):
        raise MartError("config_scope_not_published")
    cursor.execute(f"select coalesce(max(revision_number),0) from {TABLE} where artifact_id=%s",
                   (artifact_id,))
    number = cursor.fetchone()[0] + 1
    existing = current_revision(cursor, artifact_id)
    if existing and existing["config_revision_id"] == revision["config_revision_id"]:
        return existing
    cursor.execute(
        f"select count(*) from {TABLE} where artifact_id=%s and config_revision_id=%s",
        (artifact_id, revision["config_revision_id"]),
    )
    if cursor.fetchone()[0]:
        raise MartError("previous_config_snapshot_cannot_be_reactivated")
    cursor.execute(
        f"select count(*) from {TABLE} where artifact_id=%s and revision_number=%s",
        (artifact_id, number),
    )
    if cursor.fetchone()[0]:
        raise MartError("incomplete_prior_config_revision")
    created_at = datetime.now(UTC)
    try:
        cursor.execute("begin")
        for scope, value in sorted(revision["entries"].items()):
            cursor.execute(
                f"""insert into {TABLE}
                (artifact_id,config_revision_id,revision_number,scope_key,
                 quantity_basis_override,quantity_unit_override,reason,configured_by,
                 configured_at,activated_at,revision_sha256)
                values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (artifact_id, revision["config_revision_id"], number, scope,
                 value["quantity_basis_override"], value["quantity_unit_override"],
                 value["reason"], value["configured_by"], created_at, created_at,
                 revision["revision_sha256"]),
            )
    except Exception:
        cursor.execute("rollback")
        raise
    cursor.execute("commit")
    revision["revision_number"] = number
    return revision
