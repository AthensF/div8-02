# Division 08 relational transformation

The transformer reads one gold or predicted extraction snapshot, validates it
with the existing V1 Pydantic contract, and exports four relational CSVs plus
a [reconciliation and summary report](bridgeport/report.md). It neither
changes the source files nor calls an LLM.

## Run locally

From the repository root with Python 3.10+:

```sh
python -m pip install -r eval_run/requirements.txt
python -m tables \
  --input predicted_set/v1.0_bridgeport-1.json \
  --project bridgeport \
  --document-ref "eval_set/bridgeport/Bridgeport - 08-70-00-Hardware-Schedule - REF.pdf" \
  --pdf-page-count 49 \
  --output tables/bridgeport-rerun
python -m unittest tables.test_transform -v
```

Supply `--document-revision` and `--extraction-run-id` only when known. The
evaluation run ID is not an extraction run ID. The output's parent directory
must exist, and the output itself must not exist. Use a new directory for
another export, even for an identical input. Input validation errors stop
the export with the source JSON path, before any tables are published.

The Bridgeport export is in [`bridgeport/`](bridgeport/). ID generation uses
the project, document, optional revision, optional extraction run, and actual
JSON byte hash as the snapshot scope. Reformatting the input changes the hash
and the snapshot-specific IDs. If two independent runs produce identical
bytes, provide distinct extraction run IDs to distinguish them. Unknown run
metadata stays null.

## Model and relationships

```mermaid
erDiagram
    HARDWARE_SETS ||--o{ OPENINGS : "applies to"
    HARDWARE_SETS ||--o{ COMPONENT_LINES : contains
    COMPONENTS ||--|{ COMPONENT_LINES : "is referenced by"

    HARDWARE_SETS {
        VARCHAR hardware_set_id PK
        VARCHAR snapshot_id
        VARCHAR hardware_set_ref
    }
    OPENINGS {
        VARCHAR opening_id PK
        VARCHAR hardware_set_id FK
        VARCHAR record_kind
        VARCHAR opening_tag
        VARCHAR item_ref
    }
    COMPONENT_LINES {
        VARCHAR component_line_id PK
        VARCHAR hardware_set_id FK
        VARCHAR component_id FK
        NUMBER line_ordinal
    }
    COMPONENTS {
        VARCHAR component_id PK
        VARCHAR identity_status
        VARCHAR manufacturer
        VARCHAR product_code
        DECFLOAT quantity
    }
```

- Filter `openings` to `record_kind = 'TAGGED'` to count identifiable physical
  openings. `GROUP` rows represent the listed group once, not a fabricated
  sequence of doors. Keep group quantities separate by source group type.
- An opening in this four-table model has exactly one parent set. The
  transformer rejects a multi-set reference, including a tag repeated under
  different sets, rather than picking one parent or duplicating the door.
  Support for that case requires an `opening_hardware_sets` junction table.
- A component line is an occurrence, even if all its business fields match
  another line. It keeps all attributes and the original line order. Count
  distinct set IDs to find components that recur across sets. Do not count
  component rows as physical units or multiply line quantities by door counts.
- `components.quantity` sums non-null printed line quantities by
  `component_id` in one full-manual snapshot, even when unit or basis is
  unstated. Conflicting explicit units or a mix of per-opening and
  set/unstated quantities suppress the total and are reported. All-null
  quantities remain null. A printed sum of per-opening values is reported
  separately from an order total; it is never multiplied by an opening count.

### Component identity

Use manufacturer and model code as the model key when both are known.
Variant identity also includes finish, size, and full specification text so
order-affecting options are not lost. Conservative matching may keep variants
separate when their specifications differ only in application details. The
transformer removes only surrounding whitespace for this matching; case,
punctuation, and internal whitespace stay significant. Raw values remain on
`component_lines`. Quantity, parent set, supplier responsibility, notes, and
source evidence do not define the product.

| Status | Identity scope and rule |
| --- | --- |
| `model_backed` | Shared variant ID for equal manufacturer, model, finish, size, and nonempty specification. This is schedule evidence, not external catalog verification. |
| `schedule_provisional` | When only the manufacturer is missing: match model, finish, size, nonempty specification, and source description within the same snapshot. Never treat this as a cross-project catalog link. |
| `unresolved` | No clear model code or specification: allocate an ID to the individual line, even when supplier-only instructions or multiple alternatives repeat. |

## CSV and Snowflake

See the [data dictionary](data_dictionary.md) for column details and
[the DDL](schema.sql) for Snowflake types and declared constraints. Primary,
unique, and foreign keys on standard Snowflake tables are informational;
the Python export checks them locally. `components.quantity` belongs to
one snapshot, even though model-backed IDs can recur across snapshots.
Treat each export as a snapshot; do not append multiple snapshots into the
same component-ID keyed table without a snapshot-aware load design.

CSV cells are UTF-8 and quoted. A reserved `\N` cell means null, distinct
from an empty string, and arrays are JSON text (`[]` is an empty array).
Literal values equal to the null marker are rejected rather than converted.
Use a CSV parser because source text can span lines. For a future Snowflake
load, the DDL provides matching file-format options; cast staged arrays
with `PARSE_JSON($n)::ARRAY` and potentially fractional scalar values with
`$n::DECFLOAT`. `DECFLOAT` is used for source measurements and quantities to
avoid imposing a fixed decimal scale. No Snowflake connection or load is
needed for this export.
