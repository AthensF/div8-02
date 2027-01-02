"""Read the V1 run contract and assemble one page-marked schedule context."""

import hashlib
import json
import re

from ingestion.arrival import ROOT, conversion_id_valid

from .schemas.v1 import HardwareSchedule

PILOT_DOCUMENT = "bridgeport"
PROMPT_FILES = {
    "1.0.0": ROOT / "eval_set/prompts/v1.0_hardware_set_prompt.md",
    "1.1.0": ROOT / "eval_set/prompts/v1.1_hardware_set_prompt.md",
    "1.2.0": ROOT / "eval_set/prompts/v1.2_hardware_set_prompt.md",
    "1.3.0": ROOT / "eval_set/prompts/v1.3_hardware_set_prompt.md",
    "1.4.0": ROOT / "eval_set/prompts/v1.4_hardware_set_prompt.md",
}
SCHEMAS = {"1.0.0": HardwareSchedule}
DEFAULT_VERSION = "1.0.0"
PILOT_PAGES = tuple(range(3, 50))
PAGE_MARKER = re.compile(r"^<!-- PDF page ([1-9][0-9]*) -->$", re.MULTILINE)
SET_HEADING = re.compile(r"\bHeading[ \t]+#[ \t]*([0-9]+)\b", re.IGNORECASE)
CONTEXT_SLOT = "{{ schedule_markdown }}"


class ExtractionError(Exception):
    """A sanitized failure code suitable for logs and the registry."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def schema_bytes(schema):
    return json_bytes(schema.model_json_schema())


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode()


def parse_run_conf(conf):
    if not isinstance(conf, dict) or conf.keys() - {"markdown_conversion_id", "prompt_version", "schema_version"}:
        raise ExtractionError("invalid_run_config")
    conversion_id = conf.get("markdown_conversion_id")
    if not conversion_id_valid(conversion_id):
        raise ExtractionError("invalid_markdown_conversion_id")
    prompt_version = conf.get("prompt_version", DEFAULT_VERSION)
    schema_version = conf.get("schema_version", DEFAULT_VERSION)
    if not isinstance(prompt_version, str) or prompt_version not in PROMPT_FILES:
        raise ExtractionError("unknown_prompt_version")
    if not isinstance(schema_version, str) or schema_version not in SCHEMAS:
        raise ExtractionError("unknown_schema_version")
    return {
        "markdown_conversion_id": conversion_id,
        "prompt_version": prompt_version,
        "schema_version": schema_version,
    }


def marked_pages(markdown):
    markers = list(PAGE_MARKER.finditer(markdown))
    if not markers or markers[0].start() != 0:
        raise ExtractionError("invalid_markdown_page_markers")
    pages = {}
    for index, marker in enumerate(markers):
        page = int(marker[1])
        if page in pages:
            raise ExtractionError("duplicate_markdown_page")
        end = markers[index + 1].start() if index + 1 < len(markers) else len(markdown)
        pages[page] = markdown[marker.end():end]
    return pages


def assemble_bridgeport(markdown, page_count):
    if page_count != 49 or tuple(marked_pages(markdown)) != tuple(range(1, page_count + 1)):
        raise ExtractionError("unexpected_bridgeport_page_sequence")
    start = next(marker.start() for marker in PAGE_MARKER.finditer(markdown) if marker[1] == "3")
    context = markdown[start:]
    if any(not text.strip() for text in marked_pages(context).values()):
        raise ExtractionError("empty_schedule_page")
    return context


def render_prompt(template, context):
    if template.count(CONTEXT_SLOT) != 1:
        raise ExtractionError("invalid_prompt_template")
    return template.replace(CONTEXT_SLOT, context, 1)
