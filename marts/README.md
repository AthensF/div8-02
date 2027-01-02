# Component Takeoff Mart V1

Two business-facing tables (`DIM_COMPONENTS`, `FCT_COMPONENT_SUMMARY`) and one
append-only interpretation input (`TAKEOFF_CONFIG`). The published extraction
and `RAW_*` tables are read-only inputs. Nothing in this package makes an
extraction/LLM call.

## What the numbers mean

One identity is an exact six-field tuple within a canonical artifact *only*
when `product_code IS NOT NULL`. NULL-coded lines remain individual
`UNRESOLVED` occurrences, even if their descriptions match. `MODEL_BACKED`
is not emitted in V1. Different sizes and handedness are not automatically
consolidated. See `IDENTITY_REVIEW_BRIDGEPORT.md` and the read-only
`sql/marts/03_identity_review.sql`.

The fact is grouped by identity and **effective** unit. `COMPLETE` is a
verified total; `PARTIAL` is a known, compatible subtotal (never a statement
of full requirement); `UNKNOWN` has NULL quantity. Counts include *all*
contributing lines. A null unit is a distinct bucket, never `EA`.
`PER_OPENING` multiplies by individually enumerated openings of the
positional parent; opening groups are not expanded.

The reviewed Bridgeport `PER_SET` / `EA` interpretation is recorded in
`examples/bridgeport_per_set.json`.
Set `quantity_basis_override` to `PER_SET` in the `ARTIFACT` entry to
override the basis for the whole artifact. To override just one set, use
its exact positional key (for example `/hardware_sets/0`) in a complete
revision that still includes `ARTIFACT`. dbt reads the pinned active
revision and resolves basis and unit separately: set override, then
artifact override, then extracted value. A NULL override leaves that
field to the next source.
All 90 extracted bases and all 731 extracted units remain NULL. Bridgeport's
review confirmed `EA` explicitly; it is not a fallback for other artifacts.
`PER_SET` counts each printed line quantity once, then sums those quantities
by exact component identity, without multiplying by openings.

## Offline checks (no Snowflake writes)

Run with the existing Python 3.12 virtual environment and installed dbt:

```sh
.venv/bin/python -m unittest discover -s tests/marts -v
.venv/bin/python -m unittest discover -s tests/relationalisation -v
.venv/bin/python -m marts config \
  --artifact-id 'b630e9084d1fb9568f2721a606ade4af12a774df4378518478a7f89a7b55fb7f_canonical_ab6af04bc3c29dd58a34e8f0400d6074d9f922dbfac4a1463d798f7c97685ffa' \
  --file marts/examples/bridgeport_per_set.json
```

The last command computes the proposed revision ID/hash locally; it does
not connect to Snowflake or activate the config. Offline dbt compile uses
`dbt/profiles.example.yml` in a temporary directory and the `marts_dev`
target with validated `mart_*` variables; no SQL is executed remotely.

## Required user attestation before publication

Never publish or republish mart facts for an artifact — including a first
`NO_CONFIG` publication — without first asking the user, explicitly in the
conversation, to confirm the document-specific quantity semantics:

1. **Quantity unit** — what one printed quantity counts (for example `EA`).
2. **Quantity basis** — whether each printed quantity counts once per
   hardware set (`PER_SET`) or once per enumerated opening (`PER_OPENING`).

Record the user's answer as an immutable `TAKEOFF_CONFIG` revision
(`python -m marts config ... --execute`) before the mart run, and pin that
revision in the run. Do not infer the answer from the document, from another
project's precedent, or from the reviewer's earlier adjudications on other
fields: the attestation must be an explicit, per-artifact user decision
because different manufacturers print different conventions.

If the user explicitly declines or defers the decision, only then publish
with `NO_CONFIG` — all facts `UNKNOWN` — and record that the user made that
choice knowingly. Otherwise an unconfigured publication is a process failure,
not a default. This gate exists because Gerrard was first published
unconfigured even though the reviewer already knew the correct semantics;
the correction required a full republication.

## Separate live approval gate

Review `sql/marts/01_setup.sql` and grants before executing any DDL.
It creates `BOOTCAMP.STUDENT_MOMO98_DIV8_MART_DEV` and exactly three
contract tables. The dbt `marts_dev` target creates transient, run-scoped
candidate relations in that schema; it must never target published raw
or the upstream extraction schema. Existing raw WAP roles and tests remain
separate. Snowflake informational PKs/FKs are not enforcement.

After that *separate* approval and applying the setup worksheet, configure
the mart role/target and authorize writes explicitly with
`DIV8_MART_WRITE_APPROVED=yes`. Config activation is a separate, durable
Snowflake write; `python -m marts config --artifact-id ... --file ... --execute`
inserts and activates a full immutable revision. There is no implicit
activation during deployment. Pin and verify the revision digest before
running a mart; `python -m marts run --artifact-id ... --source-run-id ... --config-revision-id ... --execute`
is a manual replay option.
`DIV8_MART_AUTO_TRIGGER=yes`, `DIV8_AIRFLOW_API_URL` and
`DIV8_AIRFLOW_API_TOKEN` opt into the existing Airflow API for post-commit
delivery. Keep the token in the ignored local environment, not DAG conf.
The dispatcher can reconcile successful current raw runs/config snapshots
after downtime. An unavailable Airflow API never reverts a successful raw
WAP run or config activation.

