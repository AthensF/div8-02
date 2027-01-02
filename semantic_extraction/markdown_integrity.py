"""Conservative repairs of split headings and flattened component tables."""

import os
import re
from importlib.metadata import version

from .context import digest

RULES_VERSION = "1.2.1"
MIN_WORDS_VERTICAL = int(os.environ.get("DIV8_MIN_WORDS_VERTICAL", "10"))
if MIN_WORDS_VERTICAL < 1:
    raise ValueError("invalid_min_words_vertical")
TABLE_OPTIONS = dict(strategy="text", use_layout=False, min_words_vertical=MIN_WORDS_VERTICAL)
# Opt in by heading family, never by table width alone.
COMPONENT_HEADERS = {
    "Set #": {
        4: ("Quantity and Description", "Catalog Number", "Finish", "Manufacturer"),
        5: ("Quantity", "Description", "Catalog Number", "Finish", "Manufacturer"),
    },
    "Hardware Group No.": {},  # Hagerstown: printed headers, including a unit column.
    "Heading #": {},  # Bridgeport: mixed opening and component rows.
}
INSTRUCTION = re.compile(r"Provide each [^:|]+ with the following:", re.I)


def _compact(text):
    return "".join(text.split())


def _columns(row):
    if not row.startswith("|") or not row.endswith("|"):
        return []
    return [cell.split("<br>") if cell else [] for cell in row[1:-1].split("|")]


def _separate_notes(columns, heading, before):
    """Only peel the last fragments of adjacent cells; prove all leftovers precede the heading."""
    target = _compact(heading)
    matches = []
    for start in range(len(columns)):
        joined = ""
        for stop in range(start, len(columns)):
            if not columns[stop] or not columns[stop][-1].strip():
                break
            joined += _compact(columns[stop][-1])
            if not target.startswith(joined):
                break
            if joined != target or stop == start:
                continue
            keep = [cell[:-1] if start <= i <= stop else cell for i, cell in enumerate(columns)]
            remaining = [part for cell in keep for part in cell]
            if not remaining:
                matches.append("")
                continue
            # NOTE markers and their bodies are stored in separate columns.
            notes = remaining.count("NOTE:")
            positions = [m.start() for m in re.finditer("NOTE:", before)]
            if not notes or len(positions) < notes:
                continue
            prefix, suffix = before[:positions[-notes]], before[positions[-notes]:]
            marker = remaining.index("NOTE:")
            bodies = remaining[marker + notes:]
            if (remaining[marker:marker + notes] == ["NOTE:"] * notes and bodies
                    and prefix.endswith(_compact("".join(remaining[:marker])))
                    and suffix.replace("NOTE:", "") == _compact("".join(bodies))):
                matches.append("|" + "|".join("<br>".join(c) for c in keep) + "|")
    return matches[0] if len(matches) == 1 else None


def _replacement(rows, heading, lead, before):
    columns = _columns(rows[0])
    if not columns or not INSTRUCTION.fullmatch(lead):
        return None
    # A renderer may interleave two printed lines, one fragment per column per line.
    if all(len(c) <= 2 or not any(c[2:]) for c in columns):
        top = ""
        for index, col in enumerate(columns):
            if not col:
                continue
            top += col[0]
            if _compact(top) != _compact(heading):
                continue
            # A trailing word fragment can occupy its own cell without a leading break.
            bottom = "".join(c[1] for c in columns[:index + 1] if len(c) > 1)
            bottom += "".join(part for c in columns[index + 1:] for part in c)
            if _compact(bottom) == _compact(lead):
                return 1, ["", heading, "", lead, ""]
    if len(rows) < 2:
        return None
    following = _columns(rows[1])
    if _compact("".join(part for col in following for part in col)) != _compact(lead):
        return None
    keep = _separate_notes(columns, heading, before)
    if keep is not None:
        return 2, ([keep] if keep else []) + ["", heading, "", lead, ""]


def _native_rows(page, label, following):
    headings = page.search_for(label)
    stops = page.search_for(following) if following else []
    if len(headings) != 1 or (following and len(stops) != 1):
        return []
    top = headings[0].y1
    bottom = stops[0].y0 if stops else page.rect.y1
    candidates = []
    for table in page.find_tables(**TABLE_OPTIONS).tables:
        if table.col_count != 5:
            continue
        rows = []
        grid = None
        for row, values in zip(table.rows, table.extract()):
            if not top <= row.bbox[1] < row.bbox[3] <= bottom:
                continue
            cells = [(v or "").strip() for v in values]
            if not cells[0].isdigit() or not re.search(r"[A-Za-z]", cells[1]):
                continue
            if any(c is None for c in row.cells) or any(re.search(r"[|\r\n]", v) for v in cells):
                return []
            bounds = [(c[0], c[2]) for c in row.cells]
            if grid is not None and bounds != grid:
                return []
            grid = bounds
            rows.append(cells)
        if rows:
            candidates.append(rows)
    return candidates[0] if len(candidates) == 1 else []


