# Division 08 table data dictionary

Column names are listed in file order within each table, with the shared
columns appended in the order shown. `Nullable` describes SQL `NULL`;
empty source strings are not replaced with null. CSV `\N` represents
null and arrays use JSON. The original JSON remains the record of evidence.

## Shared source columns

On `hardware_sets`, `openings`, and `component_lines`. Source paths are
zero-based JSON Pointers; physical PDF page numbers are one-based.

| Column | Snowflake type | Nullable | Source or rule |
| --- | --- | --- | --- |
| `project_id` | `VARCHAR` | No | Caller-supplied project identifier. |
| `document_ref` | `VARCHAR` | No | Caller-supplied source document ID or path. |
| `document_revision` | `VARCHAR` | Yes | Caller-supplied document revision when known. |
| `snapshot_id` | `VARCHAR` | No | Versioned deterministic fingerprint of project, document ref, revision, extraction run ID, and SHA-256 of the JSON bytes. |
| `extraction_run_id` | `VARCHAR` | Yes | Caller-supplied extraction run identifier, not an evaluation run ID. |
| `source_json_path` | `VARCHAR` | No | Pointer into the original input JSON, such as `/hardware_sets/53/opening_groups/0`. |
| `source_page_numbers` | `ARRAY` | No | Ordered physical pages from `source.page_numbers`. |
| `source_raw_text` | `VARCHAR` | No | Verbatim `source.raw_text`, including line breaks. |

## `hardware_sets`

One row per set in a snapshot. Natural key: `(snapshot_id, hardware_set_ref)`.

| Column | Snowflake type | Nullable | Source or rule |
| --- | --- | --- | --- |
| `hardware_set_id` | `VARCHAR` | No | PK, derived from the snapshot and original set ref. |
| `hardware_set_ref` | `VARCHAR` | No | Original `hardware_set_ref`, including leading zeros. |
| `hardware_set_label` | `VARCHAR` | No | Original `hardware_set_label`. |
| `description` | `VARCHAR` | Yes | Set `description`. |
| `fire_rating_raw` | `VARCHAR` | Yes | Set `fire_rating_raw` without conversion. |
| `quantity_basis` | `VARCHAR` | Yes | `PER_SET`, `PER_OPENING`, or null as stated in the JSON. |
| `operational_description` | `VARCHAR` | Yes | Set `operational_description`. |
| `notes` | `VARCHAR` | Yes | Set `notes`. |

Then the shared source columns.

## `openings`

One row per tagged opening or grouped source item. Natural key:
`(snapshot_id, record_kind, opening_tag or item_ref)`. The contract's tag
or group identifier must be unique within its record kind and snapshot.

| Column | Snowflake type | Nullable | Source or rule |
| --- | --- | --- | --- |
| `opening_id` | `VARCHAR` | No | PK, derived from the snapshot, record kind, and tag or group item ref. |
| `hardware_set_id` | `VARCHAR` | No | FK to the sole enclosing/assigned hardware set. |
| `record_kind` | `VARCHAR` | No | `TAGGED` from `openings[]`; `GROUP` from `opening_groups[]`. |
| `opening_tag` | `VARCHAR` | Yes | Original opening tag on `TAGGED` rows; null on groups. |
| `item_ref` | `VARCHAR` | Yes | Original `item_ref` on `GROUP` rows; null on tagged rows. |
| `group_type` | `VARCHAR` | Yes | Source `group_type` on groups, e.g. `ELEVATIONS`. |
| `range_raw` | `VARCHAR` | Yes | Group `range_raw`, kept as text, not expanded into tags. |
| `group_quantity` | `DECFLOAT` | Yes | Group `quantity` as provided; null on tagged rows. |
| `description` | `VARCHAR` | Yes | Source `description` for the tagged opening or group. |
| `opening_type` | `VARCHAR` | Yes | Source `opening_type` on tagged rows; null on groups. |
| `handing` | `VARCHAR` | Yes | Source `handing`, unchanged. |
| `door_material` | `VARCHAR` | Yes | Source `door_material`, unchanged. |
| `frame_material` | `VARCHAR` | Yes | Source `frame_material`, unchanged. |
| `notes` | `VARCHAR` | Yes | Opening `notes`; not present on group records. |
| `dimension_width` | `DECFLOAT` | Yes | `dimensions.width` without inference or conversion. |
| `dimension_leaf_widths` | `ARRAY` | Yes | `dimensions.leaf_widths`; preserves leaf order. |
| `dimension_height` | `DECFLOAT` | Yes | `dimensions.height` without inference or conversion. |
| `dimension_thickness` | `DECFLOAT` | Yes | `dimensions.thickness` without inference or conversion. |
| `dimension_unit` | `VARCHAR` | Yes | `dimensions.unit` as stated; not inferred from magnitude. |
| `dimension_raw_text` | `VARCHAR` | Yes | `dimensions.raw_text`, including irregular expressions. |

