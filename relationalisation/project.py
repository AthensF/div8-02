"""Reference relational projection: validated document <-> typed contract rows.

This is the independent Python implementation of exactly what the four dbt
candidate models must produce. The audit compares Snowflake candidate rows
against these rows; the offline tests prove row -> document reconstruction
round-trips. Structural operations only: flattening, pointers, ordinals.
"""

import hashlib
import json
from decimal import Decimal

from .contract import load_contract
from .settings import ENTITY_TABLES, RelationalisationError

DIMENSION_FIELDS = ("width", "leaf_widths", "height", "thickness", "unit", "raw_text")


def _dim(dimensions, field):
    if dimensions is None:
        return None
    return dimensions.get(field)


def _number(value):
    """Canonical numeric comparison value: int/Decimal/float -> Decimal via shortest text."""
    if value is None or isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise RelationalisationError("boolean_not_numeric")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    raise RelationalisationError("unsupported_numeric_value")


def normalize_value(value):
    """Typed canonical form used for equality and digests (arrays recursive)."""
    if isinstance(value, list):
        return [normalize_value(item) for item in value]
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        return _number(value)
    return value


def project_document(document, artifact_id, run_id, artifact_sha256):
    """Project a validated document into contract rows for all four entity tables.

    Returns {table_name: [row, ...]} where each row is a dict keyed by the
    contract column names, in contract column order.
    """
    lineage = {"artifact_id": artifact_id, "run_id": run_id, "artifact_sha256": artifact_sha256}
    rows = {name: [] for name in ENTITY_TABLES}

    for set_index, hardware_set in enumerate(document["hardware_sets"]):
        set_path = f"/hardware_sets/{set_index}"
        set_ref = hardware_set["hardware_set_ref"]
        source = hardware_set["source"]
        rows["RAW_HW_SETS"].append(
            {
                **lineage,
                "source_json_path": set_path,
                "set_ordinal": set_index,
                "hardware_set_ref": set_ref,
                "hardware_set_label": hardware_set["hardware_set_label"],
                "description": hardware_set.get("description"),
                "fire_rating_raw": hardware_set.get("fire_rating_raw"),
                "quantity_basis": hardware_set.get("quantity_basis"),
                "operational_description": hardware_set.get("operational_description"),
                "notes": hardware_set.get("notes"),
                "source_page_numbers": list(source["page_numbers"]),
                "source_raw_text": source["raw_text"],
            }
        )
        for opening_index, opening in enumerate(hardware_set.get("openings") or []):
            dim = opening.get("dimensions")
            rows["RAW_OPENINGS"].append(
                {
                    **lineage,
                    "source_json_path": f"{set_path}/openings/{opening_index}",
                    "opening_ordinal": opening_index,
                    "parent_hardware_set_ref": set_ref,
                    "opening_tag": opening["opening_tag"],
                    "hardware_set_refs": list(opening["hardware_set_refs"]),
                    "description": opening.get("description"),
                    "opening_type": opening.get("opening_type"),
                    "handing": opening.get("handing"),
                    "door_material": opening.get("door_material"),
                    "frame_material": opening.get("frame_material"),
                    "notes": opening.get("notes"),
                    "dim_width": _dim(dim, "width"),
                    "dim_leaf_widths": list(_dim(dim, "leaf_widths"))
                    if _dim(dim, "leaf_widths") is not None
                    else None,
                    "dim_height": _dim(dim, "height"),
                    "dim_thickness": _dim(dim, "thickness"),
                    "dim_unit": _dim(dim, "unit"),
                    "dim_raw_text": _dim(dim, "raw_text"),
                    "source_page_numbers": list(opening["source"]["page_numbers"]),
                    "source_raw_text": opening["source"]["raw_text"],
                }
            )
        for group_index, group in enumerate(hardware_set.get("opening_groups") or []):
            dim = group.get("dimensions")
            rows["RAW_OPENING_GROUPS"].append(
                {
                    **lineage,
                    "source_json_path": f"{set_path}/opening_groups/{group_index}",
                    "group_ordinal": group_index,
                    "parent_hardware_set_ref": set_ref,
                    "item_ref": group["item_ref"],
                    "quantity": group.get("quantity"),
                    "group_type": group["group_type"],
                    "range_raw": group.get("range_raw"),
                    "description": group.get("description"),
                    "handing": group.get("handing"),
                    "door_material": group.get("door_material"),
                    "frame_material": group.get("frame_material"),
                    "dim_width": _dim(dim, "width"),
                    "dim_leaf_widths": list(_dim(dim, "leaf_widths"))
                    if _dim(dim, "leaf_widths") is not None
                    else None,
                    "dim_height": _dim(dim, "height"),
                    "dim_thickness": _dim(dim, "thickness"),
                    "dim_unit": _dim(dim, "unit"),
                    "dim_raw_text": _dim(dim, "raw_text"),
                    "source_page_numbers": list(group["source"]["page_numbers"]),
                    "source_raw_text": group["source"]["raw_text"],
                }
            )
        for line_index, line in enumerate(hardware_set.get("component_lines") or []):
            rows["RAW_COMPONENT_LINES"].append(
                {
                    **lineage,
                    "source_json_path": f"{set_path}/component_lines/{line_index}",
                    "line_ordinal": line_index,
                    "parent_hardware_set_ref": set_ref,
                    "hardware_set_ref": line["hardware_set_ref"],
                    "quantity": line.get("quantity"),
                    "quantity_unit": line.get("quantity_unit"),
                    "component_description": line.get("component_description"),
                    "manufacturer": line.get("manufacturer"),
                    "product_code": line.get("product_code"),
                    "product_specification": line.get("product_specification"),
                    "size": line.get("size"),
                    "finish": line.get("finish"),
                    "provided_by": line.get("provided_by"),
                    "notes": line.get("notes"),
                    "source_page_numbers": list(line["source"]["page_numbers"]),
                    "source_raw_text": line["source"]["raw_text"],
                }
            )
    return _order_rows(rows)


