"""Write UTF-8 CSVs and a reconciliation report without replacing prior exports."""

import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .transform import IDENTITY_STATUSES, TABLE_COLUMNS, TRANSFORM_VERSION

NULL_TOKEN = r"\N"


def _cell(value):
    if value is None:
        return NULL_TOKEN
    if value == NULL_TOKEN:
        raise ValueError(f"literal {NULL_TOKEN!r} conflicts with the reserved CSV null marker")
    if isinstance(value, list):
        return json.dumps(value, separators=(",", ":"), allow_nan=False)
    return value


def _report_value(value):
    if value is None:
        return "Not stated"
    return str(value).replace("|", r"\|").replace("\n", " ")


def render_report(result):
    stats = result.reconciliation
    counts = stats["counts"]
    lines = [
        "# Division 08 transformation report",
        "",
        f"- Input: `{result.input_path}`",
        f"- Input SHA-256: `{result.input_sha256}`",
        f"- Transformation version: `{TRANSFORM_VERSION}`",
    ]
    lines.extend(f"- {name.replace('_', ' ').capitalize()}: {_report_value(value)}"
                 for name, value in result.scope.items())
    lines.extend([
        "",
        "## Table summary",
        "",
        "| Table | Rows | Grain |",
        "| --- | ---: | --- |",
        f"| `hardware_sets` | {len(result.tables['hardware_sets']):,} | Scheduled hardware sets |",
        f"| `openings` | {len(result.tables['openings']):,} | {counts['tagged_openings'][1]:,} tagged openings "
        f"and {counts['opening_groups'][1]:,} grouped source records |",
        f"| `component_lines` | {len(result.tables['component_lines']):,} | Original line occurrences |",
        f"| `components` | {len(result.tables['components']):,} | Derived specification groups and unresolved lines |",
        "",
        "## Reconciliation",
        "",
        "Input JSON, Pydantic contract, and source references passed validation. "
        "Exported primary and foreign keys, source paths and citations, set identifiers, "
        "opening identities, component ordering, and line quantities were checked. "
        "All source records are represented.",
        "",
        "| Measure | Input | Export |",
        "| --- | ---: | ---: |",
    ])
    lines.extend(f"| {label.replace('_', ' ').capitalize()} | {before:,} | {after:,} |"
                 for label, (before, after) in counts.items())
    if stats["group_quantities"]:
        lines.extend([
            "",
            "Group quantities are reported by source type; they are not additional tagged openings.",
            "",
            "| Group type | Rows | Quantities stated | Input quantity | Export quantity |",
            "| --- | ---: | ---: | ---: | ---: |",
        ])
        lines.extend(f"| {_report_value(kind)} | {n:,} | {known:,} | {_report_value(before)} | {_report_value(after)} |"
                     for kind, n, known, before, after in stats["group_quantities"])

    lines.extend([
        "",
        f"All {counts['component_lines'][1]:,} component-line quantities were preserved as documented "
        "(including nulls, if any). No quantities were multiplied by opening counts.",
        f"`components.quantity` contains reconciled sums of printed line quantities for "
        f"{stats['summed_components']:,} component records in this snapshot. "
        "Unstated unit or basis does not block this sum; null quantities do not contribute. "
        "These are not order totals.",
        "",
        f"{stats['excluded_quantities']:,} lines are excluded from the stricter comparable-bucket "
        "reconciliation because their quantity, unit, or quantity basis is unstated.",
    ])
    if stats["comparable_quantities"]:
        lines.extend([
            "",
            "Comparable source-line sums (not takeoff totals):",
            "",
            "| Component ID | Basis | Unit | Lines | Input quantity | Export quantity |",
            "| --- | --- | --- | ---: | ---: | ---: |",
        ])
        lines.extend(f"| `{key}` | {basis} | {_report_value(unit)} | {n:,} | {before} | {after} |"
                     for key, basis, unit, n, before, after in stats["comparable_quantities"])
    else:
        lines.append("No component quantity buckets have both an explicit unit and basis.")

    if stats["component_quantity_conflicts"]:
        lines.extend([
            "",
            "Component quantities withheld due to conflicts:",
            "",
            "| Component ID | Reason |",
            "| --- | --- |",
        ])
        lines.extend(f"| `{key}` | {reason} |" for key, reason in stats["component_quantity_conflicts"])
    if stats["per_opening_component_sums"]:
        lines.extend([
            "",
            "These component sums contain only printed per-opening quantities, not project totals:",
            "",
        ])
        lines.extend(f"- `{key}`" for key in stats["per_opening_component_sums"])

    lines.extend([
        "",
        "## Component identity",
        "",
        "| Identity status | Component records | Source lines |",
        "| --- | ---: | ---: |",
    ])
    lines.extend(f"| `{status}` | {stats['component_statuses'][status]:,} | {stats['line_statuses'][status]:,} |"
                 for status in IDENTITY_STATUSES)
    lines.extend([
        "",
        f"{stats['recurring_components']:,} component records occur in more than one hardware set. "
        "Provisional groups are limited to this schedule snapshot; unresolved records are one per line. "
        "Neither is a confirmed catalog match.",
    ])
    return "\n".join(lines) + "\n"


def export_tables(result, output):
    output = Path(output)
    if output.exists() or output.is_symlink():
        raise ValueError(f"output already exists: {output}; choose a new export directory")
    if not output.parent.is_dir():
        raise ValueError(f"output parent directory does not exist: {output.parent}")

    with TemporaryDirectory(dir=output.parent) as temp:
        staging = Path(temp) / "export"
        staging.mkdir()
        for name, columns in TABLE_COLUMNS.items():
            with (staging / f"{name}.csv").open("x", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream, quoting=csv.QUOTE_ALL, lineterminator="\n")
                writer.writerow(columns)
                writer.writerows([_cell(row[column]) for column in columns] for row in result.tables[name])
        (staging / "report.md").write_text(render_report(result), encoding="utf-8", newline="\n")
        staging.rename(output)
