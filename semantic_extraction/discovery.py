"""Inspect a PDF locally and propose auditable schedule spans before extraction."""

import argparse
import json
import re
from bisect import bisect_right
from collections import Counter
from dataclasses import asdict, dataclass
from importlib.metadata import version
from pathlib import Path

from ingestion.arrival import require_pdf
from ingestion.pdf_to_markdown import OPTIONS, artifacts

from .context import PAGE_MARKER, digest
from .markdown_integrity import repair

VERSION = "7"
HEADING_PATTERN = (
    r"(?:Heading\s*#\s*|Hardware\s+Group\s+No(?:\.\s*|\s+)|Set\s*#\s*)"
    r"([A-Za-z0-9]+(?:[./-][A-Za-z0-9]+)*(?:[ \t]+[0-9][A-Za-z0-9]*)?)"
)
KNOWN = re.compile(HEADING_PATTERN + r"(?:\s*\[[^\[\]]+\])?", re.IGNORECASE)
TEXT_HEADING = re.compile(r"\b" + HEADING_PATTERN, re.IGNORECASE)
INLINE_OPENING = re.compile(r"\s+\d+\s+(?:single door|pair of doors|double door)\b.*", re.I)
OTHER = re.compile(
    r"([A-Za-z][A-Za-z /-]{1,39}?)\s*[:#]\s*"
    r"([A-Za-z0-9][A-Za-z0-9./-]*(?: [0-9][A-Za-z0-9]*)?)$",
)
DOORS = re.compile(r"^(?:for use on door|doors?\s*:|applicable openings?\s*:|opening tags?\s*:)", re.I)
ROW = re.compile(r"^\s*(?:-\s+|\|\s*)*\d+(?:\.\d+)?(?:\s*\|[|\s]*|\s+)[A-Za-z]")
SUPPLIER_ONLY = re.compile(r"\ball hardware\s+by\b", re.I)
BREAK = re.compile(r"^(?:END OF (?:SECTION|SCHEDULE)\b|\d+(?:\.\d+)+\s+[A-Z])", re.I)
INDEX_COLUMNS = {"door#", "hwset#"}
WRAPPERS = re.compile(r"</?(?:mark|u|b|strong)>|\*\*|^#{1,6}\s+", re.I)


@dataclass(frozen=True)
class Line:
    page: int
    start: int
    text: str
    label: str


def _cells(line):
    return [WRAPPERS.sub("", cell.strip()).strip()
            for cell in re.split(r"<br\s*/?>|\|", line, flags=re.I) if cell.strip()]


def _lines(markdown):
    lines, offset, page = [], 0, None
    for raw in markdown.splitlines(keepends=True):
        line = raw.strip()
        marker = PAGE_MARKER.fullmatch(line)
        if marker:
            page = int(marker[1])
        elif line and page is not None:
            cells = _cells(line)
            label = cells[0] if cells else ""
            lines.append(Line(page, offset, line, label))
        offset += len(raw.encode())
    return lines


def _split_heading(text, page, text_headings):
    # Match only independently observed headings; stripped boundaries are for matching, not source repair.
    def compact(cells):
        return "".join(re.sub(r"\s+", "", c).casefold() for c in cells if c.casefold() != "note:")

    first_fragments = [_cells(cell)[:1] for cell in text.split("|")]
    views = (compact(_cells(text)), compact([p[0] for p in first_fragments if p]))
    return [line for line in sorted(text_headings.get(page, ()))
            if any(re.sub(r"\s+", "", line).casefold() in view for view in views)]


