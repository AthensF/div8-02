"""Project a validated extraction snapshot onto four relational tables."""

import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal, localcontext

from eval_run.inputs import Input

TRANSFORM_VERSION = "1.1.0"
IDENTITY_STATUSES = ("model_backed", "schedule_provisional", "unresolved")
SCOPE_COLUMNS = ("project_id", "document_ref", "document_revision", "snapshot_id", "extraction_run_id")
SOURCE_COLUMNS = (*SCOPE_COLUMNS, "source_json_path", "source_page_numbers", "source_raw_text")
SET_FIELDS = (
    "hardware_set_ref", "hardware_set_label", "description", "fire_rating_raw",
    "quantity_basis", "operational_description", "notes",
)
OPENING_FIELDS = ("description", "opening_type", "handing", "door_material", "frame_material", "notes")
DIMENSION_FIELDS = ("width", "leaf_widths", "height", "thickness", "unit", "raw_text")
VARIANT_FIELDS = ("manufacturer", "product_code", "finish", "size", "product_specification")
LINE_FIELDS = (
    "hardware_set_ref", "quantity", "quantity_unit", "component_description",
    *VARIANT_FIELDS, "provided_by", "notes",
)
TABLE_COLUMNS = {
    "hardware_sets": ("hardware_set_id", *SET_FIELDS, *SOURCE_COLUMNS),
    "openings": (
        "opening_id", "hardware_set_id", "record_kind", "opening_tag", "item_ref",
        "group_type", "range_raw", "group_quantity", *OPENING_FIELDS,
        *(f"dimension_{name}" for name in DIMENSION_FIELDS), *SOURCE_COLUMNS,
    ),
    "component_lines": (
        "component_line_id", "hardware_set_id", "component_id", "line_ordinal",
        *LINE_FIELDS, "quantity_basis", *SOURCE_COLUMNS,
    ),
    "components": ("component_id", "identity_status", *VARIANT_FIELDS, "quantity"),
}


def _id(prefix, *parts):
    encoded = json.dumps((prefix, "v1", *parts), separators=(",", ":"), ensure_ascii=True)
    return f"{prefix}_{hashlib.sha256(encoded.encode('ascii')).hexdigest()}"


@dataclass(frozen=True)
class Scope:
    project_id: str
    document_ref: str
    document_revision: str | None = None
    extraction_run_id: str | None = None

    def columns(self, input_sha256):
        required = {"project_id": self.project_id, "document_ref": self.document_ref}
        optional = {"document_revision": self.document_revision, "extraction_run_id": self.extraction_run_id}
        for name, value in (required | {k: v for k, v in optional.items() if v is not None}).items():
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-blank string")
        return {
            **required,
            **optional,
            "snapshot_id": _id("snap", *required.values(), *optional.values(), input_sha256),
        }


@dataclass
class Transformation:
    input_path: str
    input_sha256: str
    scope: dict
    tables: dict
    reconciliation: dict


def validate_extraction(extraction: Input):
    catalog = extraction.catalog
    if extraction.schema_valid:
        parents = {}
        for opening in catalog.entities["opening"]:
            prior_parent = parents.setdefault(opening.key, opening.parent_ref)
            if len(set(opening.fields["hardware_set_refs"])) > 1 or prior_parent != opening.parent_ref:
                raise ValueError(
                    f"{opening.path}: opening {opening.key!r} belongs to multiple hardware sets; "
                    "use an opening_hardware_sets junction table instead of the four-table export"
                )
    if catalog.issues:
        issue = catalog.issues[0]
        raise ValueError(f"{extraction.path} {issue['json_path'] or '/'}: {issue['message']}")
    if not (catalog.available and extraction.schema_valid and extraction.sha256):
        raise ValueError(f"{extraction.path}: a valid extraction snapshot is required")


def _select(fields, names):
    return {name: fields.get(name) for name in names}


def _evidence(entity, scope):
    source = entity.fields["source"]
    return {
        **scope,
        "source_json_path": entity.path,
        "source_page_numbers": list(source["page_numbers"]),
        "source_raw_text": source["raw_text"],
    }


def _opening_attributes(entity):
    raw = entity.fields
    dimensions = raw["dimensions"] or {}
    return {
        "record_kind": "TAGGED" if entity.kind == "opening" else "GROUP",
        **_select(raw, ("opening_tag", "item_ref", "group_type", "range_raw")),
        "group_quantity": raw.get("quantity"),
        **_select(raw, OPENING_FIELDS),
        **{f"dimension_{name}": dimensions.get(name) for name in DIMENSION_FIELDS},
    }


