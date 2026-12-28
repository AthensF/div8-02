# Division 08 transformation report

- Input: `predicted_set/v1.0_bridgeport-1.json`
- Input SHA-256: `14092de1e60c6cf69944d4d77d9f03d4a24c117100b8ddcdff91153b7327178d`
- Transformation version: `1.1.0`
- Project id: bridgeport
- Document ref: eval_set/bridgeport/Bridgeport - 08-70-00-Hardware-Schedule - REF.pdf
- Document revision: Not stated
- Extraction run id: Not stated
- Snapshot id: snap_fd64b71f9e84d16739e3fe0e4c001648d9cf33e7a95d4f9c194dca991a7d4f43

## Table summary

| Table | Rows | Grain |
| --- | ---: | --- |
| `hardware_sets` | 90 | Scheduled hardware sets |
| `openings` | 452 | 426 tagged openings and 26 grouped source records |
| `component_lines` | 731 | Original line occurrences |
| `components` | 165 | Derived specification groups and unresolved lines |

## Reconciliation

Input JSON, Pydantic contract, and source references passed validation. Exported primary and foreign keys, source paths and citations, set identifiers, opening identities, component ordering, and line quantities were checked. All source records are represented.

| Measure | Input | Export |
| --- | ---: | ---: |
| Hardware sets | 90 | 90 |
| Tagged openings | 426 | 426 |
| Opening groups | 26 | 26 |
| Opening references | 426 | 426 |
| Component lines | 731 | 731 |

Group quantities are reported by source type; they are not additional tagged openings.

| Group type | Rows | Quantities stated | Input quantity | Export quantity |
| --- | ---: | ---: | ---: | ---: |
| ELEVATIONS | 6 | 6 | 2907 | 2907 |
| SINGLE_DOORS | 20 | 20 | 522 | 522 |

All 731 component-line quantities were preserved as documented (including nulls, if any). No quantities were multiplied by opening counts.
`components.quantity` contains reconciled sums of printed line quantities for 165 component records in this snapshot. Unstated unit or basis does not block this sum; null quantities do not contribute. These are not order totals.

731 lines are excluded from the stricter comparable-bucket reconciliation because their quantity, unit, or quantity basis is unstated.
No component quantity buckets have both an explicit unit and basis.

## Component identity

| Identity status | Component records | Source lines |
| --- | ---: | ---: |
| `model_backed` | 6 | 24 |
| `schedule_provisional` | 107 | 655 |
| `unresolved` | 52 | 52 |

71 component records occur in more than one hardware set. Provisional groups are limited to this schedule snapshot; unresolved records are one per line. Neither is a confirmed catalog match.
