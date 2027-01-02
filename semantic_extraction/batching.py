"""Deterministic hardware-set slices and ordered, non-generative merge."""

import re

from ingestion.arrival import conversion_id_valid

from .context import (
    DEFAULT_VERSION, PAGE_MARKER, PROMPT_FILES, SCHEMAS, SET_HEADING,
    ExtractionError, digest, json_bytes, marked_pages,
)
from .validation import GROUP_ITEM, QUANTIFIED_ROW, TAGGED_OPENING, source_coverage, validate_schedule, validate_shape

VERSION = "1"
DOCUMENT_BATCH_SIZE = 20
DOCUMENT_BATCH_POLICY_VERSION = "bridgeport-document-v1"
EXPERIMENT_REFS = tuple(str(n) for n in range(41, 61))
PAGE_ONLY = re.compile(
    r"^\s*(?:<mark>Item\s*#[^<]*</mark>|<mark>Page\s+[0-9]+[^<]*</mark>|<!--.*?-->)?\s*$",
    re.IGNORECASE,
)
CONTINUATION = re.compile(r"(?i)\b(?:threshold|hinge|lockset|closer|strike|gasketing)\b")
STANDALONE_COMPONENT = re.compile(
    r"^\s*<mark>(\d+)\s+(Threshold|Hinge|Closer|Lockset|Gasketing|Door Stop)</mark>\s*$",
    re.IGNORECASE,
)


def parse_batch_conf(conf):
    if not isinstance(conf, dict) or set(conf) - {
        "markdown_conversion_id", "batch_size", "mode", "prompt_version", "schema_version", "resume_from_run_id",
        "window",
    }:
        raise ExtractionError("invalid_batch_config")
    if not conversion_id_valid(conf.get("markdown_conversion_id")):
        raise ExtractionError("invalid_markdown_conversion_id")
    mode = conf.get("mode")
    if mode not in ("experiment", "document"):
        raise ExtractionError("invalid_batch_mode")
    explicit_size = "batch_size" in conf
    size = conf["batch_size"] if explicit_size else DOCUMENT_BATCH_SIZE if mode == "document" else None
    if type(size) is not int or not 1 <= size <= 90:
        raise ExtractionError("invalid_batch_size")
    prompt, schema = conf.get("prompt_version", DEFAULT_VERSION), conf.get("schema_version", DEFAULT_VERSION)
    if prompt not in PROMPT_FILES or schema not in SCHEMAS:
        raise ExtractionError("unknown_extraction_version")
    resume = conf.get("resume_from_run_id")
    if resume is not None and (not isinstance(resume, str) or not resume.strip() or len(resume) > 250):
        raise ExtractionError("invalid_resume_run_id")
    if isinstance(resume, str) and not re.fullmatch(r"[A-Za-z0-9_.~:+-]{1,250}", resume):
        raise ExtractionError("invalid_resume_run_id")
    result = dict(markdown_conversion_id=conf["markdown_conversion_id"], batch_size=size, mode=mode,
                  prompt_version=prompt, schema_version=schema, resume_from_run_id=resume)
    if "window" in conf:
        window = conf["window"]
        if (mode != "experiment" or not isinstance(window, list) or len(window) != 2
                or not all(isinstance(ref, str) and ref.strip() for ref in window)):
            raise ExtractionError("invalid_experiment_window")
        result["window"] = window
    if mode == "document":
        result.update(batch_size_policy_version=DOCUMENT_BATCH_POLICY_VERSION,
                      batch_size_source="explicit" if explicit_size else "document_default")
    return result