def _match_block(block, rows):
    """Match one flattened paragraph, optionally followed by the last two columns."""
    def tokens(matrix):
        return " ".join(v for row in matrix for v in row).split()

    first, _, rest = block.partition("\n")
    text = first.removeprefix("- ").strip()
    # The renderer can append this heading before the detached columns.
    heading = re.search(r"\s+(Operational description:)$", text, re.I)
    if heading:
        text = text[:heading.start()]
    if text.split() == tokens(rows):
        return len(first), "ordered", heading
    if text.split() != tokens(row[:-2] for row in rows):
        return None
    tail = rest.lstrip("\n")
    detached = tail.split("\n\n", 1)[0]
    if detached.startswith("|"):
        lines = detached.splitlines()
        if (len(lines) < 2 or not re.fullmatch(r"\|-+\|-+\|", lines[1])
                or any(not re.fullmatch(r"\|[^|]*\|[^|]*\|", line.strip()) for line in lines)):
            return None
        actual = [line.strip()[1:-1].split("|") for line in lines[:1] + lines[2:]]
        if actual != [r[-2:] for r in rows if any(r[-2:])]:
            return None
    elif not detached or detached.split() != tokens(row[-2:] for row in rows):
        return None
    return len(block) - len(tail) + len(detached), "detached", heading


def _legend_codes(preamble, title):
    match = re.search(rf"(?m)^# [A-Z]\. {title} List *\n\n\|Code\|[^\n]+\n\|---\|---\|\n"
                      r"((?:\|[^|\n]+\|[^|\n]+\|\n)+)", preamble)
    return {line.split("|")[1] for line in match[1].splitlines()} if match else set()


def _annotate_table(edit, item, lines, finishes, manufacturers):
    width = lines[0].count("|") - 1
    columns = next((mapping.get(width) for prefix, mapping in COMPONENT_HEADERS.items()
                    if item["label"].startswith(prefix)), None)
    if not columns or lines[1] != "|" + "---|" * width:
        return
    # The converter treats the first data row as a header. Move the separator,
    # not the data, and keep notes occupying only the first cell unchanged.
    data = lines[:1] + lines[2:]
    pattern = r"^\|\d+ [A-Za-z]" if width == 4 else r"^\|\d+\|[A-Za-z]"
    if not re.match(pattern, data[0]):
        return
    evidence = 0
    for line in data:
        cells = line[1:-1].split("|")
        if len(cells) != width or not line.endswith("|"):
            return
        if not re.match(pattern, line):
            if any(cells[1:]):
                return
            continue
        if cells[-1] and cells[-1] not in manufacturers:
            return
        evidence += cells[-2] in finishes and cells[-1] in manufacturers
    if evidence < 2:
        return
    header = "|" + "|".join(columns) + "|"
    edit["annotation"] = dict(kind="generated_component_header", ref=item["ref"], header=header)
    edit["after"] = edit["after"].replace("\n".join(lines), "\n".join([header, lines[1], *data]), 1)


def _opening_table(span, item, native, finishes, manufacturers):
    """Lift a printed opening (and optional set heading) out of an empty-cell row."""
    label = item["label"]
    if not label.startswith("Set #"):
        return
    match = re.match(
        rf"(?:# {re.escape(label)} *\n\n\||\|({re.escape(label)})<br>)"
        r"(Doors: [^|<\n]+)\|\|\|\|\n(?:\|---\|---\|---\|---\|\n)?"
        r"(\|\d+ [^\n]*(?:\n\|\d+ [^\n]*)+)(?!\n\|)", span)
    if not match:
        return
    embedded, opening, data = match.groups()
    if native.count(label) != 1:
        return
    index = native.index(label)
    if native[index:index + 2] != [label, opening]:
        return
    lines = data.splitlines()
    lines.insert(1, "|---|---|---|---|")
    prefix = ("\n" if embedded else "") + f"# {label}\n\n{opening}\n\n"
    start = item["start"]
    edit = dict(page=item["heading_page"], start=start, end=start + len(match[0].encode()),
                rule="embedded_opening", before=match[0], after=prefix + "\n".join(lines),
                native_lines=[label, opening])
    _annotate_table(edit, item, lines, finishes, manufacturers)
    if "annotation" in edit:
        return edit


