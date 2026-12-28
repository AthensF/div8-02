"""Run with python -m tables from the repository root."""

import argparse
from pathlib import Path

from eval_run.inputs import load_input

from .export import export_tables
from .transform import Scope, transform


def main(argv=None):
    parser = argparse.ArgumentParser(description="Export Division 08 extraction JSON as four CSV tables.")
    parser.add_argument("--input", type=Path, required=True, help="Validated-format gold or predicted JSON")
    parser.add_argument("--project", required=True, help="Project identifier")
    parser.add_argument("--document-ref", required=True, help="Stable identifier or repository path of the source document")
    parser.add_argument("--document-revision", help="Source document revision, if known")
    parser.add_argument("--extraction-run-id", help="Identifier of the original extraction run, if known")
    parser.add_argument("--pdf-page-count", type=int, help="Physical page count for source validation")
    parser.add_argument("--output", type=Path, required=True, help="New directory for the four CSVs and report")
    args = parser.parse_args(argv)
    if args.pdf_page_count is not None and args.pdf_page_count < 1:
        parser.error("--pdf-page-count must be positive")
    try:
        result = transform(
            load_input(args.input, args.pdf_page_count),
            Scope(args.project, args.document_ref, args.document_revision, args.extraction_run_id),
        )
        export_tables(result, args.output)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"{result.scope['snapshot_id']} · {args.output / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