Then the shared source columns. A null `dimensions` object produces null
in all dimension columns.

## `component_lines`

One row per logical source line. Natural key: `(hardware_set_id, line_ordinal)`.
Rows with identical requirements keep different keys if they are distinct
occurrences.

| Column | Snowflake type | Nullable | Source or rule |
| --- | --- | --- | --- |
| `component_line_id` | `VARCHAR` | No | PK, derived from the parent set ID and ordinal. |
| `hardware_set_id` | `VARCHAR` | No | FK to `hardware_sets`. |
| `component_id` | `VARCHAR` | No | FK to `components`, including unresolved identities. |
| `line_ordinal` | `NUMBER(38, 0)` | No | One-based position within the parent `component_lines` array. |
| `hardware_set_ref` | `VARCHAR` | No | Source line `hardware_set_ref`, checked against the parent. |
| `quantity` | `DECFLOAT` | Yes | Source quantity; never divided or multiplied by opening counts. |
| `quantity_unit` | `VARCHAR` | Yes | Source unit, if explicitly extracted. |
| `component_description` | `VARCHAR` | Yes | Source line label, not a unique product name or type. |
| `manufacturer` | `VARCHAR` | Yes | Source manufacturer or abbreviation, not inferred. |
| `product_code` | `VARCHAR` | Yes | Source primary product code (not necessarily an order number). |
| `finish` | `VARCHAR` | Yes | Source finish code or text. |
| `size` | `VARCHAR` | Yes | Size of the component as text, not associated door dimensions. |
| `product_specification` | `VARCHAR` | Yes | Full source product text or requirement, including embedded options. |
| `provided_by` | `VARCHAR` | Yes | Source supplier or trade responsibility. |
| `notes` | `VARCHAR` | Yes | Source line notes. |
| `quantity_basis` | `VARCHAR` | Yes | Copied from the parent set; no fallback basis. |

Then the shared source columns. Quantity reconciliation checks every line.
The report also reconciles strictly comparable buckets by component ID,
explicit unit, and explicit basis, separately from `components.quantity`.

## `components`

One row per component identity within the exported snapshot. Versioned component IDs are
derived from the model and variant fields, the snapshot-scoped provisional
key, or the individual source line ID as described in the [model](README.md).

| Column | Snowflake type | Nullable | Source or rule |
| --- | --- | --- | --- |
| `component_id` | `VARCHAR` | No | Deterministic PK. |
| `identity_status` | `VARCHAR` | No | `model_backed`, `schedule_provisional`, or `unresolved`. |
| `manufacturer` | `VARCHAR` | Yes | `component_lines.manufacturer` with outer whitespace trimmed. |
| `product_code` | `VARCHAR` | Yes | `component_lines.product_code` with outer whitespace trimmed. |
| `finish` | `VARCHAR` | Yes | `component_lines.finish` with outer whitespace trimmed. |
| `size` | `VARCHAR` | Yes | `component_lines.size` with outer whitespace trimmed. |
| `product_specification` | `VARCHAR` | Yes | `component_lines.product_specification` with outer whitespace trimmed; internal wording retained. |
| `quantity` | `DECFLOAT` | Yes | Sum of non-null line quantities for this component in the snapshot. Null when none is stated or the contributing lines have conflicting explicit units or incompatible bases. |

Blank component identity values become null here, not on the original
line. No canonical description or taxonomy is invented. Join back through
`component_lines` for the verbatim labels, all source citations, and
project, document, and snapshot context.

The sum uses quantities as printed, including repeated source occurrences.
Unknown units or basis do not block a sum; no unit is inferred and no quantity
is multiplied by opening counts. Explicitly per-opening quantities cannot
be combined with set or unstated quantities. A sum of only per-opening
values is flagged in the report and is not a project order total.
