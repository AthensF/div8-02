"""Explicitly gated config activation, mart run and Airflow delivery."""

import argparse
import json
import os
import sys
from pathlib import Path

from relationalisation.run_metadata import artifact_lock
from relationalisation.settings import require_artifact_id, require_run_id

from .config import activate, make_revision
from .notify import event_id, notify, reconcile
from .project import MartError
from .runtime import build, session


def require_write_approval():
    if os.getenv("DIV8_MART_WRITE_APPROVED") != "yes":
        raise MartError("mart_live_writes_not_approved")


def trigger_conf():
    conf = json.loads(os.environ["DIV8_MART_CONF"])
    if not isinstance(conf, dict) or set(conf) != {
        "artifact_id", "source_relational_run_id", "config_revision_id",
    }:
        raise MartError("invalid_mart_dag_conf")
    artifact = require_artifact_id(conf["artifact_id"])
    source = require_run_id(conf["source_relational_run_id"])
    revision = conf["config_revision_id"]
    if revision != "NO_CONFIG" and (
        not isinstance(revision, str) or len(revision) != 32
        or any(char not in "0123456789ABCDEF" for char in revision)
    ):
        raise MartError("invalid_mart_config_revision")
    return artifact, source, revision


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    config = sub.add_parser("config")
    config.add_argument("--artifact-id", required=True)
    config.add_argument("--file", required=True)
    config.add_argument("--execute", action="store_true")
    manual = sub.add_parser("run")
    manual.add_argument("--artifact-id", required=True)
    manual.add_argument("--source-run-id", required=True)
    manual.add_argument("--config-revision-id", default="NO_CONFIG")
    manual.add_argument("--execute", action="store_true")
    sub.add_parser("reconcile")
    sub.add_parser("run-trigger")
    args = parser.parse_args()
    os.umask(0o077)
    if args.command == "config":
        entries = json.loads(Path(args.file).read_text())
        revision = make_revision(args.artifact_id, entries)
        if not args.execute:
            print(json.dumps({"revision_id": revision["config_revision_id"],
                              "revision_sha256": revision["revision_sha256"],
                              "dry_run": True}))
            return
        require_write_approval()
        with artifact_lock(args.artifact_id), session() as cursor:
            activated = activate(cursor, args.artifact_id, entries)
            cursor.execute(
                """select run_id from BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_RUN
                where artifact_id=%s and status='succeeded' order by finished_at desc limit 1""",
                (args.artifact_id,),
            )
            row = cursor.fetchone()
            if row:
                try:
                    notify(cursor, args.artifact_id, row[0])
                except Exception as error:  # noqa: BLE001 - durable config is reconciled later
                    print(f"notification_pending:{type(error).__name__}", file=sys.stderr)
        print(activated["config_revision_id"])
    elif args.command == "run":
        if not args.execute:
            raise MartError("mart_run_requires_execute")
        require_write_approval()
        token = event_id(args.artifact_id, args.source_run_id, args.config_revision_id)
        print(build_from_event(args.artifact_id, args.source_run_id,
                               args.config_revision_id, token))
    elif args.command == "reconcile":
        if os.getenv("DIV8_MART_AUTO_TRIGGER") != "yes":
            print("disabled")
            return
        with session() as cursor:
            print(json.dumps(reconcile(cursor)))
    else:
        require_write_approval()
        artifact, source, revision = trigger_conf()
        token = os.environ["DIV8_MART_DAG_RUN_ID"]
        if token != event_id(artifact, source, revision):
            raise MartError("mart_dag_run_id_mismatch")
        print(build_from_event(artifact, source, revision, token))


def build_from_event(artifact, source, revision, dag_run_id):
    token = dag_run_id.removeprefix("component_marts__").upper()
    with session() as cursor:
        return build(cursor, artifact, source, revision, token)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - never echo connector payloads or credentials
        detail = str(exc) if isinstance(exc, MartError) else type(exc).__name__
        print(f"mart_error:{detail}", file=sys.stderr)
        sys.exit(1)