The mart runtime checks source hash, success, counts, positional parents,
active immutable config, dbt manifest/results and candidate rows before
promoting both published tables in one DML transaction. Raw ownership and
config revision are rechecked after the mart write lock is acquired, so a
stale queued build cannot overwrite a newer committed projection. A failed
build or late test leaves the previously published mart projection intact.
The raw WAP transaction itself has not changed.

### First Live Bridgeport Run

1. Run [the read-only preflight](../sql/marts/02_bridgeport_preflight.sql).
   Expect `READY` and raw counts `90 / 426 / 26 / 731`. Use the returned
   `OWNER_RUN_ID`, not a historical successful run or an Airflow run ID.
2. After separate approval, have the setup role review and apply
   [the DDL](../sql/marts/01_setup.sql). It needs permission to create the
   schema and tables and to reference the upstream registry and run tables.
   Check the privileges for the two runtime connections:

   | Connection | Required access |
   | --- | --- |
   | dbt `DIV8_MART_ROLE` | Warehouse, database and schema usage; `SELECT` on the registry, run metadata, the four published `RAW_*` tables, and `TAKEOFF_CONFIG`; create and manage its own transient candidate tables in the mart schema |
   | Python `DIV8_PUBLISH_ROLE` (falls back to `SNOWFLAKE_ROLE` if unset) | Warehouse, database and schema usage; `SELECT` on the same raw inputs, mart tables and dbt candidate tables; `INSERT` on `TAKEOFF_CONFIG`; `INSERT` and `DELETE` on the two published mart tables |

   Grant candidate reads to the Python role if roles are distinct, including
   candidates created by future builds. No mart operation needs to mutate
   upstream tables. Merge the `marts_dev` output from
   [the example profile](../dbt/profiles.example.yml) into the ignored
   `dbt/profiles.yml`; verify key-pair credentials, warehouse, and dbt
   executable (`DIV8_DBT` if not on `PATH`). The example profile alone is
   not used by the runtime.
3. Keep automatic Airflow triggering off for the first run. After separate
   write approval, activate the reviewed `PER_SET` / `EA` revision through the CLI
   (do not insert it by hand), then pass the returned revision ID and the
   preflight owner ID to the gated runner:

   ```sh
   artifact_id='b630e9084d1fb9568f2721a606ade4af12a774df4378518478a7f89a7b55fb7f_canonical_ab6af04bc3c29dd58a34e8f0400d6074d9f922dbfac4a1463d798f7c97685ffa'
   raw_run_id='<OWNER_RUN_ID from preflight>'
   revision_id=$(DIV8_MART_WRITE_APPROVED=yes DIV8_MART_AUTO_TRIGGER=no \
     .venv/bin/python -m marts config --artifact-id "$artifact_id" \
       --file marts/examples/bridgeport_per_set.json --execute) &&
   DIV8_MART_WRITE_APPROVED=yes .venv/bin/python -m marts run \
     --artifact-id "$artifact_id" --source-run-id "$raw_run_id" \
     --config-revision-id "$revision_id" --execute
   ```

   This runs dbt compile, build (`dbt run`), and tests on transient
   candidates, then audits and promotes both tables. Running `dbt run`
   alone does not publish the durable tables.
4. Run [the read-only publication checks](../sql/marts/04_verify_bridgeport_publication.sql)
   and [the identity review](../sql/marts/03_identity_review.sql). Expect 172
   dimension rows, 172 `COMPLETE` fact rows in `EA` covering 731 occurrences,
   and a total of 23,363 EA as a raw-to-mart reconciliation check (not a
   single orderable item). Check that fact lineage pins the approved revision
   and current raw run. Before enabling automation, verify
   Snowflake rollback/retry behavior in the sandbox and Airflow delivery
   separately; Airflow is not required for the first manual run.

### Verified Live Result

Bridgeport was published in `BOOTCAMP.STUDENT_MOMO98_DIV8_MART_DEV` on
2026-12-31 UTC using the explicitly approved shared sandbox role
`ALL_USERS_ROLE`. This was a mart-only run; no raw writes, upstream
reprocessing, or Airflow trigger were involved.

| Evidence | Live result |
| --- | --- |
| Current raw owner | `2896699C583C4008939E08D455E10885` |
| Active interpretation | Revision 1, `38A4EF63E2F2838CF3565EA4ACCD0316`, `ARTIFACT` / `PER_SET` / `EA` |
| dbt candidates and tests | 2 transient candidates, 4 tests passed; candidate suffix `63A51EFA0A84901282F6FCF9F36FF9BB` |
| Published tables | 172 dimension rows (120 provisional, 52 unresolved), 172 `COMPLETE` facts in `EA` |
| Reconciliation | 731 raw line occurrences, 23,363 EA in both raw printed and mart sums, 10 worksheet checks passed |
| Manual replay | Returned `already_published` for the same raw run and revision |

