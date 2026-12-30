# Extraction schema — v1.0.0

`schema.json` is a **generated** JSON Schema export of the V1 Pydantic
extraction contract. It is not independently editable: the authoritative
definition lives in `semantic_extraction/schemas/v1.py` (`HardwareSchedule`).

## Provenance

Produced by the same serialization the pipeline hashes into
`SEMANTIC_EXTRACTION_REGISTRY.schema_sha256`:

```python
from semantic_extraction.context import schema_bytes, digest
from semantic_extraction.schemas.v1 import HardwareSchedule

payload = schema_bytes(HardwareSchedule)   # compact json_bytes serialization
digest(payload)                            # == sha256 of schema.json
```

| Property | Value |
|---|---|
| Schema version | `1.0.0` |
| Bytes | 5,858 |
| SHA-256 | `1eee40397b41656da0020525cc50ad7e2b83c9d15b600916e03759a4f91e565f` |

Regenerate (from the repository root, with the project venv):

```sh
.venv/bin/python -c "import sys; sys.path.insert(0, '.'); \
  from semantic_extraction.context import schema_bytes; \
  from semantic_extraction.schemas.v1 import HardwareSchedule; \
  open('schemas/extraction/v1.0.0/schema.json','wb').write(schema_bytes(HardwareSchedule))"
```

## Relationship to other contracts

| Representation | Authority |
|---|---|
| `semantic_extraction/schemas/v1.py` (Pydantic) | Extraction structure |
| `schemas/extraction/v1.0.0/schema.json` | Generated export (this file) |
| `schemas/relational/v1.0.0/` | Relational projection contract |
| `eval_set/schemas/` | Example instance documents |

The canonical example instance for this version is
`eval_set/schemas/v1.0_hardware_sets.example.json` (filename `v1.0` ==
contract `1.0.0`). It stays under `eval_set/schemas/` — it is test/eval
fixture data (loaded by `semantic_extraction/test_semantic_extraction.py`),
not part of the contract definition, and is not duplicated here.

A byte change here means a new extraction schema version — bump the
directory, never edit a released snapshot in place.
