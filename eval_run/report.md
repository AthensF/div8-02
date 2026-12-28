# Division 08 evaluation report

Run `v1-84de467ac22fa9fcae18` · evaluator 1.0.0 · contract 1.0.0 · 2026-12-23T20:34:40+00:00

## Overall entity scores

| Mode | Aggregation | Precision | Recall | F1 |
| --- | --- | --- | --- | --- |
| strict | overall_micro | 100.00% | 100.00% | 100.00% |
| strict | project_macro | 100.00% | 100.00% | 100.00% |
| strict | entity_macro | 100.00% | 100.00% | 100.00% |
| normalized | overall_micro | 100.00% | 100.00% | 100.00% |
| normalized | project_macro | 100.00% | 100.00% | 100.00% |
| normalized | entity_macro | 100.00% | 100.00% | 100.00% |

Micro scores pool counts before scoring. Project macro scores give each eligible project equal weight. Entity macro scores give each eligible entity type equal weight after pooling across projects. A dash indicates an undefined score. Partial or unavailable inputs are identified below.

## Overall field scores

| Mode | Aggregation | Matched accuracy | Matched coverage | End-to-end recall |
| --- | --- | --- | --- | --- |
| strict | overall_micro | 99.70% | 99.97% | 99.95% |
| strict | project_macro | 99.70% | 99.97% | 99.95% |
| strict | entity_macro | 99.85% | 99.99% | 99.97% |
| normalized | overall_micro | 99.70% | 99.97% | 99.95% |
| normalized | project_macro | 99.70% | 99.97% | 99.95% |
| normalized | entity_macro | 99.85% | 99.99% | 99.97% |

Matched accuracy divides correct field values by comparable matched outcomes, including populated values the gold leaves null. Matched coverage measures populated predictions over populated gold fields on matched entities. End-to-end recall divides correct values by all populated gold fields, including fields on missing and ambiguous entities.

## bridgeport

Semantic comparison status **complete**

The supplied prediction used the gold extraction as a starting point and was checked against the source PDF. This run measures agreement with the supplied reference. Independent parser benchmarking requires a prediction generated without access to gold.

| Input | JSON valid | Pydantic valid | Contract valid | Errors | Warnings |
| --- | --- | --- | --- | --- | --- |
| gold | True | True | True | 0 | 0 |
| predicted | True | True | True | 0 | 0 |

### Entity reconciliation and matching

| Mode | Entity | Gold | Predicted | Absolute difference | % difference | TP | FP | FN | Ambiguous | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| strict | All | 1273 | 1273 | 0 | 0.00% | 1273 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| strict | hardware_set | 90 | 90 | 0 | 0.00% | 90 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| strict | opening | 426 | 426 | 0 | 0.00% | 426 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| strict | opening_group | 26 | 26 | 0 | 0.00% | 26 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| strict | component_line | 731 | 731 | 0 | 0.00% | 731 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| normalized | All | 1273 | 1273 | 0 | 0.00% | 1273 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| normalized | hardware_set | 90 | 90 | 0 | 0.00% | 90 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| normalized | opening | 426 | 426 | 0 | 0.00% | 426 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| normalized | opening_group | 26 | 26 | 0 | 0.00% | 26 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| normalized | component_line | 731 | 731 | 0 | 0.00% | 731 | 0 | 0 | 0 | 100.00% | 100.00% | 100.00% |

### Component quantities

| Basis | Unit | Gold total | Predicted total | Absolute difference | % difference | Gold lines | Predicted lines | Comparable | Reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| — | — | — | — | — | — | 731 | 731 | False | quantity_basis_or_unit_missing |

### Field scores

