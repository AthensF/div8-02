"""Prepare independently canonicalised, auditable inputs for the evaluator."""

import json
from pathlib import Path

from schedule_normalization import NormalizationCollision, normalize_v1


def _persist(path, payload):
    try:
        with path.open("xb") as stream:
            stream.write(payload)
    except FileExistsError:
        if path.read_bytes() != payload:
            raise ValueError(f"canonical_evaluation_artifact_already_exists:{path}")


def canonical_inputs(projects, output, rules_version):
    if len({project.project_id for project in projects}) != len(projects):
        raise ValueError("Supply unique project IDs.")
    prepared = []
    for index, project in enumerate(projects, 1):
        canonical = {}
        directory = output / "canonical" / f"{index:04d}"
        for side in ("gold", "predicted"):
            original = Path(getattr(project, side)).resolve()
            try:
                result = normalize_v1(original.read_bytes(), rules_version=rules_version)
            except NormalizationCollision as error:
                raise ValueError(
                    f"{project.project_id} {side}: {error}: {json.dumps(error.collisions)}"
                ) from error
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / f"{side}.json"
            _persist(path, result.canonical_bytes)
            _persist(path.with_suffix(".audit.json"), (
                json.dumps({"original_path": str(original), **result.audit}, ensure_ascii=False, indent=2) + "\n"
            ).encode())
            canonical[side] = str(path)
        notes = f"Canonical prediction vs canonical gold; rules {rules_version}."
        if project.metadata.notes:
            notes += f" {project.metadata.notes}"
        prepared.append(project.model_copy(update={
            **canonical, "metadata": project.metadata.model_copy(update={"notes": notes}),
        }))
    return prepared