def _clean(text):
    return (text.strip() or None) if text is not None else None


def resolve_component(line):
    variant = {name: _clean(line[name]) for name in VARIANT_FIELDS}
    if not variant["product_code"] or not variant["product_specification"]:
        status = "unresolved"
        key = (line["component_line_id"],)
    elif variant["manufacturer"]:
        status = "model_backed"
        key = tuple(variant.values())
    else:
        status = "schedule_provisional"
        key = (line["snapshot_id"], _clean(line["component_description"]), *variant.values())
    return {"component_id": _id("cmp", status, *key), "identity_status": status, **variant}


def transform(extraction: Input, context: Scope) -> Transformation:
    """Keep every schedule line and group; resolve component IDs downstream."""
    validate_extraction(extraction)
    scope = context.columns(extraction.sha256)
    entities = extraction.catalog.entities
    tables = {name: [] for name in TABLE_COLUMNS}
    set_ids = {}
    for entity in entities["hardware_set"]:
        set_id = _id("hs", scope["snapshot_id"], entity.key)
        set_ids[entity] = set_id
        tables["hardware_sets"].append({
            "hardware_set_id": set_id, **_select(entity.fields, SET_FIELDS), **_evidence(entity, scope),
        })

    for entity in (*entities["opening"], *entities["opening_group"]):
        attributes = _opening_attributes(entity)
        if attributes["dimension_leaf_widths"] is not None:
            attributes["dimension_leaf_widths"] = list(attributes["dimension_leaf_widths"])
        tables["openings"].append({
            "opening_id": _id("op", scope["snapshot_id"], attributes["record_kind"], entity.key),
            "hardware_set_id": set_ids[entity.parent],
            **attributes,
            **_evidence(entity, scope),
        })

    components = {}
    contributions = defaultdict(list)
    for entity in entities["component_line"]:
        set_id, ordinal = set_ids[entity.parent], entity.location[-1] + 1
        line = {
            "component_line_id": _id("line", set_id, ordinal),
            "hardware_set_id": set_id,
            "line_ordinal": ordinal,
            **_select(entity.fields, LINE_FIELDS),
            "quantity_basis": entity.parent.fields["quantity_basis"],
            **_evidence(entity, scope),
        }
        component = resolve_component(line)
        line["component_id"] = component["component_id"]
        components.setdefault(line["component_id"], component)
        contributions[line["component_id"]].append(
            (line["quantity"], line["quantity_unit"], line["quantity_basis"])
        )
        tables["component_lines"].append(line)
    tables["components"] = [
        {**component, "quantity": _component_quantity(contributions[component_id])[0]}
        for component_id, component in components.items()
    ]

    reconciliation = reconcile(extraction, tables, scope)
    return Transformation(extraction.path, extraction.sha256, scope, tables, reconciliation)


def _check_fields(row, expected, path):
    for name, value in expected.items():
        if row[name] != value:
            raise ValueError(f"{path}: {name} differs from its expected value")


def _indexed_rows(tables):
    indexes = {}
    for name, columns in TABLE_COLUMNS.items():
        key = columns[0]
        index = {}
        for row in tables[name]:
            if row.keys() != set(columns):
                raise ValueError(f"{name}: row does not conform to the export columns")
            if not isinstance(row[key], str) or not row[key].strip() or row[key] in index:
                raise ValueError(f"{name}: missing or duplicate {key}")
            index[row[key]] = row
        indexes[name] = index
    return indexes


def _total(values):
    numbers = [Decimal(str(value)) for value in values if value is not None]
    if not numbers:
        return None
    with localcontext() as context:
        context.prec = max(number.adjusted() for number in numbers) - min(
            number.as_tuple().exponent for number in numbers
        ) + len(str(len(numbers))) + 1
        return sum(numbers, Decimal(0))


def _component_quantity(contributions):
    stated = [(quantity, _clean(unit), basis)
              for quantity, unit, basis in contributions if quantity is not None]
    units = {unit for _, unit, _ in stated if unit is not None}
    bases = {basis for _, _, basis in stated}
    conflicts = []
    if len(units) > 1:
        conflicts.append("Conflicting explicit units")
    if "PER_OPENING" in bases and len(bases) > 1:
        conflicts.append("Per-opening quantities mixed with per-set or unstated basis")
    return (
        None if conflicts else _total(quantity for quantity, _, _ in stated),
        conflicts,
        bases == {"PER_OPENING"},
    )