| Mode | Entity | Field | Gold populated | Predicted populated | Matched accuracy | Matched coverage | End-to-end recall | Ambiguous |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| strict | All | All | 13441 | 13471 | 99.70% | 99.97% | 99.95% | 0 |
| strict | hardware_set | All | 442 | 442 | 100.00% | 100.00% | 100.00% | 0 |
| strict | hardware_set | description | 0 | 0 | — | — | — | 0 |
| strict | hardware_set | fire_rating_raw | 61 | 61 | 100.00% | 100.00% | 100.00% | 0 |
| strict | hardware_set | hardware_set_label | 90 | 90 | 100.00% | 100.00% | 100.00% | 0 |
| strict | hardware_set | hardware_set_ref | 90 | 90 | 100.00% | 100.00% | 100.00% | 0 |
| strict | hardware_set | notes | 11 | 11 | 100.00% | 100.00% | 100.00% | 0 |
| strict | hardware_set | operational_description | 10 | 10 | 100.00% | 100.00% | 100.00% | 0 |
| strict | hardware_set | quantity_basis | 0 | 0 | — | — | — | 0 |
| strict | hardware_set | source.page_numbers | 90 | 90 | 100.00% | 100.00% | 100.00% | 0 |
| strict | hardware_set | source.raw_text | 90 | 90 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening | All | 5955 | 5955 | 99.95% | 100.00% | 99.95% | 0 |
| strict | opening | description | 426 | 426 | 99.30% | 100.00% | 99.30% | 0 |
| strict | opening | dimensions.height | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening | dimensions.leaf_widths | 81 | 81 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening | dimensions.raw_text | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening | dimensions.thickness | 417 | 417 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening | dimensions.unit | 0 | 0 | — | — | — | 0 |
| strict | opening | dimensions.width | 345 | 345 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening | door_material | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening | frame_material | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening | handing | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening | hardware_set_refs | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening | notes | 0 | 0 | — | — | — | 0 |
| strict | opening | opening_tag | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening | opening_type | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening | parent_hardware_set_ref | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening | source.page_numbers | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening | source.raw_text | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening_group | All | 372 | 372 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening_group | description | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening_group | dimensions.height | 20 | 20 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening_group | dimensions.leaf_widths | 0 | 0 | — | — | — | 0 |
| strict | opening_group | dimensions.raw_text | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening_group | dimensions.thickness | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening_group | dimensions.unit | 0 | 0 | — | — | — | 0 |
| strict | opening_group | dimensions.width | 20 | 20 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening_group | door_material | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening_group | frame_material | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening_group | group_type | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening_group | handing | 20 | 20 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening_group | item_ref | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening_group | parent_hardware_set_ref | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening_group | quantity | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening_group | range_raw | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening_group | source.page_numbers | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| strict | opening_group | source.raw_text | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| strict | component_line | All | 6672 | 6702 | 99.43% | 99.94% | 99.94% | 0 |
| strict | component_line | component_description | 731 | 727 | 99.45% | 99.45% | 99.45% | 0 |
| strict | component_line | finish | 576 | 576 | 100.00% | 100.00% | 100.00% | 0 |
| strict | component_line | hardware_set_ref | 731 | 731 | 100.00% | 100.00% | 100.00% | 0 |
| strict | component_line | manufacturer | 33 | 33 | 100.00% | 100.00% | 100.00% | 0 |
| strict | component_line | notes | 3 | 3 | 100.00% | 100.00% | 100.00% | 0 |
| strict | component_line | parent_hardware_set_ref | 731 | 731 | 100.00% | 100.00% | 100.00% | 0 |
| strict | component_line | product_code | 649 | 679 | 95.58% | 100.00% | 100.00% | 0 |
| strict | component_line | product_specification | 727 | 731 | 99.45% | 100.00% | 100.00% | 0 |
| strict | component_line | provided_by | 45 | 45 | 100.00% | 100.00% | 100.00% | 0 |
| strict | component_line | quantity | 731 | 731 | 100.00% | 100.00% | 100.00% | 0 |
| strict | component_line | quantity_unit | 0 | 0 | — | — | — | 0 |
| strict | component_line | size | 253 | 253 | 100.00% | 100.00% | 100.00% | 0 |
| strict | component_line | source.page_numbers | 731 | 731 | 100.00% | 100.00% | 100.00% | 0 |
| strict | component_line | source.raw_text | 731 | 731 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | All | All | 13441 | 13471 | 99.70% | 99.97% | 99.95% | 0 |
| normalized | hardware_set | All | 442 | 442 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | hardware_set | description | 0 | 0 | — | — | — | 0 |
| normalized | hardware_set | fire_rating_raw | 61 | 61 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | hardware_set | hardware_set_label | 90 | 90 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | hardware_set | hardware_set_ref | 90 | 90 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | hardware_set | notes | 11 | 11 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | hardware_set | operational_description | 10 | 10 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | hardware_set | quantity_basis | 0 | 0 | — | — | — | 0 |
| normalized | hardware_set | source.page_numbers | 90 | 90 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | hardware_set | source.raw_text | 90 | 90 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening | All | 5955 | 5955 | 99.95% | 100.00% | 99.95% | 0 |
| normalized | opening | description | 426 | 426 | 99.30% | 100.00% | 99.30% | 0 |
| normalized | opening | dimensions.height | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening | dimensions.leaf_widths | 81 | 81 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening | dimensions.raw_text | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening | dimensions.thickness | 417 | 417 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening | dimensions.unit | 0 | 0 | — | — | — | 0 |
| normalized | opening | dimensions.width | 345 | 345 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening | door_material | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening | frame_material | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening | handing | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening | hardware_set_refs | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening | notes | 0 | 0 | — | — | — | 0 |
| normalized | opening | opening_tag | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening | opening_type | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening | parent_hardware_set_ref | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening | source.page_numbers | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening | source.raw_text | 426 | 426 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening_group | All | 372 | 372 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening_group | description | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening_group | dimensions.height | 20 | 20 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening_group | dimensions.leaf_widths | 0 | 0 | — | — | — | 0 |
| normalized | opening_group | dimensions.raw_text | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening_group | dimensions.thickness | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening_group | dimensions.unit | 0 | 0 | — | — | — | 0 |
| normalized | opening_group | dimensions.width | 20 | 20 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening_group | door_material | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening_group | frame_material | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening_group | group_type | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening_group | handing | 20 | 20 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening_group | item_ref | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening_group | parent_hardware_set_ref | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening_group | quantity | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening_group | range_raw | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening_group | source.page_numbers | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | opening_group | source.raw_text | 26 | 26 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | component_line | All | 6672 | 6702 | 99.43% | 99.94% | 99.94% | 0 |
| normalized | component_line | component_description | 731 | 727 | 99.45% | 99.45% | 99.45% | 0 |
| normalized | component_line | finish | 576 | 576 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | component_line | hardware_set_ref | 731 | 731 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | component_line | manufacturer | 33 | 33 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | component_line | notes | 3 | 3 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | component_line | parent_hardware_set_ref | 731 | 731 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | component_line | product_code | 649 | 679 | 95.58% | 100.00% | 100.00% | 0 |
| normalized | component_line | product_specification | 727 | 731 | 99.45% | 100.00% | 100.00% | 0 |
| normalized | component_line | provided_by | 45 | 45 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | component_line | quantity | 731 | 731 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | component_line | quantity_unit | 0 | 0 | — | — | — | 0 |
| normalized | component_line | size | 253 | 253 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | component_line | source.page_numbers | 731 | 731 | 100.00% | 100.00% | 100.00% | 0 |
| normalized | component_line | source.raw_text | 731 | 731 | 100.00% | 100.00% | 100.00% | 0 |

