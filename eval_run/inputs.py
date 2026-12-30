"""Read and validate inputs while retaining records at their original JSON paths."""

import hashlib
import json
import math
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from .schemas import CHILD_COLLECTIONS, ENTITY_MODELS, HardwareSchedule

ID_FIELDS = {"hardware_set": "hardware_set_ref", "opening": "opening_tag", "opening_group": "item_ref"}


def pointer(location):
    return "".join("/" + str(part).replace("~", "~0").replace("/", "~1") for part in location)


def identifier(value):
    return value if isinstance(value, str) and value.strip() else None


def _object_without_duplicates(pairs):
    record = {}
    for key, value in pairs:
        if key in record:
            raise ValueError(f"duplicate object key {key!r}")
        record[key] = value
    return record


def _reject_nonfinite(token):
    raise ValueError(f"unsupported non-finite number {token!r}")


def _finite_float(token):
    number = float(token)
    return number if math.isfinite(number) else _reject_nonfinite(token)


def load_json(data):
    return json.loads(
        data,
        object_pairs_hook=_object_without_duplicates,
        parse_constant=_reject_nonfinite,
        parse_float=_finite_float,
    )


@dataclass(eq=False)
class Entity:
    kind: str
    location: tuple
    raw: object
    parent: "Entity | None" = None

    @property
    def fields(self):
        return self.raw if isinstance(self.raw, dict) else {}

    @property
    def key(self):
        return identifier(self.fields.get(ID_FIELDS.get(self.kind)))

    @property
    def path(self):
        return pointer(self.location)

    @property
    def entity_id(self):
        return self.path if self.kind == "component_line" else self.key

    @property
    def parent_ref(self):
        return self.parent.key if self.parent is not None else None


def make_issue(code, location, message, severity="error", **details):
    return {
        "severity": severity,
        "code": code,
        "json_path": pointer(location),
        "message": message,
        **details,
    }


@dataclass
class Catalog:
    entities: dict[str, list[Entity]] = field(
        default_factory=lambda: {kind: [] for kind in ENTITY_MODELS}
    )
    issues: list[dict] = field(default_factory=list)
    invalid_fields: set[tuple] = field(default_factory=set)
    invalid_ancestors: set[tuple] = field(default_factory=set)
    available: bool = True

    def field_invalid(self, entity, field_path):
        location = entity.location + tuple(field_path.split("."))
        if location in self.invalid_ancestors:
            return True
        return any(location[:end] in self.invalid_fields for end in range(len(entity.location), len(location) + 1))

    def add_issue(self, code, location, message, severity="error", **details):
        self.issues.append(make_issue(code, location, message, severity, **details))


@dataclass
class Input:
    path: str
    sha256: str | None
    json_valid: bool
    schema_valid: bool
    catalog: Catalog

    def summary(self):
        errors = sum(issue["severity"] == "error" for issue in self.catalog.issues)
        return {
            "path": self.path,
            "sha256": self.sha256,
            "json_valid": self.json_valid,
            "pydantic_valid": self.schema_valid if self.json_valid else None,
            "contract_valid": errors == 0,
            "error_count": errors,
            "warning_count": len(self.catalog.issues) - errors,
            "issues": self.catalog.issues,
        }


def validate_schema(document, catalog):
    """Capture contract errors without replacing or coercing input values."""
    try:
        HardwareSchedule.model_validate(document)
    except ValidationError as error:
        for item in error.errors(include_url=False, include_context=False, include_input=False):
            location = tuple(item["loc"])
            error_type = item["type"]
            catalog.add_issue("schema_" + error_type, location, item["msg"])
            if error_type not in {"missing", "extra_forbidden"}:
                catalog.invalid_fields.add(location)
                catalog.invalid_ancestors.update(location[:end] for end in range(1, len(location)))
        return False
    return True