def split_sets(markdown):
    """Return lossless byte spans; only page-marker prefixes are repeated in slices."""
    pages = marked_pages(markdown)
    if tuple(pages) != tuple(range(3, 50)):
        raise ExtractionError("unexpected_bridgeport_page_sequence")
    lines = markdown.splitlines(keepends=True)
    positions = []
    offset = 0
    page = None
    first = None
    for line in lines:
        if marker := PAGE_MARKER.match(line.rstrip("\r\n")):
            page = int(marker[1])
        matches = SET_HEADING.findall(line)
        if matches:
            if len(matches) != 1 or not line.lstrip().startswith(("|", "#", "<mark>")):
                raise ExtractionError("ambiguous_hardware_set_heading")
            positions.append((matches[0], offset, page))
            if first is None:
                first = offset
        elif first is None and line.strip() and not (
            PAGE_ONLY.fullmatch(line.strip()) or "Hardware Schedule" in line or line.lstrip().startswith("<!--")
        ):
            raise ExtractionError("orphan_schedule_content")
        offset += len(line.encode("utf-8"))
    if [ref for ref, _, _ in positions] != [str(n) for n in range(1, 91)]:
        raise ExtractionError("unexpected_hardware_set_headings")
    raw = markdown.encode("utf-8")
    spans = []
    for index, (ref, start, heading_page) in enumerate(positions):
        end = positions[index + 1][1] if index + 1 < len(positions) else len(raw)
        part = raw[start:end].decode("utf-8")
        prefix = f"<!-- PDF page {heading_page} -->\n" if not PAGE_MARKER.match(part) else ""
        context = prefix + part
        evidence = source_coverage(marked_pages(context))
        if list(evidence) != [ref]:
            raise ExtractionError("set_boundary_evidence_mismatch")
        # Ignore page-layout and item-number-only lines but require substantive continuation evidence.
        required = {heading_page}
        standalone = []
        for number, body in marked_pages(context).items():
            if number == heading_page:
                continue
            previous = ""
            for line in body.splitlines():
                if match := STANDALONE_COMPONENT.match(line):
                    detail = previous.removeprefix("<mark>").removesuffix("</mark>") if (
                        previous.startswith("<mark>") and previous.endswith("</mark>")) else ""
                    standalone.append([number, int(match[1]), match[2].strip(), detail])
                if line.strip():
                    previous = line.strip()
            if any(QUANTIFIED_ROW.match(line) or CONTINUATION.search(line)
                   for line in body.splitlines() if not line.strip().startswith("<mark>Page ")):
                required.add(number)
        spans.append(dict(ref=ref, start=start, end=end, raw=part, heading_page=heading_page,
                          pages=sorted(required), required_pages=sorted(required),
                          quantified_rows=evidence[ref].quantified_rows,
                          opening_tags=sorted(evidence[ref].opening_tags),
                          group_item_refs=sorted(evidence[ref].group_item_refs),
                          standalone=standalone,
                          context=context))
    if first is None or b"".join(raw[span["start"]:span["end"]] for span in spans) != raw[first:]:
        raise ExtractionError("set_spans_do_not_reconstruct_source")
    # The original full-context coverage and per-set isolated scan must agree.
    full = source_coverage(pages)
    for span in spans:
        item = full[span["ref"]]
        if (item.quantified_rows, item.opening_tags, item.group_item_refs) != (
            span["quantified_rows"], set(span["opening_tags"]), set(span["group_item_refs"])
        ):
            raise ExtractionError("set_boundary_evidence_mismatch")
    return spans


def make_batches(spans, size, mode):
    selected = spans if mode == "document" else spans[40:60]
    if mode == "experiment" and tuple(s["ref"] for s in selected) != EXPERIMENT_REFS:
        raise ExtractionError("unexpected_experiment_set_range")
    if not selected:
        raise ExtractionError("empty_batch_manifest")
    result = []
    for index in range(0, len(selected), size):
        group = selected[index:index + size]
        # Original spans are contiguous; only the first physical marker is synthetic.
        context = f"<!-- PDF page {group[0]['heading_page']} -->\n" + "".join(s["raw"] for s in group)
        evidence = source_coverage(marked_pages(context))
        if list(evidence) != [s["ref"] for s in group]:
            raise ExtractionError("batch_boundary_evidence_mismatch")
        result.append(dict(ordinal=len(result) + 1, refs=[s["ref"] for s in group],
                           start=group[0]["start"], end=group[-1]["end"],
                           context=context, context_sha256=digest(context.encode()),
                           evidence={s["ref"]: {k: s[k] for k in (
                               "heading_page", "pages", "required_pages", "quantified_rows",
                               "opening_tags", "group_item_refs", "standalone")} for s in group}))
    return result


def _listed_tags(text):
    collecting = False
    for line in text.splitlines():
        cells = [cell.split("<br>") for cell in line.strip().strip("|").split("|")]
        if "".join("".join(c[0].split()) for c in cells).casefold() == "foruseondoor#(s):":
            collecting = True
            line = " ".join(part for cell in cells for part in cell[1:])
        line = re.sub(r"<br\s*/?>", " ", line, flags=re.I).strip(" #*|")
        if not line or not line.strip("|-: "):
            continue
        compact = line.replace("|", "")
        header = re.search(r"(?:^|\s)(?:Doors?|For use on Door #\(s\)):\s*(.*)$", compact, re.I)
        if header:
            collecting = True
            line = header[1]
            if not line:
                continue
        if collecting:
            tokens = re.split(r"[\s,|]+", line.strip(" ,|"))
            if not all(re.fullmatch(r"(?=.*\d)[\w./-]+", token) for token in tokens):
                collecting = False
            else:
                yield from tokens


