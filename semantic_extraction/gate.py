"""Structural gate shared by the landing DAG and checkpointed batch runs."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from ingestion.arrival import WORK, conversion_id_valid, validate_event
from ingestion.pdf_to_markdown import MARKDOWN, PAGES, conversion_fingerprint

from .batching import DOCUMENT_BATCH_SIZE, discovered_batches
from .context import ExtractionError, digest, json_bytes
from .discovery import VERSION, discover, inspect_pdf
from .markdown_cleanup import CLEANUP_VERSION, cleanup_pdf
from .markdown_integrity import MIN_WORDS_VERTICAL, RULES_VERSION


def gate_path(conversion):
    if not conversion_id_valid(conversion):
        raise ExtractionError("invalid_markdown_conversion_id")
    return WORK.parent / "integrity" / conversion / f"{VERSION}-{RULES_VERSION}-{CLEANUP_VERSION}-v{MIN_WORDS_VERTICAL}"


def write_report(output, pdf, report, original, derived):
    audit = report["integrity"]
    raw = original.encode()
    repairs = sum(edit["rule"] != "component_header" for edit in audit["edits"])
    headers = sum("annotation" in edit for edit in audit["edits"])
    rows = [f"# Schedule discovery: {report['status']}", "",
            f"{len(report['sets'])} sets, {repairs} repairs, {headers} generated headers, "
            f"{len(report['issues'])} unresolved.",
            "", f"[Source PDF]({pdf.resolve().as_uri()}) | [Original](original.md) | "
            "[Derived](derived.md) | [Audit](discovery.json)", "",
            "| Finding | Physical page | Original | Derived |", "|---|---|---|---|"]
    delta = 0
    for edit in audit["edits"]:
        line = raw.count(b"\n", 0, edit["start"]) + 1
        page = edit["page"]
        target = line + delta
        if "annotation" in edit:
            target += edit["after"].splitlines().index(edit["annotation"]["header"])
            finding = f"Generated header: set {edit['annotation']['ref']}"
            if edit["rule"] == "native_table":
                finding += " (native recovery)"
            elif edit["rule"] == "embedded_opening":
                finding += " (restored opening)"
        else:
            target += edit["after"].splitlines().index(edit["native_lines"][0])
            finding = "Native table" if edit["rule"] == "native_table" else edit["native_lines"][0]
        rows.append(f"| {finding} | [p. {page}](source.pdf#page={page}) "
                    f"| [L{line}](original.md#L{line}) | [L{target}](derived.md#L{target}) |")
        delta += edit["after"].count("\n") - edit["before"].count("\n")
    for issue in report["issues"]:
        page = issue.get("page")
        if not page and issue.get("ref"):
            page = next((s["heading_page"] for s in report["sets"] if s["ref"] == issue["ref"]), None)
        link = f"[p. {page}]({pdf.resolve().as_uri()}#page={page})" if page else "-"
        offset = issue.get("offset")
        if page and offset is None:
            offset = derived.encode().find(f"<!-- PDF page {page} -->".encode())
        line = derived.encode().count(b"\n", 0, offset) + 1 if offset is not None else None
        target = f"[L{line}](derived.md#L{line})" if line else "-"
        source_line = raw.count(b"\n", 0, raw.find(f"<!-- PDF page {page} -->".encode())) + 1 if page else None
        source = f"[L{source_line}](original.md#L{source_line})" if source_line else "-"
        rows.append(f"| {issue['code']} {issue.get('ref', '')} | {link} | {source} | {target} |")
    if audit.get("tables"):
        rows.extend(["", "## Native tables", "", "| Set | Page | Decision | Reason | Rows |",
                     "|---|---|---|---|---|"])
        for table in audit["tables"]:
            page = table["page"]
            rows.append(f"| {table['ref']} | [p. {page}](source.pdf#page={page}) | {table['decision']} "
                        f"| {table.get('reason', '-')} | {table.get('native_rows', '-')} |")
    extraction = derived
    extraction_report = report
    presentation = {"rules_version": CLEANUP_VERSION, "occurrences": [], "page_edits": [],
                    "discrepancies": [], "input_sha256": digest(derived.encode()),
                    "output_sha256": digest(derived.encode()),
                    "counts": {"native": 0, "markdown_before": 0, "markdown_after": 0, "removed": 0}}
    if report["status"] == "READY":
        extraction, presentation = cleanup_pdf(pdf, derived)
        extraction_report = discover(extraction, report["pdf_page_count"])
        if [(item["heading_page"], item["ref"]) for item in extraction_report["sets"]] != [
                (item["heading_page"], item["ref"]) for item in report["sets"]]:
            raise ExtractionError("presentation_changed_heading_inventory")
        counts = presentation["counts"]
        rows.extend(["", "## Presentation cleanup", "",
                     f"Removed {counts['removed']} verified private-use glyphs from extraction text. "
                     f"{len(presentation['discrepancies'])} page count warnings; "
                     f"{counts['markdown_after']} glyphs remain.", "",
                     "[Extraction input](extraction-ready.md) | [Cleanup audit](presentation.json) | "
                     "[Extraction discovery](extraction-discovery.json)"])
    batches = []
    if report["status"] == "READY":
        groups = discovered_batches(extraction, extraction_report, DOCUMENT_BATCH_SIZE)
        rows.extend(["", "## Complete-set batches", "", "| Batch | First | Last | Sets |",
                     "|---|---|---|---|"])
        for group in groups:
            refs = group["refs"]
            rows.append(f"| {group['ordinal']} | {refs[0]} | {refs[-1]} | {len(refs)} |")
            batches.append({k: v for k, v in group.items() if k != "context"})
    files = {"source.pdf": pdf.read_bytes(), "original.md": raw, "derived.md": derived.encode(),
             "extraction-ready.md": extraction.encode(), "discovery.json": json_bytes(report),
             "presentation.json": json_bytes(presentation),
             "extraction-discovery.json": json_bytes(extraction_report), "batches.json": json_bytes(batches),
             "review.md": ("\n".join(rows) + "\n").encode()}
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        # A duplicate arrival can have another inbox path, but must reproduce all evidence.
        if any((output / name).read_bytes() != data for name, data in files.items() if name != "review.md"):
            raise ExtractionError("integrity_snapshot_changed")
        return
    with TemporaryDirectory(dir=output.parent) as folder:
        pending = Path(folder) / "snapshot"
        pending.mkdir(mode=0o700)
        for name, data in files.items():
            (pending / name).write_bytes(data)
        pending.rename(output)


def check_arrival(pdf, folder, conversion):
    original = (folder / MARKDOWN).read_bytes()
    pages = [json.loads(line) for line in (folder / PAGES).read_bytes().splitlines()]
    metadata = {k: v for k, v in pages[0].items()
                if k not in {"conversion_id", "page_id", "pdf_page_number", "markdown"}}
    if (conversion_fingerprint(metadata, original) != conversion or len(pages) != metadata["pdf_page_count"]
            or any(row["conversion_id"] != conversion or row["pdf_page_number"] != number
                   or row["page_id"] != f"{conversion}:{number}"
                   or any(row.get(k) != value for k, value in metadata.items())
                   for number, row in enumerate(pages, 1))
            or original != "".join(f"<!-- PDF page {number} -->\n\n{row['markdown']}\n\n"
                                   for number, row in enumerate(pages, 1)).encode()):
        raise ExtractionError("conversion_page_mismatch")
    report, markdown, derived = inspect_pdf(pdf, original.decode())
    if (metadata["source_pdf_sha256"] != report["pdf_sha256"]
            or metadata["document_id"] != f"pdf_{report['pdf_sha256']}"
            or metadata["project_id"] != metadata["document_id"]
            or metadata["pdf_page_count"] != report["pdf_page_count"]
            or metadata["renderer_version"] != report["renderer_version"]):
        raise ExtractionError("conversion_metadata_mismatch")
    report["conversion_id"] = conversion
    output = gate_path(conversion)
    write_report(output, pdf, report, markdown, derived)
    print(f"{report['status']}: {output / 'review.md'}", flush=True)
    return report["status"] == "READY"


def verified_schedule(conversion, metadata, original):
    folder = gate_path(conversion)
    payload = (folder / "discovery.json").read_bytes()
    report = json.loads(payload)
    derived = (folder / "derived.md").read_bytes()
    audit = report["integrity"]
    if not (report["status"] == "READY" and not report["issues"] and report["sets"]
            and report["version"] == VERSION and audit["rules_version"] == RULES_VERSION
            and report["conversion_id"] == conversion and report["pdf_sha256"] == metadata["source_pdf_sha256"]
            and report["pdf_page_count"] == metadata["pdf_page_count"]
            and digest(original) == metadata["source_markdown_sha256"] == audit["input_sha256"]
            and digest(derived) == report["markdown_sha256"] == audit["output_sha256"]):
        raise ExtractionError("unverified_schedule_discovery")
    replay = original
    for edit in reversed(audit["edits"]):
        if original[edit["start"]:edit["end"]] != edit["before"].encode():
            raise ExtractionError("integrity_edit_mismatch")
        replay = replay[:edit["start"]] + edit["after"].encode() + replay[edit["end"]:]
    if replay != derived:
        raise ExtractionError("integrity_replay_mismatch")
    verified = discover(derived.decode(), report["pdf_page_count"])
    if verified["status"] != "READY" or verified["sets"] != report["sets"]:
        raise ExtractionError("discovery_span_mismatch")
    extraction = (folder / "extraction-ready.md").read_bytes()
    presentation_bytes = (folder / "presentation.json").read_bytes()
    presentation = json.loads(presentation_bytes)
    extraction_report = json.loads((folder / "extraction-discovery.json").read_bytes())
    if not (presentation["rules_version"] == CLEANUP_VERSION
            and presentation["input_sha256"] == digest(derived)
            and presentation["output_sha256"] == digest(extraction)):
        raise ExtractionError("unverified_presentation_cleanup")
    source = folder / "source.pdf"
    if digest(source.read_bytes()) != report["pdf_sha256"]:
        raise ExtractionError("integrity_source_pdf_mismatch")
    replay, replay_audit = cleanup_pdf(source, derived.decode())
    if (replay.encode() != extraction or replay_audit["output_sha256"] != presentation["output_sha256"]
            or replay_audit["occurrences"] != presentation["occurrences"]):
        raise ExtractionError("presentation_replay_mismatch")
    verified_extraction = discover(extraction.decode(), report["pdf_page_count"])
    if (verified_extraction["status"] != "READY" or verified_extraction["sets"] != extraction_report["sets"]
            or [(item["heading_page"], item["ref"]) for item in verified_extraction["sets"]] != [
                (item["heading_page"], item["ref"]) for item in report["sets"]]):
        raise ExtractionError("extraction_span_mismatch")
    return extraction, extraction_report, presentation_bytes


def main():
    event_id, pdf = validate_event(json.loads(os.environ["PDF_ARRIVAL"]))
    conversion = os.environ["DIV8_CONVERSION_ID"]
    gate_path(conversion)
    return 0 if check_arrival(pdf, WORK / event_id / conversion, conversion) else 1


if __name__ == "__main__":
    raise SystemExit(main())