def reconcile(extraction: Input, tables, scope):
    """Verify keys, parentage, source coverage, and documented quantity semantics."""
    indexes = _indexed_rows(tables)
    entities = extraction.catalog.entities
    group_inputs, group_outputs = defaultdict(list), defaultdict(list)
    quantity_inputs, quantity_outputs = defaultdict(list), defaultdict(list)
    contributions = defaultdict(list)
    usage = defaultdict(set)
    excluded_quantities = 0
    for name, kinds in {
        "hardware_sets": ("hardware_set",),
        "openings": ("opening", "opening_group"),
        "component_lines": ("component_line",),
    }.items():
        originals = {entity.path: entity for kind in kinds for entity in entities[kind]}
        paths = {row["source_json_path"] for row in tables[name]}
        if paths != originals.keys() or len(paths) != len(tables[name]):
            raise ValueError(f"{name}: missing, unexpected, or duplicate source paths")
        for row in tables[name]:
            path = row["source_json_path"]
            entity = originals[path]
            raw = entity.fields
            _check_fields(row, _evidence(entity, scope), path)
            if name == "hardware_sets":
                _check_fields(row, _select(raw, SET_FIELDS), path)
                continue

            parent = indexes["hardware_sets"].get(row["hardware_set_id"])
            if parent is None or parent["source_json_path"] != entity.parent.path:
                raise ValueError(f"{path}: invalid hardware_set_id")
            if name == "openings":
                _check_fields(row, _opening_attributes(entity), path)
                if entity.kind == "opening_group":
                    group_inputs[raw["group_type"]].append(raw["quantity"])
                    group_outputs[row["group_type"]].append(row["group_quantity"])
                continue

            _check_fields(row, _select(raw, LINE_FIELDS), path)
            _check_fields(row, {
                "quantity_basis": entity.parent.fields["quantity_basis"],
                "line_ordinal": entity.location[-1] + 1,
            }, path)
            component = indexes["components"].get(row["component_id"])
            identity = resolve_component(row)
            if component is None or any(component[name] != value for name, value in identity.items()):
                raise ValueError(f"{path}: invalid component_id or component identity")
            contributions[row["component_id"]].append(
                (raw["quantity"], raw["quantity_unit"], entity.parent.fields["quantity_basis"])
            )
            usage[row["component_id"]].add(row["hardware_set_id"])
            if row["quantity"] is not None and row["quantity_basis"] and _clean(row["quantity_unit"]):
                bucket = (row["component_id"], row["quantity_basis"], row["quantity_unit"])
                quantity_inputs[bucket].append(raw["quantity"])
                quantity_outputs[bucket].append(row["quantity"])
            else:
                excluded_quantities += 1
    if usage.keys() != indexes["components"].keys():
        raise ValueError("components: unreferenced component rows")

    quantity_conflicts, per_opening_sums = [], []
    summed_components = 0
    for component_id, component in indexes["components"].items():
        quantity, conflicts, per_opening = _component_quantity(contributions[component_id])
        _check_fields(component, {"quantity": quantity}, component_id)
        if conflicts:
            quantity_conflicts.append((component_id, "; ".join(conflicts)))
        if quantity is not None:
            summed_components += 1
            if per_opening:
                per_opening_sums.append(component_id)

    component_statuses = Counter(row["identity_status"] for row in tables["components"])
    line_statuses = Counter(indexes["components"][row["component_id"]]["identity_status"]
                            for row in tables["component_lines"])
    opening_statuses = Counter(row["record_kind"] for row in tables["openings"])
    return {
        "counts": {
            "hardware_sets": (len(entities["hardware_set"]), len(tables["hardware_sets"])),
            "tagged_openings": (len(entities["opening"]), opening_statuses["TAGGED"]),
            "opening_groups": (len(entities["opening_group"]), opening_statuses["GROUP"]),
            "opening_references": (
                sum(len(entity.fields["hardware_set_refs"]) for entity in entities["opening"]),
                opening_statuses["TAGGED"],
            ),
            "component_lines": (len(entities["component_line"]), len(tables["component_lines"])),
        },
        "group_quantities": [
            (kind, len(values), sum(value is not None for value in values),
             _total(values), _total(group_outputs[kind]))
            for kind, values in sorted(group_inputs.items())
        ],
        "comparable_quantities": [
            (*key, len(values), _total(values), _total(quantity_outputs[key]))
            for key, values in sorted(quantity_inputs.items())
        ],
        "excluded_quantities": excluded_quantities,
        "summed_components": summed_components,
        "component_quantity_conflicts": quantity_conflicts,
        "per_opening_component_sums": per_opening_sums,
        "component_statuses": component_statuses,
        "line_statuses": line_statuses,
        "recurring_components": sum(len(sets) > 1 for sets in usage.values()),
    }
