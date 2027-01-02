# Automated V1 Write-Audit-Publish

One registered artifact per invocation. dbt builds and tests four **transient**
tables in `BOOTCAMP.STUDENT_MOMO98_DIV8_REL_WAP_DEV`. The registry, attempts and
four published tables live in `BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV`. Neither
the Python publisher nor dbt owns the six [DDL definitions](../schemas/relational/v1.0.0/).
No inference, normalization, procurement math, or full-document landing table.

New to data engineering? Start with [Lessons from the Bridgeport hardware schedule](LEARNINGS.md)
for a worked example of grain, join fanout, lineage and safe publication.

## Offline installation and checks

From the relationalisation worktree root (macOS/Linux, Python 3.12, `uv`, dbt
2.0.20). The offline suite uses an isolated dummy dbt profile and in-memory
DuckDB, not Snowflake. It runs the same explicit MERGEs and commit/rollback
logic with a local cursor adapter; the candidate writer and stage are simulated.

```sh
test -x .venv/bin/python || uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r tests/relationalisation/requirements.txt
.venv/bin/python -m unittest discover -s tests/relationalisation -v
```

Runtime-only dependencies are in `relationalisation/requirements.txt`. The
fixture expectations live in `contract.yaml` (gold) and regression tests
(prediction fixtures), never in the production transforms. After an approved
contract change, regenerate, inspect the diff, then rerun the tests:

```sh
.venv/bin/python -m relationalisation.generate_setup_sql
.venv/bin/python -m relationalisation.generate_dbt_tests
```

The second command generates the four candidate models and their SQL tests.
The SQLGlot Snowflake parser derives physical columns, types, primary and
foreign keys from the six files. Runtime compares deployed columns and keys;
CTAS nullability is validated on actual values. The independent Python
projector and ordered reconstruction catch a wrong mapping even when counts
and names match. JSON nulls differ from empty arrays, empty strings and zero.
Duplicate identifiers and mismatched declared references produce diagnostics;
missing occurrences or changed values fail. Parent identity is the enclosing
JSON pointer, not a business key. The input must fit V1 numeric storage.

## Shared development environment: separate approval required

All subsequent sections describe **proposed live steps**, not offline checks.
Do not point the setup worksheet or the dbt writer at an existing extraction
schema. There is no production target. Obtain permission before provisioning,
uploading, running shared tests, starting Airflow, or enabling cleanup.

1. Have the administrator select the approved setup role and warehouse in
   Snowsight. Run [01_setup.sql](../sql/relationalisation/01_setup.sql) on a fresh
   sandbox only. It creates two schemas, one fixture stage, one explicit
   multiline JSON format and six standard tables. A collision stops setup.
   DDL commits separately; inspect partial installs rather than retrying DDL
   blindly. For an existing deployment use `preflight`, not setup.
2. Assign the following restricted account roles to the service user. All
   require USAGE on the warehouse, database and relevant schemas. No
   runtime role should inherit a setup role. Use an account with no unrelated
   secondary privileges. Stop if the available sandbox cannot isolate roles.

| Variable | Additional privileges |
|---|---|
| `DIV8_REGISTER_ROLE` | SELECT/INSERT on `EXTRACTION_ARTIFACT_REGISTRY`; READ and WRITE on `RELATIONALISATION_FIXTURE_STAGE`; read-only upstream access below |
| `DIV8_DBT_ROLE` | CREATE TABLE in scratch only; ownership of its candidates; SELECT on registry and run; READ on both input stages; USAGE on `RELATIONALISATION_JSON` |
| `DIV8_PUBLISH_ROLE` | SELECT on all six tables; INSERT/UPDATE on `RELATIONALISATION_RUN` and four `RAW_*`; SELECT on future scratch tables and existing candidates; READ on fixture stage; read-only upstream access below |

Read-only upstream access means SELECT on `BOOTCAMP.STUDENT_MOMO98_DIV8.SEMANTIC_EXTRACTION_REGISTRY`
and READ on that schema's `SEMANTIC_EXTRACTION_STAGE`. Do not grant any writer
or publisher DDL rights in the published schema. Allow human reviewers SELECT
on sandbox and candidate tables, READ on relevant stages and USAGE on file format.
Do not grant access to unrelated project data.

