"""Check the final JSON and source relationships without repairing the output."""

import json
import re
from collections import Counter
from dataclasses import dataclass, field

from pydantic import ValidationError

from .context import SET_HEADING, ExtractionError, json_bytes, marked_pages

QUANTIFIED_ROW = re.compile(r"^[ \t]*\|(?:[ \t]*\|)*[ \t]*[0-9]+(?:\.[0-9]+)?[ \t]*\|[^|]*[A-Za-z][^|]*\|")
TAGGED_OPENING = re.compile(
    r"\b1[ \t]+(?:single door|pair of doors|double door)[ \t]+"
    r"([A-Za-z0-9](?:[A-Za-z0-9._/-]*[A-Za-z0-9])?),",
    re.IGNORECASE,
)
GROUP_ITEM = re.compile(
    r"\bItem[ \t]+#[ \t]*([0-9]+)[| \t]+(?:[2-9]|[1-9][0-9]+)[ \t]+"
    r"(?:single doors|pairs? of doors|double doors|elevations)[ \t]+[0-9]+[ \t]*-[ \t]*[0-9]+",
    re.IGNORECASE,
)


@dataclass
class SetEvidence:
    heading_page: int
    quantified_rows: int = 0
    opening_tags: set[str] = field(default_factory=set)
    group_item_refs: set[str] = field(default_factory=set)


def source_coverage(pages):
    """Find lower bounds in unambiguous Markdown rows; do not extract fields here."""
    sets = {}
    current = None
    for page, text in pages.items():
        # Retain the active set on a continuation page until another heading starts.
        for line in text.splitlines():
            if heading := SET_HEADING.search(line):
                current = sets.setdefault(heading[1], SetEvidence(page))
            if current is not None:
                current.quantified_rows += bool(QUANTIFIED_ROW.match(line))
                current.opening_tags.update(TAGGED_OPENING.findall(line))
                current.group_item_refs.update(GROUP_ITEM.findall(line))
    if not sets:
        raise ExtractionError("no_hardware_set_headings")
    return sets


def structured_schema(canonical_schema, markdown, *, evidence=None):
    """Constrain the provider without changing the canonical schedule contract."""
    schema = json.loads(canonical_schema)
    if evidence is None:
        evidence = source_coverage(marked_pages(markdown))
    schema["properties"]["hardware_sets"].update(minItems=len(evidence), maxItems=len(evidence))
    row_floor = min(item["quantified_rows"] if isinstance(item, dict) else item.quantified_rows
                    for item in evidence.values())
    if row_floor:
        schema["$defs"]["HardwareSet"]["properties"]["component_lines"]["minItems"] = row_floor
    return json_bytes(schema)


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ExtractionError("duplicate_json_key")
        result[key] = value
    return result


def validate_shape(raw_json, model):
    try:
        return model.model_validate(json.loads(raw_json, object_pairs_hook=_unique_keys))
    except ValidationError as error:
        first = error.errors(include_input=False, include_context=False, include_url=False)[0]
        raise ExtractionError(f"pydantic_validation_failed:{first['type']}") from None
    except (UnicodeDecodeError, ValueError):
        raise ExtractionError("invalid_or_incomplete_json") from None


def validate_schedule(raw_json, model, markdown, *, expected_refs=None, allowed_refs=None, evidence=None):
    schedule = validate_shape(raw_json, model)
    pages = marked_pages(markdown)
    source = evidence if evidence is not None else source_coverage(pages)
    if evidence is None:
        evidence = source
    refs = list(source if expected_refs is None else expected_refs)
    if Counter(x.hardware_set_ref for x in schedule.hardware_sets) != Counter(refs):
        raise ExtractionError("hardware_set_coverage_mismatch")
    if expected_refs is not None and [x.hardware_set_ref for x in schedule.hardware_sets] != refs:
        raise ExtractionError("hardware_set_order_mismatch")
    allowed_refs = set(source) if allowed_refs is None else set(allowed_refs)

    uncovered = set()

    def group_ref(value):
        match = re.fullmatch(r"(?:Item[ \t]*#[ \t]*)?([0-9]+)", value, re.IGNORECASE)
        return match[1] if match else value

    def check_source(source, allowed):
        cited = set(source.page_numbers)
        if len(cited) != len(source.page_numbers) or not cited <= allowed:
            raise ExtractionError("invalid_source_page_references")
        if source.page_numbers != sorted(cited):
            raise ExtractionError("source_pages_out_of_order")
        return cited

    for hardware_set in schedule.hardware_sets:
        ref = hardware_set.hardware_set_ref
        item = evidence[ref]
        allowed_pages = set(item["pages"]) if isinstance(item, dict) else set(pages)
        heading_page = item["heading_page"] if isinstance(item, dict) else item.heading_page
        parent_pages = check_source(hardware_set.source, allowed_pages)
        label = hardware_set.hardware_set_label
        label_ok = (label == item["label"] if isinstance(item, dict) and "label" in item
                    else SET_HEADING.findall(label) == [ref])
        if heading_page not in parent_pages or not label_ok:
            raise ExtractionError("set_heading_citation_mismatch")
        if isinstance(item, dict) and not set(item["required_pages"]) <= parent_pages:
            raise ExtractionError("continuation_page_not_cited")
        for opening in hardware_set.openings:
            check_source(opening.source, parent_pages)
            refs = set(opening.hardware_set_refs)
            if ref not in refs or not refs <= allowed_refs or len(refs) != len(opening.hardware_set_refs):
                raise ExtractionError("invalid_opening_set_references")
        for group in hardware_set.opening_groups:
            check_source(group.source, parent_pages)
        for component in hardware_set.component_lines:
            check_source(component.source, parent_pages)
            if component.hardware_set_ref != ref:
                raise ExtractionError("component_set_reference_mismatch")

        rows = item["quantified_rows"] if isinstance(item, dict) else item.quantified_rows
        tags = set(item["opening_tags"]) if isinstance(item, dict) else item.opening_tags
        groups = set(item["group_item_refs"]) if isinstance(item, dict) else item.group_item_refs
        standalone = item.get("standalone", []) if isinstance(item, dict) else []
        if len(hardware_set.component_lines) < rows + len(standalone):
            uncovered.add("component_lines")
        for page, quantity, label, detail in standalone:
            if not any(component.quantity == quantity and page in component.source.page_numbers
                       and label.casefold() in " ".join(filter(None, (
                           component.component_description, component.product_specification,
                           component.source.raw_text,
                       ))).casefold()
                       and (not detail or detail.casefold() in " ".join(filter(None, (
                           component.product_specification, component.source.raw_text,
                       ))).casefold()) for component in hardware_set.component_lines):
                uncovered.add("standalone_components")
        if not tags <= {opening.opening_tag for opening in hardware_set.openings}:
            uncovered.add("openings")
        if not groups <= {group_ref(group.item_ref) for group in hardware_set.opening_groups}:
            uncovered.add("opening_groups")
    if uncovered:
        raise ExtractionError(f"extraction_coverage_mismatch:{','.join(sorted(uncovered))}")
    return schedule
