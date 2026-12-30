"""Run one semantic extraction task or check the local provider and landing."""

import argparse
import json
import os
import sys
from contextlib import closing

from snowflake.connector.errors import Error as SnowflakeError

from ingestion.upload_markdown import connection

from .attempt import Attempt, WORKSPACE
from .context import ExtractionError, PROMPT_FILES, SCHEMAS, render_prompt, schema_bytes
from .provider import CodexProvider, ProviderFailure, ProviderRequest, model_from_environment, timeout_from_environment
from .storage import SnowflakeStore
from .validation import structured_schema, validate_schedule


def smoke_test(model):
    schema = SCHEMAS["1.0.0"]
    provider = CodexProvider(min(timeout_from_environment(), 180))
    source = (
        "<!-- PDF page 3 -->\n\nHeading #001\n\n| 1 Single door D-001, Lobby | RH |\n"
        "<!-- PDF page 4 -->\n\n| 2 | Sample hinge |\n"
    )
    prompt = render_prompt(PROMPT_FILES["1.0.0"].read_text(encoding="utf-8"), source)
    result = provider.extract(ProviderRequest(
        model, prompt.encode(), structured_schema(schema_bytes(schema), source),
    ))
    schedule = validate_schedule(result.final_json, schema, source)
    components = schedule.hardware_sets[0].component_lines
    if len(components) != 1 or components[0].quantity != 2 or components[0].component_description != "Sample hinge":
        raise ExtractionError("unexpected_synthetic_smoke_result")


def run(args, attempt):
    if args.action == "validate_extraction":
        count = attempt.validate()
        print(f"Validated {count} hardware sets and their nested records")
        return

    with closing(connection()) as conn, closing(conn.cursor()) as cursor:
        store = SnowflakeStore(cursor)
        if args.action == "check_landing":
            store.preflight(require=args.require_objects)
            print("Verified semantic landing target and object names")
        elif args.action == "retrieve_markdown":
            store.preflight(require=True)
            conf = json.loads(os.getenv("SEMANTIC_RUN_CONF", "null"))
            attempt.retrieve(conf, model_from_environment(), CodexProvider(timeout_from_environment()), store)
            print("Prepared staged Markdown, versioned prompt and Pydantic schema")
        elif args.action == "semantic_extract":
            record = attempt.manifest()
            attempt.extract(CodexProvider(record["provider_settings"]["timeout_seconds"]), store)
            print("Completed one Codex extraction")
        elif args.action == "upload_raw_extraction":
            attempt.upload(store)
            print("Verified uploaded JSON against the local artifact")
            print(attempt.id)  # The final line is the sole XCom value.
        elif args.action == "register_extraction":
            attempt.register(store, os.getenv("SEMANTIC_UPLOADED_ID"))
            print(f"Registered verified extraction {attempt.id}")
        elif args.action == "verify":
            count = attempt.verify(store)
            print(f"Verified registry, stage bytes and schema for {count} hardware sets")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=(
            "export_schema", "smoke_test", "check_landing", "retrieve_markdown", "semantic_extract", "validate_extraction",
            "upload_raw_extraction", "register_extraction", "verify",
            "batch_retrieve", "batch_build", "batch_process", "batch_merge",
            "batch_publish", "batch_finalize", "batch_report", "batch_verify",
        ),
    )
    parser.add_argument("--run-id", default=os.getenv("SEMANTIC_RUN_ID"))
    parser.add_argument("--compare-run-ids", nargs="+")
    parser.add_argument("--recovery-run-id", action="append")
    parser.add_argument("--require-objects", action="store_true")
    parser.add_argument("--schema-version", default="1.0.0", choices=SCHEMAS)
    args = parser.parse_args()
    if args.action.startswith("batch_"):
        from .batch_attempt import batch_main
        try:
            batch_main(args)
        except (ExtractionError, ProviderFailure, SnowflakeError, OSError, ValueError, KeyError) as error:
            code = str(error) if isinstance(error, ExtractionError) else f"batch_{type(error).__name__.lower()}"
            parser.exit(1, f"{args.action}: {code}\n")
        return
    attempt = None
    try:
        if args.action == "export_schema":
            sys.stdout.buffer.write(schema_bytes(SCHEMAS[args.schema_version]))
            return
        if args.action == "smoke_test":
            model = model_from_environment()
            smoke_test(model)
            print(f"Codex ChatGPT sign-in and synthetic structured output verified for {model}")
            return
        # Allow a synthetic smoke test through the retrieve task without creating an extraction attempt.
        if (args.action == "retrieve_markdown" and os.getenv("AIRFLOW_TEST_MODE") == "True"
                and os.getenv("SEMANTIC_SMOKE_TEST") == "1"):
            model = model_from_environment()
            smoke_test(model)
            print(f"Codex ChatGPT sign-in and synthetic structured output verified for {model}")
            return
        if args.action != "check_landing":
            attempt = Attempt(args.run_id, WORKSPACE)
        run(args, attempt)
    except ProviderFailure as error:
        if attempt is not None:
            attempt.note_failure(str(error), error.usage)
        parser.exit(1, f"{args.action}: {error}\n")
    except ExtractionError as error:
        if attempt is not None and args.action != "register_extraction":
            attempt.note_failure(str(error))
        parser.exit(1, f"{args.action}: {error}\n")
    except SnowflakeError as error:
        code = f"snowflake_{error.errno}_{error.sqlstate}"
        if attempt is not None and args.action != "register_extraction":
            attempt.note_failure(code)
        parser.exit(1, f"{args.action}: {code}\n")
    except (OSError, ValueError, KeyError) as error:
        code = f"semantic_{type(error).__name__.lower()}"
        if attempt is not None and args.action != "register_extraction":
            attempt.note_failure(code)
        parser.exit(1, f"{args.action}: {code}\n")


if __name__ == "__main__":
    main()
