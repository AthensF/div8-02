#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
STATE_DIR="$ROOT/.div8/frontend"
mkdir -p "$STATE_DIR"
chmod 700 "$STATE_DIR" 2>/dev/null || true

if [[ ! -s "$STATE_DIR/airflow-jwt-secret" ]]; then
  "$ROOT/airflow/.venv/bin/python" -c 'import secrets; print(secrets.token_urlsafe(32))' > "$STATE_DIR/airflow-jwt-secret"
  chmod 600 "$STATE_DIR/airflow-jwt-secret"
fi
if [[ ! -s "$STATE_DIR/airflow-fernet-key" ]]; then
  "$ROOT/airflow/.venv/bin/python" -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())' > "$STATE_DIR/airflow-fernet-key"
  chmod 600 "$STATE_DIR/airflow-fernet-key"
fi

SECRET="$(cat "$STATE_DIR/airflow-jwt-secret")"
PORT="${DIV8_FRONTEND_AIRFLOW_PORT:-8092}"
export AIRFLOW_HOME="$ROOT/airflow/.astro/standalone"
export AIRFLOW__CORE__DAGS_FOLDER="$ROOT/airflow/dags"
export AIRFLOW__CORE__LOAD_EXAMPLES=False
export AIRFLOW__CORE__SIMPLE_AUTH_MANAGER_ALL_ADMINS=True
export AIRFLOW__API__HOST=127.0.0.1
export AIRFLOW__API__PORT="$PORT"
export AIRFLOW__API_AUTH__JWT_SECRET="$SECRET"
export AIRFLOW__API__SECRET_KEY="$SECRET"
export AIRFLOW__CORE__FERNET_KEY="$(cat "$STATE_DIR/airflow-fernet-key")"

exec "$ROOT/airflow/.venv/bin/airflow" api-server --host 127.0.0.1 --port "$PORT"
