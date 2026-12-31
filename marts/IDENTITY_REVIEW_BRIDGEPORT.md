# Bridgeport Component Identity Review (canonical, offline)

This diagnostic is derived from
`eval_run/bridgeport_full_90/artifacts/pred_full.json` using the proposed
V1 identity fields. It is not a Snowflake mart result or approval to merge
near-matching products. Run `sql/marts/03_identity_review.sql` after mart
publication to inspect current warehouse evidence and effective config.

| Observation | Count |
| --- | ---: |
| Printed component-line occurrences | 731 |
| Product-coded lines | 679 |
| Exact coded specification tuples | 120 |
| Coded tuples appearing once | 48 |
| Uncoded occurrence identities | 52 |
| Total singleton identities | 100 |
| Product codes with multiple distinct tuples | 22 |
| Same-code distinct-tuple candidate pairs | 95 |
| Same-code pairs differing in just one identity field | 38 |
| Uncoded lines in repeated descriptive tuples | 50 of 52 |

These are **candidate reviews**, not merge instructions:

- `8400` kick plates occur in three specifications/sizes, including
  `8" x 36 1/2"` (`/hardware_sets/6/component_lines/10`) and `8x34`
  (`/hardware_sets/7/component_lines/4`). Same code does not mean same
  orderable item.
- `25-R-L-NL` exit devices vary between `RHR` and `LHR` in the printed
  specification (`/hardware_sets/0/component_lines/1` and
  `/hardware_sets/43/component_lines/1`). This one-field difference may
  be commercially important.
- Four `Power Supply - By Security Contractor` lines lack a product code
  and stay four separate `UNRESOLVED` identities despite repeated wording.

All 90 extracted set quantity bases and all 731 printed units are NULL.
Every printed quantity is present. A versioned user-verified `PER_SET`
override changes the **effective** basis but does not supply a unit; a
numeric required takeoff still cannot be claimed without separate unit
evidence. The raw fields remain unchanged.
