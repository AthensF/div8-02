"""Run with python -m eval_run from the repository root."""

import argparse
from pathlib import Path

from schedule_normalization import LATEST_RULES_VERSION, RULES_VERSION

from .canonical_inputs import canonical_inputs
from .inputs import load_json
from .matching import MATCHING_MODES
from .normalization import Profile
from .runner import Manifest, Metadata, ProjectSpec, evaluate, write_results


def main(argv=None):
    parser = argparse.ArgumentParser(description="Evaluate Division 08 extraction JSON.")
    parser.add_argument("--gold", help="Gold JSON for a single-project run")
    parser.add_argument("--predicted", help="Predicted JSON for a single-project run")
    parser.add_argument("--project", help="Project or schedule identifier")
    parser.add_argument("--pdf-page-count", type=int, help="Physical page count for source validation")
    parser.add_argument("--metadata", type=Path, help="Optional JSON metadata for a single project")
    parser.add_argument("--manifest", type=Path, help="JSON manifest of projects and input paths")
    parser.add_argument("--normalization-config", type=Path, help="Optional JSON comparison profile")
    parser.add_argument("--matching-mode", choices=MATCHING_MODES, default="baseline",
                        help="Entity matching view; baseline preserves historical behavior")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--canonical-rules", choices=(RULES_VERSION, LATEST_RULES_VERSION),
                      help=f"Canonical rules version (default: {LATEST_RULES_VERSION})")
    mode.add_argument("--raw-diagnostic", action="store_true", help="Compare raw inputs instead of scoring the canonical pair")
    parser.add_argument("--output", type=Path, required=True, help="New directory for audit outputs")
    args = parser.parse_args(argv)
    try:
        if args.manifest:
            if any(value is not None for value in (args.gold, args.predicted, args.project, args.metadata, args.pdf_page_count)):
                parser.error("--manifest and single-project input flags are mutually exclusive")
            manifest = Manifest.model_validate(load_json(args.manifest.read_bytes()))
            projects = [
                spec.model_copy(update={
                    "gold": str(args.manifest.parent / spec.gold),
                    "predicted": str(args.manifest.parent / spec.predicted),
                })
                for spec in manifest.projects
            ]
        else:
            if not (args.gold and args.predicted and args.project):
                parser.error("supply --manifest or all of --gold, --predicted, and --project")
            metadata = Metadata.model_validate(load_json(args.metadata.read_bytes())) if args.metadata else Metadata()
            projects = [ProjectSpec(
                project_id=args.project, gold=args.gold, predicted=args.predicted,
                pdf_page_count=args.pdf_page_count, metadata=metadata,
            )]
        profile = Profile(**load_json(args.normalization_config.read_bytes())) if args.normalization_config else Profile()
        output = args.output / "raw-diagnostic" if args.raw_diagnostic else args.output
        if not args.raw_diagnostic:
            if args.matching_mode in ("alias", "relationship"):
                parser.error("extra alias matching is only available with --raw-diagnostic")
            source_paths = {Path(getattr(project, side)).resolve() for project in projects
                            for side in ("gold", "predicted")}
            if any(path.is_relative_to(output.resolve()) for path in source_paths):
                parser.error("canonical evaluation output must be separate from the input files")
            projects = canonical_inputs(projects, output, args.canonical_rules or LATEST_RULES_VERSION)
        run, metrics, entities, fields = evaluate(projects, profile, matching_mode=args.matching_mode)
        write_results(output, run, metrics, entities, fields)
    except (OSError, TypeError, ValueError) as error:
        parser.error(str(error))

    print(f"{run['eval_run_id']} · {output / 'report.md'}")
    states = {project["semantic_status"] for project in run["projects"]}
    return 2 if "unavailable" in states else int("partial" in states)


if __name__ == "__main__":
    raise SystemExit(main())
