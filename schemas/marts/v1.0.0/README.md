# Component Takeoff Mart V1

Physical authority: `00_takeoff_config.sql`, `01_dim_components.sql`,
`02_fct_component_summary.sql`. Deploy only in the isolated mart development
schema after reviewing grants. These DDLs do not change extraction, canonical
artifacts, or published relational raw tables.

Config entries are immutable after activation. A revision consists of one
`ARTIFACT` entry and optional set-pointer entries; `revision_sha256` binds the
complete snapshot. The highest fully activated revision is current. A missing
revision uses `NO_CONFIG`; no default basis or unit is invented. Snowflake
standard-table PK/FK constraints are informational; the mart audits enforce
uniqueness and referential integrity.

Identity rule `1.0.0`: non-NULL product codes identify exact six-field tuples
within the artifact, provisionally. NULL-coded lines remain distinct. Quantity
rule `1.0.0`: positional set counts, effective basis and unit under
set > artifact > extracted precedence. `PARTIAL` stores only a known subtotal;
`UNKNOWN` stores NULL. The fact's `quantity_unit` is the *effective* unit;
`unit_bucket` preserves NULL distinctly from every printed/configured string.
