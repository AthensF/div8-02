# V1 schedule normalization

`normalize_v1(raw_bytes)` is a provider-independent, deterministic transform
from validated V1 `HardwareSchedule` bytes to separately identified V1 JSON.
It never modifies the original input or the Pydantic schema. Rule version
`1.0.0` changes only `opening_groups[*].item_ref` when it matches the existing
documented printed `Item #N` pattern, including its case/whitespace variants.
Leading zeros are preserved; unsupported values are flagged and not changed.
Rule version `1.1.0` additionally recognises a single bare `#N` in
`opening_groups[*].item_ref`. It does not reinterpret other identifier
fields or combined references. Historical replay still defaults to
`1.0.0`; the general evaluation CLI explicitly selects the newer rules.

Each result includes canonical UTF-8 bytes, source and output SHA-256 hashes,
a stable derivation ID, and JSON-Pointer-level records for every group
(`transformed`, `already_canonical`, or `unrecognized`). A same-set identifier
collision aborts before producing output and reports both original paths.
Repeat normalization yields identical canonical bytes and no new changes.
Input and output are independently checked against the unchanged strict V1
schema. This module never reads gold to process a prediction.

The current Bridgeport comparison stores canonical gold and model artifacts
under `eval_run/bridgeport_batch_41_60/canonical/`. Production integration is
proposed, not active: keep publishing the original raw extraction; a separate
post-publication task could derive an immutable canonical stage object and
metadata registry row keyed by raw artifact hash and rule version. Relational
models would select only hash-verified canonical records whose raw parent
extraction was validated and successfully published, retaining both hashes
and the rule version for rebuilds.
