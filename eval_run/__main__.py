"""Run with python -m eval_run from the repository root."""

import argparse
from pathlib import Path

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
    parser.add_argument("--output", type=Path, default=Path(__file__).parent, help="Directory for audit outputs")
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
        run, metrics, entities, fields = evaluate(projects, profile, matching_mode=args.matching_mode)
        write_results(args.output, run, metrics, entities, fields)
    except (OSError, TypeError, ValueError) as error:
        parser.error(str(error))

    print(f"{run['eval_run_id']} · {args.output / 'report.md'}")
    states = {project["semantic_status"] for project in run["projects"]}
    return 2 if "unavailable" in states else int("partial" in states)


if __name__ == "__main__":
    raise SystemExit(main())
