"""One-to-one entity matching under the two comparison profiles."""

from collections import defaultdict
from dataclasses import dataclass

from schedule_normalization import canonical_group_ref

from .inputs import identifier
from .normalization import stable_json
from .schemas import CHILD_COLLECTIONS, ENTITY_MODELS

MATCHING_MODES = ("baseline", "alias", "relationship", "relationship_only")


class IdentifierCollision(ValueError):
    def __init__(self, collisions):
        self.collisions = collisions
        super().__init__("identifier_normalization_collision: " + stable_json(collisions))


@dataclass(frozen=True)
class Match:
    kind: str
    gold: object | None
    predicted: object | None
    method: str
    candidates: tuple[str, ...] = ()

    @property
    def status(self):
        if self.gold is not None and self.predicted is not None:
            return "matched"
        if self.method == "input_unavailable":
            return "unavailable"
        if self.candidates or self.method == "ambiguous_parent":
            return "ambiguous"
        return "missing" if self.gold is not None else "unexpected"


def _group(rows, keys):
    groups = defaultdict(list)
    for row in rows:
        for key in keys(row):
            groups[key].append(row)
    return groups


def _pair_identical(gold, predicted, key):
    """Pair exchangeable occurrences by multiplicity, preserving surplus rows."""
    pred_groups = _group(predicted, lambda row: [key(row)])
    gold_groups = _group(gold, lambda row: [key(row)])
    return [
        (left, right)
        for signature, lefts in gold_groups.items()
        for left, right in zip(lefts, pred_groups.get(signature, ()))
    ]


def _remove_pairs(gold, predicted, pairs):
    paired_gold = {left for left, _ in pairs}
    paired_pred = {right for _, right in pairs}
    return [row for row in gold if row not in paired_gold], [row for row in predicted if row not in paired_pred]


def _ranked_candidates(gold, predicted, stages):
    evidence = defaultdict(int)
    for index, (_, keys) in enumerate(stages):
        weight = 1 << (len(stages) - index - 1)
        pred_groups = _group(predicted, keys)
        for left in gold:
            compatible = {right for key in keys(left) for right in pred_groups.get(key, ())}
            for right in compatible:
                evidence[left, right] |= weight
    return evidence


def _best_neighbors(evidence):
    def best(edges):
        grouped = defaultdict(dict)
        for row, candidate, score in edges:
            grouped[row][candidate] = score
        return {
            row: {candidate for candidate, score in candidates.items() if score == high}
            for row, candidates in grouped.items()
            for high in [max(candidates.values())]
        }

    return (
        best((left, right, score) for (left, right), score in evidence.items()),
        best((right, left, score) for (left, right), score in evidence.items()),
    )


def _leftovers(kind, gold, predicted, left_edges, right_edges, method="no_candidate"):
    return [
        Match(kind, row, None, method, tuple(sorted(candidate.path for candidate in left_edges.get(row, ()))))
        for row in gold
    ] + [
        Match(kind, None, row, method, tuple(sorted(candidate.path for candidate in right_edges.get(row, ()))))
        for row in predicted
    ]


def _normalized_record(row, profile):
    record = {}
    for key, value in row.fields.items():
        if key in CHILD_COLLECTIONS and isinstance(value, list):
            record[key] = sorted(value, key=stable_json)
        elif key in {"source", "dimensions"} and isinstance(value, dict):
            record[key] = {
                leaf: profile.normalize(f"{key}.{leaf}", entry, value.get("unit"))
                for leaf, entry in value.items()
            }
        else:
            record[key] = profile.normalize(key, value)
    return stable_json([row.parent_ref, record])


def _match_ids(kind, gold, predicted, profile, matching_mode="baseline"):
    results = []
    identity_method = {
        "hardware_set": "hardware_set_ref",
        "opening": "opening_tag",
        "opening_group": "item_ref",
    }[kind]

    def identity(row):
        if row.key is None:
            return None
        if kind == "opening_group" and matching_mode in ("alias", "relationship"):
            return row.parent_ref, canonical_group_ref(row.key)
        if kind == "opening" and matching_mode in ("relationship", "relationship_only"):
            return row.parent_ref, row.key
        return row.key

    scoped = ((kind == "opening_group" and matching_mode in ("alias", "relationship"))
              or (kind == "opening" and matching_mode in ("relationship", "relationship_only")))
    if scoped:
        collisions = []
        for side, rows in (("gold", gold), ("predicted", predicted)):
            for key, grouped in _group((row for row in rows if row.key is not None),
                                       lambda row: [identity(row)]).items():
                if len(grouped) > 1:
                    collisions.append({
                        "side": side, "entity_type": kind, "parent_hardware_set_ref": key[0],
                        "canonical_id": key[1], "raw_ids": [row.key for row in grouped],
                        "json_paths": [row.path for row in grouped],
                    })
        if collisions:
            raise IdentifierCollision(collisions)

    gold_groups = _group(gold, lambda row: [identity(row)] if row.key is not None else [])
    pred_groups = _group(predicted, lambda row: [identity(row)] if row.key is not None else [])
    keys = gold_groups.keys() | pred_groups.keys()
    for key in sorted(keys, key=stable_json) if matching_mode != "baseline" else sorted(keys):
        left = gold_groups.get(key, [])
        right = pred_groups.get(key, [])
        if len(left) > 1 or len(right) > 1:
            pairs = _pair_identical(left, right, lambda row: _normalized_record(row, profile))
            results.extend(Match(kind, g, p, identity_method + "_identical_occurrence") for g, p in pairs)
            left, right = _remove_pairs(left, right, pairs)
        if len(left) == len(right) == 1:
            method = ("item_ref_alias_within_set"
                      if kind == "opening_group" and left[0].key != right[0].key
                      else "opening_tag_within_set"
                      if kind == "opening" and matching_mode in ("relationship", "relationship_only")
                      else identity_method)
            results.append(Match(kind, left[0], right[0], method))
        else:
            left_edges = {row: right for row in left}
            right_edges = {row: left for row in right}
            results.extend(_leftovers(kind, left, right, left_edges, right_edges, "identifier_unpaired"))
    results.extend(_leftovers(
        kind,
        [row for row in gold if row.key is None],
        [row for row in predicted if row.key is None],
        {}, {}, "invalid_identifier",
    ))
    return results