3. Keep shell-compatible assignments in the ignored `airflow/.env` for this
   worktree. Supply `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER`, `SNOWFLAKE_WAREHOUSE`,
   `SNOWFLAKE_PRIVATE_KEY_PATH`, the three role names above, and, only for an
   encrypted key, `DBT_ENV_SECRET_SNOWFLAKE_PRIVATE_KEY_PASSPHRASE`.
   `SNOWFLAKE_ROLE` is used by the original `dev` target, not WAP. Never pass
   credentials in DAG conf. Keep any existing profile and add the `rel_dev`
   output from the example if needed.

```sh
chmod 600 airflow/.env
set -a; source airflow/.env; set +a
export SNOWFLAKE_ROLE="${SNOWFLAKE_ROLE:-$DIV8_DBT_ROLE}"
export DIV8_DBT="$(command -v dbt)" DIV8_PYTHON="$PWD/.venv/bin/python"
cp -n dbt/profiles.example.yml dbt/profiles.yml
rel_dbt() { dbt "$@" --project-dir dbt --profiles-dir dbt --target rel_dev; }
rel_dbt debug
.venv/bin/python -m relationalisation preflight
```

## Register once; run automatically

Gold upload uses the pinned repository file (900,717 bytes), `PUT` without
compression or overwrite under the fixture SHA, then `GET` and SHA-256 before
registry insert. Repeating a matching identity verifies it; conflicting
metadata fails. Snowsight cannot perform the local byte check.

```sh
artifact=fixture_gold_bridgeport_v1
.venv/bin/python -m relationalisation register-fixture --artifact-id "$artifact"
.venv/bin/python -m relationalisation run --artifact-id "$artifact"
```

`run` reserves an attempt, validates eligibility and exact bytes, compiles,
writes, tests, audits, publishes and finalises with no manual gate. Expected
gold totals: **90 sets, 426 openings, 26 groups, 731 lines**. Registration
of the explicit 20-set development fixtures uses the same command with
`fixture_prediction_bridgeport_2`, `_5`, `_10` or `_20`. They are treated as
standalone test inputs, never as published document evidence.

For a separately approved document, use the live upstream extraction ID.
Canonical publication is a distinct upstream-stage write: the publisher
downloads the succeeded raw artifact, replays the pinned normalization rules,
writes the canonical artifact and lineage sidecar below the raw artifact's
stage directory, verifies both byte-for-byte, and stores an immutable
tracked publisher receipt in `relationalisation/canonical_receipts/`. A
canonical artifact may have the same SHA-256 as its parent only when the
replay is a proven byte-identical no-op;
its artifact ID and stage path remain distinct. Registration uses that receipt
and registers the verified parent first. It reads the lineage sidecar, checks
both file hashes, derivation and rule version, and prints a new ID. Every
consumption rechecks document eligibility; stage LIST sizes are not byte
checks. There is no dependency on a specific provider, model or batch size.

```sh
extraction=b630e9084d1fb9568f2721a606ade4af12a774df4378518478a7f89a7b55fb7f
.venv/bin/python -m relationalisation register-document --extraction-id "$extraction"
.venv/bin/python -m relationalisation.canonical_publish --extraction-id "$extraction"
canonical=$(.venv/bin/python -m relationalisation register-canonical --extraction-id "$extraction")
.venv/bin/python -m relationalisation run --artifact-id "$canonical"
```

Omit `--extraction-id` from `register-canonical` only for the original tracked
full-Bridgeport receipt. Do not run the canonical publisher with the
relationalisation role in a production-like deployment; it needs the upstream
extraction-stage writer, while relationalisation itself keeps read-only
upstream access.

## Inspection and dbt

Run [02](../sql/relationalisation/02_register_fixture.sql) to inspect the
fixture and stage counts, [03](../sql/relationalisation/03_inspect_artifacts.sql)
for parentage, [04](../sql/relationalisation/04_inspect_runs.sql) for run
history and [05](../sql/relationalisation/05_inspect_relational_tables.sql) for
published evidence and retained candidates. Change the worksheet variables,
not table definitions. [06](../sql/relationalisation/06_validate_projection.sql)
checks the current publication, not historical attempts against newer data.

To inspect dbt independently of Airflow, use the printed 32-character run ID
of an existing retained run. These commands compile/inspect, not publish.

```sh
read -r -p 'Run ID: ' token
work="$PWD/.div8/relationalisation/$token"
vars="$(cat "$work/dbt_vars.json")"
rel_dbt parse --vars "$vars"
rel_dbt compile --select tag:relationalisation --vars "$vars"
rel_dbt ls --select +tag:relationalisation --output json --vars "$vars"
rel_dbt docs generate --select tag:relationalisation --vars "$vars"
rel_dbt docs serve --port 8081 --vars "$vars"
```