### Field discrepancies

Open the [gold JSON](../eval_set/bridgeport/v1.0_eval_bridgeport.json) or [predicted JSON](../predicted_set/v1.0_bridgeport-1.json). Each row shows the source line number for both files.

| Entity | Record | JSON path | Field | Gold | Predicted | Gold JSON | Predicted JSON | Outcome |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| opening | P644 | /hardware_sets/52/openings/5 | description | "PARKING TO BICYCLE PARKING P244, P344, P444, P544," | "PARKING TO BICYCLE PARKING P244, P344, P444, P544, P644" | [Line 13555](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L13555) | [Line 13555](../predicted_set/v1.0_bridgeport-1.json#L13555) | incorrect |
| opening | P645 | /hardware_sets/52/openings/10 | description | "PARKING TO BICYCLE PARKING P245, P345, P445, P545," | "PARKING TO BICYCLE PARKING P245, P345, P445, P545, P645" | [Line 13685](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L13685) | [Line 13685](../predicted_set/v1.0_bridgeport-1.json#L13685) | incorrect |
| opening | P651 | /hardware_sets/52/openings/15 | description | "PARKING TO BIKE PARKING P251, P351, P451, P551," | "PARKING TO BIKE PARKING P251, P351, P451, P551, P651" | [Line 13815](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L13815) | [Line 13815](../predicted_set/v1.0_bridgeport-1.json#L13815) | incorrect |
| component_line | Exit Device | /hardware_sets/1/component_lines/4 | product_code | null | "24-R" | [Line 311](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L311) | [Line 311](../predicted_set/v1.0_bridgeport-1.json#L311) | unexpectedly_populated |
| component_line | Power Supply | /hardware_sets/1/component_lines/19 | component_description | "Power Supply" | null | [Line 594](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L594) | [Line 594](../predicted_set/v1.0_bridgeport-1.json#L594) | missing_from_prediction |
| component_line | Power Supply | /hardware_sets/1/component_lines/19 | product_specification | null | "Power Supply - By Security Contractor" | [Line 597](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L597) | [Line 597](../predicted_set/v1.0_bridgeport-1.json#L597) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/4/component_lines/2 | product_code | null | "6400" | [Line 943](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L943) | [Line 943](../predicted_set/v1.0_bridgeport-1.json#L943) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/6/component_lines/3 | product_code | null | "6400" | [Line 1301](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L1301) | [Line 1301](../predicted_set/v1.0_bridgeport-1.json#L1301) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/10/component_lines/3 | product_code | null | "6400" | [Line 2230](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L2230) | [Line 2230](../predicted_set/v1.0_bridgeport-1.json#L2230) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/11/component_lines/2 | product_code | null | "6400" | [Line 2485](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L2485) | [Line 2485](../predicted_set/v1.0_bridgeport-1.json#L2485) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/17/component_lines/2 | product_code | null | "6400" | [Line 5581](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L5581) | [Line 5581](../predicted_set/v1.0_bridgeport-1.json#L5581) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/19/component_lines/3 | product_code | null | "6400" | [Line 6129](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L6129) | [Line 6129](../predicted_set/v1.0_bridgeport-1.json#L6129) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/21/component_lines/2 | product_code | null | "6300" | [Line 6525](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L6525) | [Line 6525](../predicted_set/v1.0_bridgeport-1.json#L6525) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/22/component_lines/2 | product_code | null | "6400" | [Line 6742](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L6742) | [Line 6742](../predicted_set/v1.0_bridgeport-1.json#L6742) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/24/component_lines/5 | product_code | null | "6300" | [Line 7252](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L7252) | [Line 7252](../predicted_set/v1.0_bridgeport-1.json#L7252) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/31/component_lines/2 | product_code | null | "6300" | [Line 8832](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L8832) | [Line 8832](../predicted_set/v1.0_bridgeport-1.json#L8832) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/32/component_lines/2 | product_code | null | "6400" | [Line 9068](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L9068) | [Line 9068](../predicted_set/v1.0_bridgeport-1.json#L9068) | unexpectedly_populated |
| component_line | Exit Device | /hardware_sets/33/component_lines/4 | product_code | null | "24-R" | [Line 9326](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L9326) | [Line 9326](../predicted_set/v1.0_bridgeport-1.json#L9326) | unexpectedly_populated |
| component_line | Power Supply | /hardware_sets/33/component_lines/19 | component_description | "Power Supply" | null | [Line 9609](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L9609) | [Line 9609](../predicted_set/v1.0_bridgeport-1.json#L9609) | missing_from_prediction |
| component_line | Power Supply | /hardware_sets/33/component_lines/19 | product_specification | null | "Power Supply - By Security Contractor" | [Line 9612](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L9612) | [Line 9612](../predicted_set/v1.0_bridgeport-1.json#L9612) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/34/component_lines/3 | product_code | null | "6400" | [Line 9733](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L9733) | [Line 9733](../predicted_set/v1.0_bridgeport-1.json#L9733) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/39/component_lines/3 | product_code | null | "6400" | [Line 10786](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L10786) | [Line 10786](../predicted_set/v1.0_bridgeport-1.json#L10786) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/40/component_lines/2 | product_code | null | "6400" | [Line 11041](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L11041) | [Line 11041](../predicted_set/v1.0_bridgeport-1.json#L11041) | unexpectedly_populated |
| component_line | Exit Device | /hardware_sets/46/component_lines/2 | product_code | null | "24-R" | [Line 12284](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L12284) | [Line 12284](../predicted_set/v1.0_bridgeport-1.json#L12284) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/48/component_lines/2 | product_code | null | "6400" | [Line 12770](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L12770) | [Line 12770](../predicted_set/v1.0_bridgeport-1.json#L12770) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/52/component_lines/2 | product_code | null | "6400" | [Line 13883](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L13883) | [Line 13883](../predicted_set/v1.0_bridgeport-1.json#L13883) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/55/component_lines/3 | product_code | null | "6300" | [Line 15780](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L15780) | [Line 15780](../predicted_set/v1.0_bridgeport-1.json#L15780) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/56/component_lines/2 | product_code | null | "6300" | [Line 16212](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L16212) | [Line 16212](../predicted_set/v1.0_bridgeport-1.json#L16212) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/57/component_lines/2 | product_code | null | "6300" | [Line 16533](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L16533) | [Line 16533](../predicted_set/v1.0_bridgeport-1.json#L16533) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/61/component_lines/3 | product_code | null | "6300" | [Line 20838](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L20838) | [Line 20838](../predicted_set/v1.0_bridgeport-1.json#L20838) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/64/component_lines/3 | product_code | null | "6400" | [Line 22616](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L22616) | [Line 22616](../predicted_set/v1.0_bridgeport-1.json#L22616) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/65/component_lines/2 | product_code | null | "6400" | [Line 22975](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L22975) | [Line 22975](../predicted_set/v1.0_bridgeport-1.json#L22975) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/68/component_lines/2 | product_code | null | "6300" | [Line 23824](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L23824) | [Line 23824](../predicted_set/v1.0_bridgeport-1.json#L23824) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/70/component_lines/2 | product_code | null | "6300" | [Line 24350](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L24350) | [Line 24350](../predicted_set/v1.0_bridgeport-1.json#L24350) | unexpectedly_populated |
| component_line | Power Supply | /hardware_sets/71/component_lines/3 | component_description | "Power Supply" | null | [Line 24610](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L24610) | [Line 24610](../predicted_set/v1.0_bridgeport-1.json#L24610) | missing_from_prediction |
| component_line | Power Supply | /hardware_sets/71/component_lines/3 | product_specification | null | "Power Supply - By Security Contractor" | [Line 24613](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L24613) | [Line 24613](../predicted_set/v1.0_bridgeport-1.json#L24613) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/72/component_lines/2 | product_code | null | "6300" | [Line 24848](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L24848) | [Line 24848](../predicted_set/v1.0_bridgeport-1.json#L24848) | unexpectedly_populated |
| component_line | Power Supply | /hardware_sets/73/component_lines/3 | component_description | "Power Supply" | null | [Line 25082](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L25082) | [Line 25082](../predicted_set/v1.0_bridgeport-1.json#L25082) | missing_from_prediction |
| component_line | Power Supply | /hardware_sets/73/component_lines/3 | product_specification | null | "Power Supply - By Security Contractor" | [Line 25085](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L25085) | [Line 25085](../predicted_set/v1.0_bridgeport-1.json#L25085) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/74/component_lines/2 | product_code | null | "6400" | [Line 25320](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L25320) | [Line 25320](../predicted_set/v1.0_bridgeport-1.json#L25320) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/75/component_lines/2 | product_code | null | "6400" | [Line 25575](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L25575) | [Line 25575](../predicted_set/v1.0_bridgeport-1.json#L25575) | unexpectedly_populated |

### Relationship discrepancies

No relationship field discrepancies were recorded on matched entities.

### Missing, unexpected, and ambiguous entities

Every inventoried entity matched.

### Gold review candidates

The audit found 34 matched field comparisons with a gold key absent or a predicted value where gold has null. Check the original schedule before interpreting these as extraction errors.

| Entity | Record | JSON path | Field | Gold | Predicted | Gold JSON | Predicted JSON | Outcome |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| component_line | Exit Device | /hardware_sets/1/component_lines/4 | product_code | null | "24-R" | [Line 311](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L311) | [Line 311](../predicted_set/v1.0_bridgeport-1.json#L311) | unexpectedly_populated |
| component_line | Power Supply | /hardware_sets/1/component_lines/19 | product_specification | null | "Power Supply - By Security Contractor" | [Line 597](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L597) | [Line 597](../predicted_set/v1.0_bridgeport-1.json#L597) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/4/component_lines/2 | product_code | null | "6400" | [Line 943](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L943) | [Line 943](../predicted_set/v1.0_bridgeport-1.json#L943) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/6/component_lines/3 | product_code | null | "6400" | [Line 1301](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L1301) | [Line 1301](../predicted_set/v1.0_bridgeport-1.json#L1301) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/10/component_lines/3 | product_code | null | "6400" | [Line 2230](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L2230) | [Line 2230](../predicted_set/v1.0_bridgeport-1.json#L2230) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/11/component_lines/2 | product_code | null | "6400" | [Line 2485](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L2485) | [Line 2485](../predicted_set/v1.0_bridgeport-1.json#L2485) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/17/component_lines/2 | product_code | null | "6400" | [Line 5581](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L5581) | [Line 5581](../predicted_set/v1.0_bridgeport-1.json#L5581) | unexpectedly_populated |
| component_line | Electric Strike | /hardware_sets/19/component_lines/3 | product_code | null | "6400" | [Line 6129](../eval_set/bridgeport/v1.0_eval_bridgeport.json#L6129) | [Line 6129](../predicted_set/v1.0_bridgeport-1.json#L6129) | unexpectedly_populated |