def _span_evidence(item, text):
    heading = item["heading_page"]
    pages = marked_pages(f"<!-- PDF page {heading} -->\n" + text)
    required = {heading}
    tags, groups, standalone = set(_listed_tags(text)), set(), []
    rows = 0
    for page, body in pages.items():
        previous = ""
        for line in body.splitlines():
            clean = line.replace("**", "")
            if (QUANTIFIED_ROW.match(clean) or re.match(r"^\|\s*\d+\s+[A-Za-z][^|]*\|", clean)
                    and not TAGGED_OPENING.search(clean)):
                required.add(page)
                rows += 1
            if page != heading and (part := STANDALONE_COMPONENT.fullmatch(line)):
                standalone.append([page, int(part[1]), part[2], previous.removeprefix("<mark>").removesuffix("</mark>")])
                required.add(page)
            tags.update(TAGGED_OPENING.findall(line))
            tags.update(re.findall(r"\b1 (?:single door|pair of doors|double door) ([\w./-]+\.),", line, re.I))
            groups.update(GROUP_ITEM.findall(line))
            if line.strip():
                previous = line.strip()
    if item["quantity_row_candidates"] or item["supplier_requirement_candidates"]:
        rows = max(rows, 1 if not standalone else 0)
    return dict(label=item["label"], heading_page=heading, pages=list(pages),
                required_pages=sorted(required), quantified_rows=rows, standalone=standalone,
                opening_tags=sorted(tags), group_item_refs=sorted(groups))


def discovered_batches(markdown, report, size, window=None):
    """Slice only verified set ranges, retaining physical page markers across gaps."""
    raw = markdown.encode()
    spans = report["sets"]
    refs = [item["ref"] for item in spans]
    if (report["status"] != "READY" or report["issues"] or digest(raw) != report["markdown_sha256"]
            or not refs or len(set(refs)) != len(refs) or size < 1):
        raise ExtractionError("unverified_schedule_discovery")
    if window is not None:
        if any(ref not in refs for ref in window) or refs.index(window[0]) > refs.index(window[1]):
            raise ExtractionError("invalid_experiment_window")
        spans = spans[refs.index(window[0]):refs.index(window[1]) + 1]
    batches = []
    previous_end = 0
    for i in range(0, len(spans), size):
        selected = spans[i:i + size]
        evidence, parts = {}, []
        last_page, end = None, previous_end
        for span in selected:
            start, stop = span["start"], span["end"]
            if not end <= start < stop <= len(raw):
                raise ExtractionError("invalid_discovery_boundaries")
            page = span["heading_page"]
            text = raw[start:stop].decode()
            if page != last_page:
                parts.append(f"<!-- PDF page {page} -->\n")
            parts.append(text)
            item = _span_evidence(span, text)
            evidence[span["ref"]] = item
            last_page, end = item["pages"][-1], stop
        context = "".join(parts)
        previous_end = end
        marked_pages(context)
        batches.append(dict(ordinal=len(batches) + 1, refs=list(evidence), evidence=evidence,
                            start=selected[0]["start"], end=end, context=context,
                            context_sha256=digest(context.encode())))
    return batches


def merge_batches(entries, results, model, original, *, mode, document_refs=None, selected_refs=None):
    if len(entries) != len(results):
        raise ExtractionError("missing_batch_result")
    expected = [ref for entry in entries for ref in entry["refs"]]
    allowed = document_refs if document_refs is not None else [str(n) for n in range(1, 91)]
    if (len(expected) != len(set(expected)) or (mode == "document" and expected != allowed)
            or (selected_refs is not None and expected != selected_refs)):
        raise ExtractionError("invalid_document_batch_manifest")
    sets = []
    for entry, raw in zip(entries, results, strict=True):
        item = validate_schedule(raw, model, entry["context"], expected_refs=entry["refs"],
                                 allowed_refs=set(allowed), evidence=entry["evidence"])
        sets.extend(item.hardware_sets)
    combined = json_bytes(model(hardware_sets=sets).model_dump(mode="json"))
    if [item.hardware_set_ref for item in validate_shape(combined, model).hardware_sets] != expected:
        raise ExtractionError("merged_set_order_mismatch")
    if mode == "document":
        full_evidence = {ref: item for entry in entries for ref, item in entry["evidence"].items()}
        validate_schedule(combined, model, original, expected_refs=expected, evidence=full_evidence)
    return combined
