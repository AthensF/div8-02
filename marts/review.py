"""Read-only identity diagnostics; these statistics never loosen identity rules."""

from collections import Counter, defaultdict
from itertools import combinations

from .project import FIELDS


def profile(lines):
    coded_groups = defaultdict(list)
    uncoded = []
    for line in lines:
        key = tuple(line.get(field) for field in FIELDS)
        if line.get("product_code") is None:
            uncoded.append(key)
        else:
            coded_groups[key].append(line)
    by_code = defaultdict(list)
    for key, occurrences in coded_groups.items():
        by_code[key[2]].append((key, occurrences))
    pairs = []
    for variants in by_code.values():
        for (first, first_lines), (second, second_lines) in combinations(variants, 2):
            different = tuple(
                FIELDS[index]
                for index, (left, right) in enumerate(zip(first, second, strict=True))
                if left != right
            )
            pairs.append({
                "product_code": first[2],
                "first": first,
                "second": second,
                "different_fields": different,
                "singleton_involved": len(first_lines) == 1 or len(second_lines) == 1,
            })
    uncoded_counts = Counter(uncoded)
    return {
        "coded_lines": sum(len(rows) for rows in coded_groups.values()),
        "coded_identities": len(coded_groups),
        "coded_singletons": sum(len(rows) == 1 for rows in coded_groups.values()),
        "uncoded_occurrences": len(uncoded),
        "multiply_varied_codes": sum(len(variants) > 1 for variants in by_code.values()),
        "same_code_pairs": len(pairs),
        "one_field_pairs": sum(len(pair["different_fields"]) == 1 for pair in pairs),
        "one_field_singleton_pairs": sum(
            len(pair["different_fields"]) == 1 and pair["singleton_involved"] for pair in pairs
        ),
        "uncoded_repeated_lines": sum(count for count in uncoded_counts.values() if count > 1),
        "uncoded_repeated_tuples": sum(count > 1 for count in uncoded_counts.values()),
    }