def _check_pages(catalog, entity, pdf_page_count):
    source = entity.fields.get("source")
    if not isinstance(source, dict) or not isinstance(source.get("page_numbers"), list):
        return
    pages = [page for page in source["page_numbers"] if type(page) is int and page > 0]
    where = entity.location + ("source", "page_numbers")
    if len(pages) != len(set(pages)):
        catalog.add_issue("duplicate_source_pages", where, "Source page references must be unique.")
    if pdf_page_count is not None:
        outside = sorted({page for page in pages if page > pdf_page_count})
        if outside:
            catalog.add_issue("page_out_of_bounds", where, "Source pages exceed the physical PDF page count.", pages=outside)
    if entity.parent is None:
        return
    parent_source = entity.parent.fields.get("source")
    if isinstance(parent_source, dict) and isinstance(parent_source.get("page_numbers"), list):
        parent_pages = {page for page in parent_source["page_numbers"] if type(page) is int and page > 0}
        outside = sorted(set(pages) - parent_pages)
        if outside:
            catalog.add_issue(
                "child_pages_outside_parent", where,
                "Child evidence cites pages absent from its enclosing set.",
                pages=outside, parent_path=entity.parent.path,
            )


def _check_relationships(catalog, pdf_page_count):
    by_id = {}
    for kind, field_name in ID_FIELDS.items():
        index = defaultdict(list)
        for entity in catalog.entities[kind]:
            if entity.key is not None:
                index[entity.key].append(entity)
        by_id[kind] = index
        for key, entities in index.items():
            if len(entities) > 1:
                paths = [entity.path for entity in entities]
                for entity in entities:
                    catalog.add_issue(
                        "duplicate_" + field_name, entity.location + (field_name,),
                        f"{field_name} {key!r} appears on {len(paths)} records.",
                        "warning",
                        related_paths=paths,
                    )
    set_refs = by_id["hardware_set"]
    for entities in catalog.entities.values():
        for entity in entities:
            _check_pages(catalog, entity, pdf_page_count)
    for entity in catalog.entities["opening"]:
        refs = entity.fields.get("hardware_set_refs")
        if not isinstance(refs, list):
            continue
        valid_refs = [ref for ref in refs if identifier(ref) is not None]
        where = entity.location + ("hardware_set_refs",)
        if entity.parent_ref is not None and entity.parent_ref not in valid_refs:
            catalog.add_issue("opening_parent_missing", where, "Opening references omit its enclosing hardware set.")
        if dangling := sorted(set(valid_refs) - set_refs.keys()):
            catalog.add_issue("dangling_opening_references", where, "Opening references unknown hardware sets.", references=dangling)
        if len(valid_refs) != len(set(valid_refs)):
            catalog.add_issue("duplicate_opening_references", where, "Opening repeats a hardware set reference.", "warning")
    for entity in catalog.entities["component_line"]:
        ref = identifier(entity.fields.get("hardware_set_ref"))
        if ref is not None and entity.parent_ref is not None and ref != entity.parent_ref:
            catalog.add_issue(
                "component_parent_mismatch", entity.location + ("hardware_set_ref",),
                "Component reference differs from its enclosing hardware set.",
                declared_ref=ref, enclosing_ref=entity.parent_ref,
            )


def normalize_entities(document, catalog, pdf_page_count=None):
    """Project the nested schedule to a reusable, lossless entity inventory."""
    sets = document.get("hardware_sets") if isinstance(document, dict) else None
    if not isinstance(sets, list):
        catalog.available = False
        return
    for index, raw_set in enumerate(sets):
        parent = Entity("hardware_set", ("hardware_sets", index), raw_set)
        catalog.entities[parent.kind].append(parent)
        for collection, kind in CHILD_COLLECTIONS.items():
            children = parent.fields.get(collection)
            if isinstance(children, list):
                catalog.entities[kind].extend(
                    Entity(kind, parent.location + (collection, i), raw, parent)
                    for i, raw in enumerate(children)
                )
    _check_relationships(catalog, pdf_page_count)


def build_catalog(document, pdf_page_count=None):
    catalog = Catalog()
    valid = validate_schema(document, catalog)
    normalize_entities(document, catalog, pdf_page_count)
    return catalog, valid


def load_input(path, pdf_page_count=None):
    path = Path(path)
    catalog = Catalog(available=False)
    digest = None
    try:
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        document = load_json(data)
    except OSError as error:
        catalog.add_issue("input_read", (), str(error))
        return Input(str(path), digest, False, False, catalog)
    except (ValueError, RecursionError) as error:
        catalog.add_issue("json_invalid", (), str(error))
        return Input(str(path), digest, False, False, catalog)
    catalog, valid = build_catalog(document, pdf_page_count)
    return Input(str(path), digest, True, valid, catalog)
