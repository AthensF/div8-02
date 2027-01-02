"""Run a registered artifact end-to-end, or one phase from Airflow."""

import argparse
import json
import os
import sys

from marts.notify import notify

from . import artifact_loader
from .cleanup import cleanup
from .contract import verify_schema
from .run_metadata import airflow_run_token, new_cli_run_id
from .settings import PUBLISHED_SCHEMA, RelationalisationError, require_artifact_id
from .workflow import PHASES, phase, session


def airflow_input():
    conf = json.loads(os.environ["DIV8_WAP_CONF"])
    if not isinstance(conf, dict) or set(conf) != {"artifact_id"}:
        raise RelationalisationError("expected_only_artifact_id")
    token = airflow_run_token(PUBLISHED_SCHEMA, "div8_relationalisation", os.environ["DIV8_WAP_RUN"])
    return require_artifact_id(conf["artifact_id"]), token


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("preflight")
    sub.add_parser("register-fixture").add_argument(
        "--artifact-id", choices=sorted(artifact_loader.FIXTURES), required=True
    )
    sub.add_parser("register-document").add_argument("--extraction-id", required=True)
    sub.add_parser("register-canonical").add_argument("--extraction-id")
    sub.add_parser("cleanup").add_argument("--execute", action="store_true")
    sub.add_parser("run").add_argument("--artifact-id", required=True)
    sub.add_parser("airflow-phase").add_argument("phase", choices=PHASES)
    one = sub.add_parser("phase")
    one.add_argument("phase", choices=PHASES)
    one.add_argument("--artifact-id", required=True)
    one.add_argument("--run-id", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    if args.command == "preflight":
        with session() as cursor:
            verify_schema(cursor)
        print("Verified development contract")
    elif args.command.startswith("register-"):
        with session("REGISTER") as cursor:
            if args.command == "register-fixture":
                row = artifact_loader.register_fixture(cursor, args.artifact_id)
            elif args.command == "register-document":
                row = artifact_loader.register_document(cursor, args.extraction_id)
            else:
                row = artifact_loader.register_canonical(cursor, args.extraction_id)
            print(row["artifact_id"])
    elif args.command == "cleanup":
        with session("DBT") as cursor:
            print(json.dumps(cleanup(cursor, args.execute)))
    else:
        airflow = args.command == "airflow-phase"
        if airflow:
            artifact, token = airflow_input()
        else:
            artifact = args.artifact_id
            token = new_cli_run_id() if args.command == "run" else args.run_id
        print(f"run_id={token}", flush=True)
        for name in PHASES if args.command == "run" else [args.phase]:
            result = phase(name, artifact, token, "airflow" if airflow else "cli")
            print(json.dumps({name: result}), flush=True)
            if name == "finalise" and result == "succeeded" and os.getenv("DIV8_MART_AUTO_TRIGGER") == "yes":
                try:
                    with session() as cursor:
                        cursor.execute(
                            f"select artifact_kind, source_kind from {PUBLISHED_SCHEMA}.EXTRACTION_ARTIFACT_REGISTRY "
                            "where artifact_id = %s", (artifact,),
                        )
                        if cursor.fetchone() == ("canonical", "document"):
                            notify(cursor, artifact, token)
                except Exception as error:  # noqa: BLE001 - the succeeded run is durable for reconciliation
                    print(f"mart_notification_pending:{type(error).__name__}", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001 - never print driver payloads or credentials in task logs
        print(error if isinstance(error, RelationalisationError) else type(error).__name__, file=sys.stderr)
        sys.exit(1)
