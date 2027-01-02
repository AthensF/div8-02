"""Separate opaque private-use PDF glyphs from extraction text."""

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from .context import ExtractionError, PAGE_MARKER, digest

CLEANUP_VERSION = "1.0.0"
BREAK = re.compile(r"<br\s*/?>", re.I)


def private_use(text):
    return Counter(c for c in text if 0xE000 <= ord(c) <= 0xF8FF)


def _cells(line):
    if not line.startswith("|") or not line.endswith("|"):
        return None
    return line[1:-1].split("|")


def _clean_cell(cell):
    parts = BREAK.split(cell)
    cleaned = []
    removed = 0
    for part in parts:
        before = len(part)
        part = "".join(c for c in part if not 0xE000 <= ord(c) <= 0xF8FF)
        removed += before - len(part)
        # Empty fragments are separators around a glyph, not meaningful line breaks.
        if part or cell in ("\uf09d", "\uf07e"):
            cleaned.append(part)
    while cleaned and not cleaned[0]:
        cleaned.pop(0)
    while cleaned and not cleaned[-1]:
        cleaned.pop()
    return "<br>".join(cleaned), removed


def glyph_evidence(pdf):
    """Return positionally evidenced private-use spans, or fail for ambiguous spans."""
    import pymupdf

    occurrences = []
    with pymupdf.open(stream=Path(pdf).read_bytes(), filetype="pdf") as document:
        for page in document:
            spans = []
            for block in page.get_text("dict").get("blocks", []):
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        if span.get("text", "").strip():
                            spans.append(span)
            for span in spans:
                text = span.get("text", "")
                glyphs = [c for c in text if 0xE000 <= ord(c) <= 0xF8FF]
                if not glyphs:
                    continue
                if len(glyphs) != len(text) or len(set(glyphs)) != 1:
                    raise ExtractionError("unsupported_private_use_glyph_span")
                box = list(span.get("bbox", ()))
                width = (box[2] - box[0]) / len(glyphs) if len(box) == 4 else 0
                center = (box[1] + box[3]) / 2 if len(box) == 4 else 0
                row = []
                for other in spans:
                    other_box = other.get("bbox", ())
                    if len(other_box) == 4 and abs((other_box[1] + other_box[3]) / 2 - center) <= 1.5:
                        row.append((other_box[0], other.get("text", "").strip()))
                row_text = " ".join(text for _, text in sorted(row) if text)
                for glyph_index, char in enumerate(glyphs):
                    glyph_box = list(box)
                    if len(glyphs) > 1 and len(box) == 4:
                        glyph_box[0], glyph_box[2] = box[0] + glyph_index * width, box[0] + (glyph_index + 1) * width
                    occurrences.append({
                        "page": page.number + 1, "codepoint": f"U+{ord(char):04X}",
                        "font": span.get("font"), "color": span.get("color"),
                        "bbox": [round(v, 3) for v in glyph_box], "row_text": row_text,
                    })
    return occurrences

def cleanup(markdown, occurrences):
    """Remove verified private-use glyphs and empty fragments they created."""
    native = defaultdict(Counter)
    for item in occurrences:
        native[item["page"]][chr(int(item["codepoint"][2:], 16))] += 1
    matches = list(PAGE_MARKER.finditer(markdown))
    if not matches or matches[0].start() != 0:
        raise ExtractionError("invalid_markdown_page_markers")
    output = []
    edits = []
    discrepancies = []
    for index, marker in enumerate(matches):
        page = int(marker[1])
        end = matches[index + 1].start() if index + 1 < len(matches) else len(markdown)
        body = markdown[marker.end():end]
        current = private_use(body)
        expected = native[page]
        unexpected = {c for c in current if c not in expected}
        if current != expected or unexpected:
            discrepancies.append({"code": "private_use_glyph_count_mismatch", "page": page,
                                  "markdown": {f"U+{ord(c):04X}": n for c, n in sorted(current.items())},
                                  "native": {f"U+{ord(c):04X}": n for c, n in sorted(expected.items())}})
        if unexpected or any(current[c] > expected[c] for c in current):
            output.extend((marker[0], body))
            continue
        before = body
        cleaned_lines = []
        removed = 0
        for line in body.splitlines(keepends=True):
            newline = "\n" if line.endswith("\n") else ""
            content = line[:-1] if newline else line
            cells = _cells(content)
            if cells is None:
                changed = "".join(c for c in content if not 0xE000 <= ord(c) <= 0xF8FF)
                removed += len(content) - len(changed)
                cleaned_lines.append(changed + newline)
            else:
                cells, counts = zip(*(_clean_cell(cell) for cell in cells))
                removed += sum(counts)
                cleaned_lines.append("|" + "|".join(cells) + "|" + newline)
        after = "".join(cleaned_lines)
        if removed:
            edits.append({"page": page, "glyphs_removed": removed,
                          "before_sha256": digest(before.encode()), "after_sha256": digest(after.encode())})
        output.extend((marker[0], after))
    cleaned = "".join(output)
    audit = {"rules_version": CLEANUP_VERSION,
             "input_sha256": digest(markdown.encode()), "output_sha256": digest(cleaned.encode()),
             "rule": "remove_private_use_glyphs", "occurrences": occurrences, "page_edits": edits,
             "discrepancies": discrepancies,
             "counts": {"native": len(occurrences), "markdown_before": sum(private_use(markdown).values()),
                        "markdown_after": sum(private_use(cleaned).values()),
                        "removed": sum(item["glyphs_removed"] for item in edits)}}
    return cleaned, audit


def cleanup_pdf(pdf, markdown):
    return cleanup(markdown, glyph_evidence(pdf))
