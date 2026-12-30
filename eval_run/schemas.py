"""Pydantic v2 contract for the repository's v1 extraction artifacts."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Identifier = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]
Number = int | float
Page = Annotated[int, Field(gt=0)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Source(Contract):
    page_numbers: Annotated[list[Page], Field(min_length=1)]
    raw_text: Identifier


class Dimensions(Contract):
    width: Number | None
    leaf_widths: list[Number] | None
    height: Number | None
    thickness: Number | None
    unit: str | None
    raw_text: str


class Opening(Contract):
    opening_tag: Identifier
    hardware_set_refs: list[Identifier]
    description: str | None
    opening_type: Literal["SINGLE", "PAIR", "DOUBLE", "OTHER"] | None
    handing: str | None
    dimensions: Dimensions | None
    door_material: str | None
    frame_material: str | None
    notes: str | None
    source: Source


class OpeningGroup(Contract):
    item_ref: Identifier
    quantity: Number | None
    group_type: Identifier
    range_raw: str | None
    description: str | None
    handing: str | None
    dimensions: Dimensions | None
    door_material: str | None
    frame_material: str | None
    source: Source


class ComponentLine(Contract):
    hardware_set_ref: Identifier
    quantity: Number | None
    quantity_unit: str | None
    component_description: str | None
    manufacturer: str | None
    product_code: str | None
    product_specification: str | None
    size: str | None
    finish: str | None
    provided_by: str | None
    notes: str | None
    source: Source


class HardwareSet(Contract):
    hardware_set_ref: Identifier
    hardware_set_label: Identifier
    description: str | None
    fire_rating_raw: str | None
    quantity_basis: Literal["PER_OPENING", "PER_SET"] | None
    operational_description: str | None
    notes: str | None
    source: Source
    openings: list[Opening]
    opening_groups: list[OpeningGroup]
    component_lines: list[ComponentLine]


class HardwareSchedule(Contract):
    hardware_sets: list[HardwareSet]


ENTITY_MODELS = {
    "hardware_set": HardwareSet,
    "opening": Opening,
    "opening_group": OpeningGroup,
    "component_line": ComponentLine,
}
CHILD_COLLECTIONS = {
    "openings": "opening",
    "opening_groups": "opening_group",
    "component_lines": "component_line",
}

# Each JSON attribute contributes one field comparison. Nested objects contribute
# their leaves, and a child's enclosing set contributes a derived relationship field.
FIELD_PATHS = {}
for kind, model in ENTITY_MODELS.items():
    paths = []
    for name in model.model_fields:
        if name in CHILD_COLLECTIONS:
            continue
        nested = {"dimensions": Dimensions, "source": Source}.get(name)
        paths.extend([f"{name}.{field}" for field in nested.model_fields] if nested else [name])
    if kind != "hardware_set":
        paths.append("parent_hardware_set_ref")
    FIELD_PATHS[kind] = tuple(paths)
