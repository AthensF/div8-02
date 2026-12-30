"""Deterministic hardware-set slices and ordered, non-generative merge."""

import re

from ingestion.arrival import conversion_id_valid

from .context import (
    DEFAULT_VERSION, PAGE_MARKER, PROMPT_FILES, SCHEMAS, SET_HEADING,
    ExtractionError, digest, json_bytes, marked_pages,
)
from .validation import QUANTIFIED_ROW, source_coverage, validate_schedule, validate_shape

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


def merge_batches(entries, results, model, original, *, mode):
    if len(entries) != len(results):
        raise ExtractionError("missing_batch_result")
    expected = [ref for entry in entries for ref in entry["refs"]]
    if len(expected) != len(set(expected)) or (mode == "document" and expected != [str(n) for n in range(1, 91)]):
        raise ExtractionError("invalid_document_batch_manifest")
    sets = []
    for entry, raw in zip(entries, results, strict=True):
        item = validate_schedule(raw, model, entry["context"], expected_refs=entry["refs"],
                                 allowed_refs=set(str(n) for n in range(1, 91)), evidence=entry["evidence"])
        sets.extend(item.hardware_sets)
    combined = json_bytes(model(hardware_sets=sets).model_dump(mode="json"))
    if [item.hardware_set_ref for item in validate_shape(combined, model).hardware_sets] != expected:
        raise ExtractionError("merged_set_order_mismatch")
    if mode == "document":
        full_evidence = {ref: item for entry in entries for ref, item in entry["evidence"].items()}
        validate_schedule(combined, model, original, expected_refs=expected, evidence=full_evidence)
    return combined
