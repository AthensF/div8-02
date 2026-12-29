"""Contract between the local event producer and Airflow."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INBOX = ROOT / ".div8" / "inbox"
WORK = ROOT / ".div8" / "runs"
DAG_ID = "div8_bridgeport_markdown"


def event_id_valid(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{32}", value) is not None


def conversion_id_valid(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def require_pdf(path):
    if path.suffix.lower() != ".pdf" or not path.is_file():
        raise ValueError("Expected a readable .pdf file")
    with path.open("rb") as stream:
        if b"%PDF-" not in stream.read(1024):
            raise ValueError("File does not have a PDF header")
    return path


def validate_event(event, inbox=INBOX):
    if not isinstance(event, dict) or event.get("type") != "pdf_arrived":
        raise ValueError("Expected a pdf_arrived event")
    event_id, relative_path = event.get("event_id"), event.get("pdf_path")
    if not event_id_valid(event_id):
        raise ValueError("Invalid arrival event ID")
    if not isinstance(relative_path, str):
        raise ValueError("Expected a relative inbox path")
    path = Path(relative_path)
    if len(path.parts) != 2 or path.parts[0] != event_id or path.parts[1] == "..":
        raise ValueError("PDF path must identify a file in this event's directory")
    resolved = (inbox / path).resolve()
    if not resolved.is_relative_to(inbox.resolve() / event_id):
        raise ValueError("PDF path escapes the event inbox")
    return event_id, require_pdf(resolved)
