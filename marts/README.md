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

The user's Bridgeport `PER_SET` interpretation is illustrated by
`examples/bridgeport_per_set.json`. This example is **not activated**.
All 90 extracted bases and all 731 printed units remain NULL. Configuring
`PER_SET` without a separately justified unit still yields UNKNOWN/NULL
takeoff amounts. Do not change the example's unit to `EA` without evidence.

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