In Snowsight, run the [preflight](../sql/marts/02_bridgeport_preflight.sql),
[publication checks](../sql/marts/04_verify_bridgeport_publication.sql), and
[identity review](../sql/marts/03_identity_review.sql) as separate worksheets
with a role that can read both schemas and a running warehouse. The
publication worksheet lists the permanent tables and the transient
candidates separately. Its last result shows `W511` and `B660` at 1 EA each
and the `RX-MEL-24-R-C` and `24-R` variants on separate rows. The total across
all identities is a tie-out, not a consolidated purchasing quantity.

### Verified Live Gerrard Result

Gerrard was published in `BOOTCAMP.STUDENT_MOMO98_DIV8_MART_DEV` on
2027-01-02 UTC using the same explicitly approved shared sandbox role. The
input was the canonical form of extraction
`6f57a00e44e87d8cd0db8b05d57d5f1adefc60a940f49c9294b4da84b06c40a4`. Its
canonical artifact hash is identical to the raw parent because normalization
rules `1.0.0` replayed as a verified byte-identical no-op; the canonical
artifact ID, derivation, stage path and lineage remain distinct.

| Evidence | Live result |
| --- | --- |
| Canonical artifact | `6f57a00e44e87d8cd0db8b05d57d5f1adefc60a940f49c9294b4da84b06c40a4_canonical_33f65b312fa5fa31acfc39c7b3dcdfcef0b4d715aa79606f0d2ce323edc5e8dc` |
| Canonical/raw artifact SHA-256 | `165bccda589abb6f4dcd6e725abac0c2c99c2cda95777744d9b109e9bab2b168` |
| Current raw owner | `646FA8B0374540FC8829B51F494AC02A` |
| Relational input/output | 35 sets, 84 openings, 0 opening groups, 466 component lines; input and output counts match |
| Active interpretation | `TAKEOFF_CONFIG` revision 1, `A9126FFAF0135931E7763C1B591B3630`: the project owner explicitly confirmed printed quantities are individual items (`EA`) per opening (`PER_OPENING`) |
| dbt candidates and tests | 2 transient candidates, 4 tests passed; candidate suffix `F57658F5D058BA7EC2F9DF98A19892E5` (configured re-publication; the earlier unconfigured suffix `3362766709C12AD558B6E51160F24CA5` never carried quantities) |
| Published tables | 155 dimension rows (76 provisional, 79 unresolved), 155 facts covering all 466 line occurrences |
| Quantity status | All 155 facts are `COMPLETE` in the `V:2:EA` bucket: 466/466 valid contributions, 0 override conflicts, no quantity reasons |
| Verification | 12 checks passed in [the Gerrard publication worksheet](../sql/marts/05_verify_gerrard_publication.sql), including an independent `sum(quantity x enumerated openings)` recomputation matching the mart total of 1265 EA exactly; Bridgeport's 172 rows remained present |
| Manual replay | Returned `already_published` for the same raw run and pinned revision |

The governed interpretation multiplies each printed quantity by the
individually enumerated openings of its positional parent hardware set; the
attestation is recorded immutably in `TAKEOFF_CONFIG` with reason and actor,
and every fact row pins the revision ID and digest. The raw extracted
`quantity_unit` and `quantity_basis` fields remain NULL and unchanged.
The artifact-wide total of 1265 EA is a tie-out across all identities, not a
consolidated purchasing quantity.

### Verified Live Hagerstown Result

The [canonical receipt](../relationalisation/canonical_receipts/2245d97784fbb730974965b1d19c4eb44820d07f4720b27d08501b57dfcfdea9.json)
records the verified 1.0.0 no-op. Evaluation rules 1.1.0 produced identical
prediction bytes. Raw run `B383DEDC22084A75833B97DC05E19A6B` published
44 sets, 103 openings, no groups and 398 lines.

The [owner's EA per opening decision](examples/hagerstown_per_opening.json)
is pinned as revision `249FD1230598E809AF076BE1BCCDC65E`. Candidate
`AA18D12244A7E9F5B6E169437E7E20FD` passed four dbt tests. All 100 facts
are COMPLETE (398 contributions, zero conflicts). The 383 printed EA lines
contribute 1,202 EA and 15 blank-unit Division 28 power supplies contribute
37 EA. The total of 1,239 EA is for reconciliation, not procurement.

Run the [worksheet](../sql/marts/06_verify_hagerstown_publication.sql)
or [inspection notebook](../sql/marts/hagerstown_marts.ipynb) for 13 checks.
The [five deferred differences](../relationalisation/LEARNINGS.md#hagerstown-correct-quantities-can-still-fragment-component-identities)
explain why there are 79 coded identities instead of 76, plus 21 unresolved occurrences.