def _recover_tables(raw, pdf, sets, edits, native_pages):
    decisions = []
    preamble = raw[:sets[0]["start"]].decode() if sets else ""
    finishes = _legend_codes(preamble, "Finish")
    manufacturers = _legend_codes(preamble, "Manufacturer")
    for index, item in enumerate(sets):
        number = item["heading_page"]
        decision = {"ref": item["ref"], "page": number, "decision": "KEEP"}
        decisions.append(decision)
        span = raw[item["start"]:item["end"]].decode().split("<!-- PDF page ", 1)[0]
        # Only probe non-table lines containing repeated quantity/description starts.
        hits = [m for m in re.finditer(r"(?m)^(?:- )?\d+ [A-Za-z].*", span)
                if len(re.findall(r"(?<!\S)\d+ [A-Za-z]", m[0])) >= 3]
        if not hits:
            if finishes and manufacturers:
                opening = _opening_table(span, item, native_pages.get(number, []), finishes, manufacturers)
                if opening:
                    edits.append(opening)
                    decision.update(decision="RECOVER", reason="embedded_opening", start=item["start"])
                    continue
                table = re.search(r"(?m)^\|\d+[ |][^\n]*\n\|---[^\n]*(?:\n\|[^\n]*)*", span)
                if table:
                    start = item["start"] + len(span[:table.start()].encode())
                    edit = dict(page=number, start=start, end=start + len(table[0].encode()),
                                rule="component_header", before=table[0], after=table[0])
                    _annotate_table(edit, item, table[0].splitlines(), finishes, manufacturers)
                    if "annotation" in edit:
                        edits.append(edit)
            continue
        decision.update(decision="REVIEW", reason="ambiguous_block")
        if len(hits) != 1 or re.search(r"(?m)^\|\d+[ |]", span):
            continue
        following = sets[index + 1] if index + 1 < len(sets) else None
        stop = following["label"] if following and following["heading_page"] == number else None
        rows = _native_rows(pdf[number - 1], item["label"], stop)
        decision.update(native_rows=len(rows), reason="unverified_geometry_or_boundary")
        if len(rows) < 2:
            continue
        pos = hits[0].start()
        block = span[pos:]
        match = _match_block(block, rows)
        if not match:
            decision.update(reason="content_mismatch")
            continue
        length, order, heading = match
        lines = ["|" + "|".join(row) + "|" for row in rows]
        lines.insert(1, "|---|---|---|---|---|")
        after = "\n".join(lines) + ("\n\n" + heading[1] if heading else "")
        before = block[:length]
        start = item["start"] + len(span[:pos].encode())
        edit = dict(page=number, start=start, end=start + len(before.encode()),
                    rule="native_table", before=before, after=after, native_lines=[lines[0]])
        _annotate_table(edit, item, lines, finishes, manufacturers)
        edits.append(edit)
        decision.update(decision="RECOVER", reason=order, start=start)
    return decisions


def repair(markdown, native_pages, report, pdf=None):
    """Return derived bytes and non-overlapping edits in original UTF-8 byte coordinates."""
    raw = markdown.encode()
    if digest(raw) != report["markdown_sha256"]:
        raise ValueError("integrity_source_changed")
    edits = []
    for issue in report["issues"]:
        if issue["code"] != "heading_recovered_from_split_table_row" or len(issue["refs"]) != 1:
            continue
        page, start = issue["page"], issue["offset"]
        candidates = [s for s in report["sets"] if s["ref"] == issue["refs"][0]]
        if len(candidates) != 1 or candidates[0]["start"] != start:
            continue
        heading = candidates[0]["label"]
        native = native_pages[page]
        if native.count(heading) != 1:
            continue
        index = native.index(heading)
        if index + 1 == len(native):
            continue
        lead = native[index + 1]
        rows = raw[start:].split(b"\n", 2)[:2]
        match = _replacement([r.decode() for r in rows], heading, lead, _compact("".join(native[:index])))
        if not match:
            continue
        count, replacement = match
        original = b"\n".join(rows[:count])
        edits.append({"page": page, "start": start, "end": start + len(original),
                      "rule": "split_heading_and_instruction", "before": original.decode(),
                      "after": "\n".join(replacement), "native_lines": [heading, lead]})
    tables = _recover_tables(raw, pdf, report["sets"], edits, native_pages) if pdf is not None else []
    edits.sort(key=lambda edit: edit["start"])
    result = raw
    limit = len(raw)
    for edit in reversed(edits):
        if edit["end"] > limit:
            raise ValueError("overlapping_integrity_edits")
        result = result[:edit["start"]] + edit["after"].encode() + result[edit["end"]:]
        limit = edit["start"]
    return result.decode(), {"rules_version": RULES_VERSION, "input_sha256": digest(raw),
                             "output_sha256": digest(result), "edits": edits, "tables": tables,
                             "table_options": TABLE_OPTIONS, "pymupdf_version": version("pymupdf")}