def discover(markdown, page_count, *, text_headings=None):
    """Return evidence, not interpreted door tags, quantities or component values."""
    pages = [int(match[1]) for match in PAGE_MARKER.finditer(markdown)]
    if pages != list(range(1, page_count + 1)) or not pages:
        raise ValueError("invalid_discovery_page_sequence")
    lines = _lines(markdown)
    end = len(markdown.encode())
    candidates, row_indices, supplier_indices, breaks, issues = [], [], [], [], []
    legend_table = False
    for index, line in enumerate(lines):
        cells = _cells(line.text)
        labels = [(label, match[1]) for cell in cells
                  if (label := INLINE_OPENING.sub("", cell))
                  and (match := KNOWN.fullmatch(label))]
        other = OTHER.fullmatch(line.label) if not labels else None
        if len(labels) > 1:
            issues.append({"code": "multiple_headings_on_line", "page": line.page, "offset": line.start})
        known = labels[0] if labels else None
        if known:
            candidates.append((index, known[0], known[1], None))
        elif text_headings and line.text.startswith("|") and (
            recovered := _split_heading(line.text, line.page, text_headings)
        ):
            for label in recovered:
                candidates.append((index, label, KNOWN.fullmatch(label)[1], None))
            issues.append({"code": "heading_recovered_from_split_table_row", "page": line.page,
                           "offset": line.start, "refs": [KNOWN.fullmatch(label)[1] for label in recovered]})
        elif other and any(char.isdigit() for char in other[2]) and not DOORS.search(line.label):
            if other[1].casefold() not in {"item", "page", "finish", "code"}:
                candidates.append((index, line.label, other[2], other[1].casefold()))
        if not line.text.startswith("|"):
            legend_table = False
        elif cells and cells[0].casefold() in {"code", "abbreviation"}:
            legend_table = True
        if not legend_table and ROW.match(re.sub(r"<br\s*/?>|\*\*", "", line.text, flags=re.I)):
            row_indices.append(index)
        if not legend_table and SUPPLIER_ONLY.search(" ".join(cells)):
            supplier_indices.append(index)
        if BREAK.match(line.label) or INDEX_COLUMNS <= {cell.replace(" ", "").casefold() for cell in cells}:
            breaks.append(index)

    def section_stop(index):
        following = bisect_right(breaks, index)
        return breaks[following] if following < len(breaks) else len(lines)

    def evidence(start, stop):
        rows = row_indices[bisect_right(row_indices, start):bisect_right(row_indices, stop - 1)]
        suppliers = supplier_indices[bisect_right(supplier_indices, start):bisect_right(supplier_indices, stop - 1)]
        return rows, suppliers, any(DOORS.search(line.label) for line in lines[start + 1:stop])

    supported, suspects = [], []
    for ordinal, (index, label, ref, family) in enumerate(candidates):
        next_index = candidates[ordinal + 1][0] if ordinal + 1 < len(candidates) else len(lines)
        rows, suppliers, doors = evidence(index, min(next_index, section_stop(index)))
        if family is None or ((rows or suppliers) and doors):
            supported.append((index, label, ref))
        elif rows or suppliers:
            suspects.append(index)

    sets, owned_rows = [], set()
    readable = {line.page for line in lines}
    for page in pages:
        if page not in readable:
            issues.append({"code": "no_readable_text", "page": page})
    for ordinal, (start, label, ref) in enumerate(supported):
        next_start = supported[ordinal + 1][0] if ordinal + 1 < len(supported) else len(lines)
        stop = min(next_start, section_stop(start))
        heading = lines[start]
        rows, suppliers, doors = evidence(start, stop)
        owned_rows.update(rows)
        if not (rows or suppliers):
            issues.append({"code": "heading_without_component_evidence", "page": heading.page,
                           "ref": ref, "offset": heading.start})
        sets.append({
            "ordinal": ordinal, "ref": ref, "label": label,
            "heading_page": heading.page, "start": heading.start,
            "end": lines[stop].start if stop < len(lines) else end,
            "pages_with_quantity_evidence": sorted({lines[row].page for row in rows}),
            "supplier_requirement_candidates": len(suppliers),
            "quantity_row_candidates": len(rows), "door_list_cue": doors,
        })
    for ref, count in Counter(item["ref"] for item in sets).items():
        if count > 1:
            issues.append({"code": "duplicate_set_ref", "ref": ref})
    for index in suspects:
        issues.append({"code": "unconfirmed_heading", "page": lines[index].page, "offset": lines[index].start})
    for index in row_indices:
        if index not in owned_rows and lines[index].text.startswith("|"):
            issues.append({"code": "unassigned_quantity_row", "page": lines[index].page, "offset": lines[index].start})
    status = "NEEDS_REVIEW" if issues else "READY" if sets else "NO_SCHEDULE_FOUND"
    return {
        "version": VERSION, "status": status, "pdf_page_count": page_count,
        "markdown_sha256": digest(markdown.encode()), "sets": sets, "issues": issues,
        "heading_candidates": [
            {**asdict(lines[index]), "label": label, "ref": ref, "heading_prefix": family}
            for index, label, ref, family in candidates
        ],
    }


def inspect_pdf(path, markdown=None):
    import pymupdf

    path = require_pdf(path)
    data = path.read_bytes()
    sha = digest(data)
    renderer = version("pymupdf4llm")
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        text_headings = {}
        native_pages = {}
        text_counts = Counter()
        for page in pdf:
            native_pages[page.number + 1] = [s.strip() for s in page.get_text(sort=True).splitlines() if s.strip()]
            for line in native_pages[page.number + 1]:
                label = INLINE_OPENING.sub("", line.strip())
                if match := TEXT_HEADING.search(label):
                    text_counts[page.number + 1, match[1]] += 1
                if KNOWN.fullmatch(label):
                    text_headings.setdefault(page.number + 1, set()).add(label)
        count = pdf.page_count
        if markdown is None:
            chunks = pdf.to_markdown(**OPTIONS)
            _, files = artifacts(path.name, sha, renderer, count, chunks)
            markdown = next(content.decode() for name, content in files.items() if name.endswith(".md"))
        report = discover(markdown, count, text_headings=text_headings)
        derived, audit = repair(markdown, native_pages, report, pdf)
    if audit["edits"]:
        checked = discover(derived, count, text_headings=text_headings)
        def inventory(result):
            return [(s["heading_page"], s["ref"]) for s in result["sets"]]

        if inventory(checked) != inventory(report):
            raise ValueError("integrity_changed_heading_inventory")
        report = checked
    for table in audit["tables"]:
        if table["decision"] == "REVIEW":
            report["issues"].append({"code": "native_table_review", **table})
            report["status"] = "NEEDS_REVIEW"
    _check_text_headings(report, text_counts)
    result = {"pdf_sha256": sha, "renderer_version": renderer, "integrity": audit, **report}
    return result, markdown, derived


def discover_pdf(path, *, output=None):
    result, markdown, derived = inspect_pdf(path)
    if output is not None:
        from .gate import write_report

        write_report(output, path, result, markdown, derived)
    return result


def _check_text_headings(report, text_headings):
    observed = Counter((item["heading_page"], item["ref"]) for item in report["sets"])
    for (page, ref), count in sorted((text_headings - observed).items()):
        report["issues"].append({
            "code": "text_heading_missing_from_markdown_spans", "page": page, "ref": ref, "count": count,
        })
        report["status"] = "NEEDS_REVIEW"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--output", type=Path, help="New directory for original and derived Markdown and audit")
    args = parser.parse_args()
    report = discover_pdf(args.pdf, output=args.output)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "READY" else 1


if __name__ == "__main__":
    raise SystemExit(main())