def _source_keys(row, profile, with_pages):
    source = row.fields.get("source")
    if not isinstance(source, dict):
        return []
    raw = identifier(profile.normalize("source.raw_text", source.get("raw_text")))
    if raw is None:
        return []
    if with_pages:
        pages = source.get("page_numbers")
        return [(raw, stable_json(pages))] if isinstance(pages, list) and pages else []
    return [raw]


def _component_stages(profile):
    def specification(row):
        value = identifier(profile.normalize("product_specification", row.fields.get("product_specification")))
        return [value] if value is not None else []

    def model(row):
        code = identifier(row.fields.get("product_code"))
        if code is None:
            return []
        identity = []
        for name in ("component_description", "manufacturer"):
            value = identifier(profile.normalize(name, row.fields.get(name)))
            if value is not None:
                identity.append((code, name, value))
        return identity

    return (
        ("source_text_and_pages", lambda row: _source_keys(row, profile, True)),
        ("source_text", lambda row: _source_keys(row, profile, False)),
        ("product_specification", specification),
        ("product_code_corroborated", model),
    )


def _match_components(gold, predicted, profile):
    kind = "component_line"
    # Invalid scalar records remain in the inventory but supply no matching evidence.
    usable_gold = [row for row in gold if row.fields]
    usable_pred = [row for row in predicted if row.fields]
    usable_gold_set, usable_pred_set = set(usable_gold), set(usable_pred)
    results = _leftovers(
        kind,
        [row for row in gold if row not in usable_gold_set],
        [row for row in predicted if row not in usable_pred_set],
        {}, {}, "invalid_record",
    )
    pairs = _pair_identical(usable_gold, usable_pred, lambda row: _normalized_record(row, profile))
    results.extend(Match(kind, left, right, "identical_component_occurrence") for left, right in pairs)
    gold, predicted = _remove_pairs(usable_gold, usable_pred, pairs)
    stages = _component_stages(profile)
    while gold and predicted:
        evidence = _ranked_candidates(gold, predicted, stages)
        left_edges, right_edges = _best_neighbors(evidence)
        pairs = [
            (left, right)
            for left, candidates in left_edges.items()
            if len(candidates) == 1
            for right in candidates
            if len(right_edges[right]) == 1
        ]
        if not pairs:
            break
        for left, right in pairs:
            highest_tier = len(stages) - evidence[left, right].bit_length()
            results.append(Match(kind, left, right, stages[highest_tier][0]))
        gold, predicted = _remove_pairs(gold, predicted, pairs)

    left_edges, right_edges = _best_neighbors(_ranked_candidates(gold, predicted, stages))
    results.extend(_leftovers(kind, gold, predicted, left_edges, right_edges))
    return results


def match_entities(gold, predicted, profile, matching_mode="baseline"):
    if matching_mode not in MATCHING_MODES:
        raise ValueError(f"unknown_matching_mode: {matching_mode}")
    if not gold.available or not predicted.available:
        return [
            match
            for kind in ENTITY_MODELS
            for match in _leftovers(
                kind, gold.entities[kind], predicted.entities[kind], {}, {}, "input_unavailable"
            )
        ]

    sets = _match_ids("hardware_set", gold.entities["hardware_set"], predicted.entities["hardware_set"], profile,
                      matching_mode)
    results = sets.copy()
    for kind in ("opening", "opening_group"):
        results.extend(_match_ids(kind, gold.entities[kind], predicted.entities[kind], profile, matching_mode))

    by_parent = [
        _group(catalog.entities["component_line"], lambda row: [row.parent])
        for catalog in (gold, predicted)
    ]
    for match in sets:
        left = by_parent[0].get(match.gold, [])
        right = by_parent[1].get(match.predicted, [])
        if match.status == "matched":
            results.extend(_match_components(left, right, profile))
        else:
            method = "ambiguous_parent" if match.status == "ambiguous" else "parent_unmatched"
            results.extend(_leftovers("component_line", left, right, {}, {}, method))

    order = {kind: index for index, kind in enumerate(ENTITY_MODELS)}
    return sorted(results, key=lambda match: (
        order[match.kind], match.gold is None,
        match.gold.location if match.gold else match.predicted.location,
    ))


def component_parent_candidates(matches, profile):
    """Identify likely moves for review without pairing components across sets."""
    eligible = [match for match in matches if match.kind == "component_line" and match.status in {"missing", "unexpected"}]
    gold = _group(
        [match.gold for match in eligible if match.gold is not None],
        lambda row: _source_keys(row, profile, True),
    )
    predicted = _group(
        [match.predicted for match in eligible if match.predicted is not None],
        lambda row: _source_keys(row, profile, True),
    )
    candidates = {}
    for key, left in gold.items():
        right = predicted.get(key, [])
        if len(left) == len(right) == 1:
            g, p = left[0], right[0]
            if g.parent_ref and p.parent_ref and g.parent_ref != p.parent_ref:
                candidates[g] = p
                candidates[p] = g
    return candidates
