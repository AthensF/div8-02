# Relational schema migrations

Schema version directories (`../v1.0.0/`, `../v1.1.0/`, …) describe the
**desired** database structure at that release and are immutable once
released. Files in this directory describe how an **existing** database
moves between two released versions.

## Conventions

- Naming: `v<from>_to_<to>.sql`, e.g. `v1.0.0_to_v1.1.0.sql`.
- Forward-only, applied in version order; record both endpoints in a header
  comment (source version, target version, rationale, compat notes).
- Use explicit `ALTER TABLE …` statements. Do **not** rely on
  `CREATE TABLE IF NOT EXISTS` to change existing tables — it silently
  passes while leaving the old structure in place.
- Prefer additive changes (new nullable columns, new tables). Destructive
  changes (drops, type narrowing, grain/key changes) are **major** releases:
  document data-preservation steps (copy-out, recreate, copy-in) in the
  script header.
- Include a verification query at the end of each migration (row counts,
  sample joins) and note rollback steps where a rollback is possible.
- Keep production and fixture schemas versioned identically; apply the same
  migration to both.

## Version increments

| Change | Increment |
|---|---|
| Breaking change to grain, keys or contract | Major (`v1.x.x` → `v2.0.0`) |
| Backwards-compatible schema addition | Minor |
| Non-breaking documentation/implementation correction | Patch |