def _order_rows(rows):
    """Reorder every row dict to contract column order and verify completeness."""
    tables = load_contract()
    ordered = {}
    for table_name, table_rows in rows.items():
        names = tables[table_name].column_names
        checked = []
        for row in table_rows:
            if set(row) != set(names):
                missing = set(names) - set(row)
                extra = set(row) - set(names)
                raise RelationalisationError(
                    f"projection_columns_mismatch:{table_name}:{sorted(missing)}:{sorted(extra)}"
                )
            checked.append({name: row[name] for name in names})
        ordered[table_name] = checked
    return ordered


# -- inverse: typed rows -> document -----------------------------------------


def reconstruct_document(rows):
    """Rebuild the nested document from contract rows, preserving order and nulls."""
    document = {"hardware_sets": []}
    sets = sorted(rows["RAW_HW_SETS"], key=lambda row: row["set_ordinal"])
    children = {
        "RAW_OPENINGS": ("openings", "opening_ordinal", _opening_json),
        "RAW_OPENING_GROUPS": ("opening_groups", "group_ordinal", _group_json),
        "RAW_COMPONENT_LINES": ("component_lines", "line_ordinal", _line_json),
    }
    # Input is never mutated: group a copy of the child rows by parent pointer
    # and order each group by its ordinal, not by lexicographic pointer text.
    by_parent = {table: {} for table in children}
    for table, (key, ordinal, builder) in children.items():
        for row in rows[table]:
            parent = _parent_path(row["source_json_path"])
            by_parent[table].setdefault(parent, []).append(row)
        for parent, group in by_parent[table].items():
            group.sort(key=lambda row: row[ordinal])

    for set_row in sets:
        source = {
            "page_numbers": list(set_row["source_page_numbers"]),
            "raw_text": set_row["source_raw_text"],
        }
        hardware_set = {
            "hardware_set_ref": set_row["hardware_set_ref"],
            "hardware_set_label": set_row["hardware_set_label"],
            "description": set_row["description"],
            "fire_rating_raw": set_row["fire_rating_raw"],
            "quantity_basis": set_row["quantity_basis"],
            "operational_description": set_row["operational_description"],
            "notes": set_row["notes"],
            "source": source,
        }
        path = set_row["source_json_path"]
        for table, (key, ordinal, builder) in children.items():
            hardware_set[key] = [builder(row) for row in by_parent[table].get(path, [])]
        document["hardware_sets"].append(hardware_set)
    return document