For an independent **new** CLI attempt with individual boundaries, the
following commands invoke the actual scoped dbt run and tests while recording
invocations and preserving audit evidence. Do not rebuild a terminal run.
Bare `dbt run` and `dbt test` are insufficient to authorise publication.

```sh
artifact=fixture_gold_bridgeport_v1
token=$(.venv/bin/python -c 'import uuid; print(uuid.uuid4().hex.upper())')
for step in resolve start verify prepare-dbt write-candidates audit publish finalise; do
  .venv/bin/python -m relationalisation phase "$step" --artifact-id "$artifact" --run-id "$token" || break
done
```

The runner executes `dbt run --select candidate_hw_sets candidate_openings
candidate_opening_groups candidate_component_lines` and `dbt test --select
path:tests/relationalisation`, with `rel_dev`, validated vars, and unique
target/log paths. Inspect `run/<attempt>/` and `test/<attempt>/` in the run
workspace for `output.log`, `manifest.json` and `run_results.json`. The audit
receipt binds exact typed row digests, counts, names, source hash, versions,
Git SHA and both invocations. The publisher repeats the checks before DML.

## Airflow

Use the same local user, filesystem, environment and commit for all tasks.
`airflow/dags/div8_relationalisation.py` defines the manually triggered WAP
DAG and a separate daily retention DAG. Do not start another worktree's project.
Verify that 8082 is free first; use 8083 instead if occupied.

```sh
export AIRFLOW__API__HOST=127.0.0.1
lsof -nP -iTCP:8082 -sTCP:LISTEN
(cd airflow && astro dev start --standalone --no-proxy --no-browser --port 8082 --wait 2m)
af() { (cd airflow && astro dev run "$@"); }
af dags list-import-errors
af dags list
af tasks list div8_relationalisation --tree
af dags unpause div8_relationalisation
af dags trigger div8_relationalisation --conf '{"artifact_id":"fixture_gold_bridgeport_v1"}'
af dags list-runs div8_relationalisation
read -r -p 'Airflow run ID: ' dag_run_id
af tasks states-for-dag-run div8_relationalisation "$dag_run_id"
```

At `http://localhost:8082`, select the DAG, run, task and Logs. The printed
relational token is stable for that DAG run. No stage data goes through XCom.
A terminal failure needs a **new trigger**; a retried committed task is a no-op.
Same-host locks and durable running attempts reject other active writers to
the same artifact. Do not deploy on multiple worker hosts without replacing
the lock. Concurrent access from uncontrolled clients is not supported.

## Recovery, fault tests and retention

- All four `MERGE`s and the success update share one transaction. Previous
  run metadata persists; each artifact has only its latest successful raw
  rows. A different canonical ID does not overwrite its predecessor.
- On failure, the CLI or DAG records the error separately after rollback.
  Check `transaction.json` and worksheet 04. A pending commit with a succeeded
  run is reconciled against the typed audit digests on retry. An unresolved
  transaction blocks reprocessing: inspect query history and contact the
  operator before any manual repair. Never force a success flag. For a dead
  worker with no pending transaction, confirm no tasks or dbt queries are
  active before running `phase finalise` with that attempt's IDs to mark
  interrupted work failed.
- **Separate approval for the failure drill:** only after publishing the
  isolated gold baseline with no concurrent writers, run
  `.venv/bin/python -m tests.relationalisation.sandbox_drill --approved-gold-sandbox`.
  This creates three attempts and up to eleven transient candidates. It
  forces model four to fail in a disposable project, injects a failing
  audit, then violates `run_id NOT NULL` in MERGE four. Check the snapshots,
  rollback evidence and failed metadata. No fault flags exist in the DAG.
- `.venv/bin/python -m relationalisation cleanup` is inspection only. Pin
  retained evidence with `touch "$work/PIN"`. Only terminal, owned, transient
  candidates matching recorded name and creation time are eligible after
  72 hours (success) or 7 days (failure). Unknown, active and pending runs
  are excluded. The retention DAG runs at 04:00 UTC when unpaused; it defaults
  to dry run. Only after **specific removal approval** set
  `DIV8_CLEANUP_APPROVED=yes` and enable the scheduled task or use `cleanup
  --execute`. It issues an individual `DROP TABLE` per verified expired
  candidate. It never deletes run history, receipts or published data.
