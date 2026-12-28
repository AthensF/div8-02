"""Versioned comparison profiles that keep input values available for audit."""

import json
from dataclasses import asdict, dataclass
from decimal import Decimal, localcontext

TEXT_FIELDS = frozenset({
    "description", "component_description", "hardware_set_label", "notes",
    "operational_description", "product_specification", "dimensions.raw_text",
    "source.raw_text",
})
CASE_FIELDS = TEXT_FIELDS - {"product_specification", "dimensions.raw_text", "source.raw_text"}
DIMENSION_FIELDS = frozenset({"width", "leaf_widths", "height", "thickness"})
MM_PER_UNIT = {
    "mm": Decimal("1"),
    "cm": Decimal("10"),
    "m": Decimal("1000"),
    "in": Decimal("25.4"),
    '"': Decimal("25.4"),
    "ft": Decimal("304.8"),
    "'": Decimal("304.8"),
}


def stable_json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def is_number(value):
    return type(value) in (int, float)


def json_number(value):
    return int(value) if value == value.to_integral_value() else float(value)


def dimension_in_mm(value, factor):
    with localcontext() as context:
        number = Decimal(str(value))
        context.prec = max(len(number.as_tuple().digits) + len(factor.as_tuple().digits), 32)
        return format((number * factor).normalize(), "f")


@dataclass(frozen=True)
class Profile:
    collapse_whitespace: bool = True
    numeric_equivalence: bool = True
    unordered_set_refs: bool = True
    casefold_fields: tuple[str, ...] = ()
    convert_dimension_units: bool = False

    def __post_init__(self):
        for name in ("collapse_whitespace", "numeric_equivalence", "unordered_set_refs", "convert_dimension_units"):
            if type(getattr(self, name)) is not bool:
                raise ValueError(f"{name} must be a boolean")
        fields = self.casefold_fields
        if not isinstance(fields, (list, tuple)) or any(
            not isinstance(field, str) or field not in CASE_FIELDS for field in fields
        ):
            raise ValueError(f"casefold_fields may contain {', '.join(sorted(CASE_FIELDS))}")
        object.__setattr__(self, "casefold_fields", tuple(sorted(set(fields))))

    def as_dict(self):
        return asdict(self)

    def unit(self, unit):
        if self.convert_dimension_units and isinstance(unit, str) and unit.strip().lower() in MM_PER_UNIT:
            return "mm"
        return unit

    def normalize(self, field, value, dimension_unit=None):
        if self.convert_dimension_units and field.startswith("dimensions."):
            if field == "dimensions.unit":
                return self.unit(value)
            factor = MM_PER_UNIT.get(dimension_unit.strip().lower()) if isinstance(dimension_unit, str) else None
            if factor is not None and field.removeprefix("dimensions.") in DIMENSION_FIELDS:
                if is_number(value):
                    return dimension_in_mm(value, factor)
                if isinstance(value, list) and all(is_number(leaf) for leaf in value):
                    return [dimension_in_mm(leaf, factor) for leaf in value]

        if isinstance(value, str):
            if self.collapse_whitespace and field in TEXT_FIELDS:
                value = "\n".join(" ".join(line.split()) for line in value.split("\n"))
            if field in self.casefold_fields:
                value = value.casefold()
        elif is_number(value) and self.numeric_equivalence:
            value = json_number(Decimal(str(value)))
        elif isinstance(value, list):
            value = [self.normalize(field, item) for item in value]
            if field == "hardware_set_refs" and self.unordered_set_refs:
                value = sorted(value, key=stable_json)
        return value


STRICT = Profile(collapse_whitespace=False, numeric_equivalence=False, unordered_set_refs=False)
