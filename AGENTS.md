# Agent Rules for div8-02-relationalisation

## Mandatory: user-confirmed quantity semantics before mart publication

Before running `python -m marts run` for any artifact — including a first
`NO_CONFIG` publication — explicitly ask the user in the conversation:

1. **Quantity unit** — what one printed quantity counts (e.g. `EA`).
2. **Quantity basis** — `PER_SET` or `PER_OPENING`.

Then activate their answer as a `TAKEOFF_CONFIG` revision and pin it in the
mart run. Never infer semantics from the document, from another project's
precedent, or from other adjudications. Only publish `NO_CONFIG` if the user
explicitly declines or defers. See `marts/README.md` ("Required user
attestation before publication").

Known per-artifact attestations:

| Project | Unit | Basis | Config example |
| --- | --- | --- | --- |
| Bridgeport | `EA` | `PER_SET` | `marts/examples/bridgeport_per_set.json` |
| Gerrard | `EA` | `PER_OPENING` | `marts/examples/gerrard_per_opening.json` |

These examples are records of past user decisions, never templates to apply
to a new artifact without asking.

## Verification commands

```sh
.venv/bin/python -m unittest discover -s tests/marts -v
.venv/bin/python -m unittest discover -s tests/relationalisation -v
```

## Live Snowflake access

Connection settings live in the ignored `airflow/.env` (`set -a && . airflow/.env`).
This dev sandbox has a single role, so `DIV8_MART_ROLE=all_users_role` must be
exported explicitly for mart runs — a documented sandbox limitation, never a
silent downgrade. Live writes additionally require `DIV8_MART_WRITE_APPROVED=yes`;
confirm with the user before setting it.

## Frontend verification

The repository-root Python environment must include the relationalisation
requirements because DAG task commands invoke `.venv/bin/python`:

```sh
uv pip install --python .venv/bin/python -r tests/relationalisation/requirements.txt
```

Use the repository-local Node runtime when available:

```sh
export PATH="$PWD/.div8/node-runtime/current/bin:$PATH"
cd frontend
npm test
npm run typecheck
npm run build
```

Stop the Next.js dev server before `npm run build` because development and
production builds share `.next` by default.

Port `8082` may belong to another worktree. Use
`(cd airflow && AIRFLOW__API__HOST=127.0.0.1 astro dev start --standalone --no-proxy --no-browser --port 8092 --wait 2m)`
for this worktree so the scheduler and both Airflow APIs share port `8092`
and use `airflow/.astro/standalone/airflow.db`.
