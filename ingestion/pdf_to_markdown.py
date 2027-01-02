"""Render a PDF into full Markdown and page JSONL."""

import argparse
import hashlib
import json
import os
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from .arrival import WORK, require_pdf, validate_event

DOCUMENT = "document"
MARKDOWN = f"{DOCUMENT}.md"
PAGES = f"{DOCUMENT}.pages.jsonl"
RENDERER = "pymupdf4llm"
OPTIONS = {"page_chunks": True, "use_ocr": False, "show_progress": False}


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def conversion_fingerprint(metadata, markdown):
    fingerprint = json.dumps([metadata, OPTIONS, _sha(markdown)], sort_keys=True)
    return _sha(fingerprint.encode("utf-8"))


def artifacts(filename, pdf_sha, renderer_version, page_count, chunks):
    pages = [(chunk["metadata"]["page_number"], chunk["text"]) for chunk in chunks]
    if not page_count or [number for number, _ in pages] != list(range(1, page_count + 1)):
        raise ValueError("Converter did not return exactly one chunk per physical page in order")
    metadata = {
        "project_id": f"pdf_{pdf_sha}",
        "document_id": f"pdf_{pdf_sha}",
        "source_pdf_filename": filename,
        "source_pdf_sha256": pdf_sha,
        "renderer": RENDERER,
        "renderer_version": renderer_version,
        "pdf_page_count": page_count,
    }
    md = "".join(f"<!-- PDF page {number} -->\n\n{text}\n\n" for number, text in pages)
    conversion_id = conversion_fingerprint(metadata, md.encode("utf-8"))
    records = [
        {**metadata, "conversion_id": conversion_id, "page_id": f"{conversion_id}:{number}",
         "pdf_page_number": number, "markdown": text}
        for number, text in pages
    ]
    jsonl = "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records)
    return conversion_id, {MARKDOWN: md.encode("utf-8"), PAGES: jsonl.encode("utf-8")}


def convert(pdf, output):
    import pymupdf

    data = require_pdf(pdf).read_bytes()
    with pymupdf.open(stream=data, filetype="pdf") as document:
        chunks = document.to_markdown(**OPTIONS)
        conversion_id, files = artifacts(pdf.name, _sha(data), version("pymupdf4llm"),
                                         document.page_count, chunks)

    for chunk in chunks:
        if not chunk["text"].strip():
            print(f"Warning: PDF page {chunk['metadata']['page_number']} has empty Markdown", file=sys.stderr)
    output.mkdir(parents=True, exist_ok=True)
    destination = output / conversion_id
    if destination.exists():
        if any((destination / name).read_bytes() != content for name, content in files.items()):
            raise ValueError("Existing conversion artifacts differ; refusing to overwrite")
    else:
        with TemporaryDirectory(dir=output) as temp:
            pending = Path(temp) / "conversion"
            pending.mkdir()
            for name, content in files.items():
                (pending / name).write_bytes(content)
            pending.rename(destination)
    return conversion_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, nargs="?")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--arrival", action="store_true", help="Read PDF_ARRIVAL JSON from the environment")
    args = parser.parse_args()
    try:
        if args.arrival:
            if args.pdf or args.output:
                parser.error("--arrival cannot be combined with explicit paths")
            event_id, pdf = validate_event(json.loads(os.environ.get("PDF_ARRIVAL", "null")))
            output = WORK / event_id
        else:
            if not args.pdf or not args.output:
                parser.error("provide a PDF and --output, or use --arrival")
            pdf, output = args.pdf, args.output
        conversion_id = convert(pdf, output)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"Conversion failed: {error}\n")
    print(conversion_id)


if __name__ == "__main__":
    main()