def _parent_path(pointer):
    for marker in ("/openings/", "/opening_groups/", "/component_lines/"):
        if marker in pointer:
            return pointer[: pointer.index(marker)]
    raise RelationalisationError("invalid_child_pointer")


def _dimensions(row):
    if row["dim_raw_text"] is None and all(
        row[f"dim_{f}"] is None for f in DIMENSION_FIELDS if f != "raw_text"
    ):
        return None
    return {
        "width": row["dim_width"],
        "leaf_widths": list(row["dim_leaf_widths"]) if row["dim_leaf_widths"] is not None else None,
        "height": row["dim_height"],
        "thickness": row["dim_thickness"],
        "unit": row["dim_unit"],
        "raw_text": row["dim_raw_text"],
    }


def _source(row):
    return {"page_numbers": list(row["source_page_numbers"]), "raw_text": row["source_raw_text"]}


def _opening_json(row):
    return {
        "opening_tag": row["opening_tag"],
        "hardware_set_refs": list(row["hardware_set_refs"]),
        "description": row["description"],
        "opening_type": row["opening_type"],
        "handing": row["handing"],
        "dimensions": _dimensions(row),
        "door_material": row["door_material"],
        "frame_material": row["frame_material"],
        "notes": row["notes"],
        "source": _source(row),
    }


def _group_json(row):
    return {
        "item_ref": row["item_ref"],
        "quantity": row["quantity"],
        "group_type": row["group_type"],
        "range_raw": row["range_raw"],
        "description": row["description"],
        "handing": row["handing"],
        "dimensions": _dimensions(row),
        "door_material": row["door_material"],
        "frame_material": row["frame_material"],
        "source": _source(row),
    }


def _line_json(row):
    return {
        "hardware_set_ref": row["hardware_set_ref"],
        "quantity": row["quantity"],
        "quantity_unit": row["quantity_unit"],
        "component_description": row["component_description"],
        "manufacturer": row["manufacturer"],
        "product_code": row["product_code"],
        "product_specification": row["product_specification"],
        "size": row["size"],
        "finish": row["finish"],
        "provided_by": row["provided_by"],
        "notes": row["notes"],
        "source": _source(row),
    }


# -- comparison and digests ----------------------------------------------------


def documents_equal(left, right):
    """Structural equality with exact decimal numeric comparison."""
    return _canonical(left) == _canonical(right)


def _canonical(value):
    if isinstance(value, dict):
        return {key: _canonical(item) for key, item in sorted(value.items())}
    if isinstance(value, list):
        return [_canonical(item) for item in value]
    return normalize_value(value)


def _canonical_json(value):
    def default(item):
        if isinstance(item, Decimal):
            # unambiguous typed serialization: tag + exact decimal text
            text = format(item, "f")
            if "." in text:
                text = text.rstrip("0").rstrip(".")
            return {"$decimal": text if item else "0"}
        raise TypeError(type(item).__name__)

    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=default)


def rows_digest(rows):
    """Deterministic SHA-256 over ordered typed rows for one entity table."""
    canonical = [_canonical(row) for row in rows]
    return hashlib.sha256(_canonical_json(canonical).encode("utf-8")).hexdigest()


def tables_digest(rows_by_table):
    return {table: rows_digest(rows) for table, rows in rows_by_table.items()}


def compare_row_sets(expected, actual):
    """Return a list of human-readable mismatches between two row lists."""
    problems = []
    if len(expected) != len(actual):
        problems.append(f"row_count:{len(expected)}!={len(actual)}")
        return problems
    for index, (left, right) in enumerate(zip(expected, actual)):
        if set(left) != set(right):
            problems.append(f"row{index}:columns")
            continue
        for key in left:
            if _canonical(left[key]) != _canonical(right[key]):
                problems.append(f"row{index}:{key}")
    return problems
