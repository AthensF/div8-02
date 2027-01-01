# Data engineering lessons from the Bridgeport hardware schedule

How can a SQL query turn **6 component lines into 2,100 rows** without
producing an error? And if a pipeline fails halfway through updating four
tables, what should the next person querying them see?

These were two different problems in this project. The first is about
**data modelling**: what does a row mean? The second is about **reliability**:
when is a new result safe to share?

The examples use the [Bridgeport gold JSON](../eval_set/bridgeport/v1.0_eval_bridgeport.json).
Gold means a curated reference for testing. It is not an input to extraction
or a set of rules every future project must satisfy.

## 1. Decide what one row means before writing SQL

Data engineers call this the **grain** of a table. Try finishing the sentence
"One row represents ..." without using a column name.

| Table | One row represents | Bridgeport gold |
|---|---|---:|
| `RAW_HW_SETS` | One hardware set occurrence in the document | 90 |
| `RAW_OPENINGS` | One tagged opening within a set | 426 |
| `RAW_OPENING_GROUPS` | One printed group within a set | 26 |
| `RAW_COMPONENT_LINES` | One printed component line within a set | 731 |

Look at **Heading #55**. It contains 25 openings, 14 groups and 6 component
lines. These are three sibling arrays, not three levels of a hierarchy.

```text
Heading #55
    +-- openings           25
    +-- opening_groups     14
    +-- component_lines     6
```

If you flatten all three arrays together, SQL pairs every opening with every
group and every line. That gives `25 * 14 * 6 = 2,100` combinations. Each
component line now appears **350 times**. Summing quantities here would
produce a plausible-looking but misleading takeoff.

This is **join fanout**. It can lose data too: Heading #85 has no tagged
openings, one group and three lines. An inner join through openings removes
that set entirely.

Our solution is four separate projections. Heading #55 contributes one set
row and `25 + 14 + 6 = 45` child rows across three tables. If a future report
needs one row per set, aggregate each child table to that grain *before*
joining. `DISTINCT` is not a general fix: two identical printed lines may
both be legitimate.

## 2. Follow one hinge from the PDF to a SQL row

The first component line of Heading #1 in the gold file reads:

```text
3 Standard Hinge T4A3386 5" x 4 1/2" C32D NRP C32D
```

| Question | Value | What it tells us |
|---|---|---|
| Where did the document say this? | `source_page_numbers = [3]` | Where to look in the PDF |
| Where is the object in the JSON? | `/hardware_sets/0/component_lines/0` | Which array elements to inspect |
| What was printed? | `quantity = 3`, `product_code = T4A3386` | Extracted values, not an order calculation |
| What is unknown? | `quantity_unit = null`, `quantity_basis = null` on the set | No basis for inventing a unit or multiplier |

The pointer uses **zero-based positions**. Heading #1 happens to be at
position 0; its business reference is the string `"1"`. Those are different
facts. A document can repeat a heading, skip a number or use leading zeros.

This distinction explains four identifiers that are easy to confuse:

| Identifier | Question it answers |
|---|---|
| `artifact_id` | Which registered input are we processing? |
| `artifact_sha256` | Are these the same bytes we verified? |
| `source_json_path` | Which occurrence within those bytes? |
| `run_id` | Which processing attempt produced this result? |

We use `(artifact_id, source_json_path)` as the occurrence key. To find the
hinge's enclosing set, remove `/component_lines/0` from its pointer and join
to `/hardware_sets/0` **in the same artifact**. Joining on the printed
reference alone could attach the hinge to two sets if that reference repeats.

The pointer is not a permanent product identity. If a new document inserts
a set at the beginning, positions can change. That is why a new artifact
gets its own identity rather than overwriting the old input.

## 3. Check the right kind of correctness

The gold file and the [full canonical prediction](../eval_run/bridgeport_full_90/artifacts/pred_full.json)
both contain **90 / 426 / 26 / 731** occurrences. Yet their first hinge's
`source.raw_text` differs:

```text
Gold:        3 Standard Hinge T4A3386 5" x 4 1/2" C32D NRP C32D
Prediction:  3|Standard Hinge|T4A3386 5" x 4 1/2" C32D NRP|C32D
```

A row count cannot detect that difference. Should relationalisation replace
the pipe characters with spaces? **No.** Its job is to preserve the artifact
it received. Whether the extraction represents the PDF correctly is a
different evaluation.

| Check | What it can establish | What it cannot establish |
|---|---|---|
| SHA-256 against a trusted recorded hash | The downloaded bytes match the registered file | The PDF was interpreted correctly |
| Pydantic validation | The input has the expected fields and types | Every printed item was captured |
| Counts and unique paths | The expected number of distinct occurrences is present | Every value is in the right row |
| Field comparison and reconstruction | The projected values, nulls, order and relationships match this input | A business decision based on them is correct |

Reconstruction exposed a real bug during development: sorting pointer strings
put `/10` before `/2`. The small example passed, but the full document did
not. Sorting by numeric **ordinal** within each positional parent fixed it.
SQL tables have no guaranteed read order, so store the positions and use
`ORDER BY` when the order matters.

## 4. Give each tool a clear job

The staged JSON is the source of truth for the input. The artifact registry
holds the pointer, hash and provenance. A separate run table records each
attempt. Registering a file once and processing it twice should therefore
produce **one registration and two run records**.

| Tool | Responsibility here |
|---|---|
| Versioned [SQL DDL](../schemas/relational/v1.0.0/) | Define the six durable tables, including types and nullability |
| [dbt](../dbt/models/raw/) | Transform nested JSON into four run-specific candidate tables and test them |
| [Python](workflow.py) | Verify bytes, independently check the projection, and coordinate publication |
| [Airflow](../airflow/dags/div8_relationalisation.py) | Schedule the steps in dependency order and expose task state and logs |

The distinction between **materialisation** and **ownership** matters. dbt
can build a table without owning the definition of the table that consumers
query. We give each run its own transient candidate tables so separate
sessions can inspect the same rows. A temporary table would disappear with
its session. A transient table survives the session and needs explicit cleanup.

## 5. Make failure a design input

Imagine run A is visible and run B starts. With **Write-Audit-Publish** (WAP),
readers keep seeing A while B is being prepared.

1. **Write:** dbt builds B's four candidate tables, leaving A untouched.
2. **Audit:** dbt tests and an independent Python comparison check B against
   its verified input. The audit receipt identifies the exact rows that passed.
3. **Publish:** the [publisher](publish.py) rechecks that evidence, runs four
   `MERGE` statements, verifies the resulting rows and marks B successful
   inside one transaction. One `COMMIT` makes those changes visible together.

| Failure in run B | Expected behaviour | Why |
|---|---|---|
| Fourth dbt model fails | A remains visible | Publication never started |
| Audit fails or a candidate changes after audit | A remains visible | The publisher has no valid approval for those exact rows |
| Fourth `MERGE` fails | A remains visible | `ROLLBACK` undoes the first three writes |
| Client loses its connection just after `COMMIT` | Check durable state before retrying | The database may already have committed B |

The first and third cases look identical to readers but test different
guarantees. The first tests **gating**; the third tests **atomicity**.
Failure status is recorded *after* rollback, otherwise the rollback could
erase the evidence of failure too.

**Idempotency** means reprocessing the same input does not duplicate its
published occurrences. The new successful run ID can change, and history
grows, while the hinge still appears once. **Concurrency** is a separate
problem: two writers could both think they are first. This pilot uses a
shared local lock and a durable running record. A local file lock does not
coordinate independent worker machines.

## 6. Try it yourself, without Snowflake

From the repository root, predict the output before running this read-only
exercise. It uses only Python's standard library.

```sh
python3 - <<'PY'
import json
from pathlib import Path

path = Path("eval_set/bridgeport/v1.0_eval_bridgeport.json")
sets = json.loads(path.read_text(encoding="utf-8"))["hardware_sets"]
heading = sets[54]
print(heading["hardware_set_label"])
print([len(heading[k]) for k in ("openings", "opening_groups", "component_lines")])
print("Actual component lines:", sum(len(s["component_lines"]) for s in sets))
print("Opening-line pairs:", sum(len(s["openings"]) * len(s["component_lines"]) for s in sets))
print("Sets lost by an inner join to openings:", sum(not s["openings"] for s in sets))
PY
```

You should see Heading #55, `[25, 14, 6]`, **731** lines, **3,045**
opening-line pairs, and **6** sets lost. The 3,045 count only joins two
arrays across the whole document. It is a count of pairs, not a count of
components. Neither number tells you how many hinges to buy.

Next, read [the failure tests](../tests/relationalisation/test_wap.py).
Why compare the full before-and-after rows instead of just the totals?
Imagine three tables acquired B's `run_id` while the fourth still showed A.
Every count could be correct and the publication would still be broken.

## 7. Separate extraction facts from takeoff interpretation

A printed quantity is evidence, but it is not automatically a required
purchase quantity. In canonical Bridgeport every one of the **731** component
lines has a printed quantity, yet all **731** quantity units are NULL and all
**90** hardware-set quantity bases are NULL. Treating the missing unit as
`EA` would look convenient and would be wrong: the warehouse would convert a
missing fact into an invented fact.

The mart therefore separates three questions:

| Question | V1 answer |
|---|---|
| What did the artifact say? | Preserve it in the published raw occurrence rows |
| What does a verified person say the printed basis or unit means? | Record it as a complete, immutable `TAKEOFF_CONFIG` revision with actor, reason and digest |
| What can be calculated conservatively? | Publish `COMPLETE`, `PARTIAL` or `UNKNOWN` in the component summary |

We initially had evidence only for `PER_SET`, which would leave the takeoff
NULL/`UNKNOWN` without a unit. The Bridgeport reviewer later confirmed that
the printed quantities count individual items, so the reviewed configuration
explicitly sets both `PER_SET` and `EA`. That means a straight sum of each
printed line once, by component identity. It changes neither the raw values
nor the clustering rule. The revision hash lets a consumer identify exactly
which interpretation produced a row.

### Identity is stronger than a product code—and weaker than proof

A product code is useful evidence, but it is not a universal product key.
Bridgeport's code `8400` appears on kick plates with different sizes and
specifications. Code `25-R-L-NL` appears in similar exit devices whose
specifications differ by `RHR`/`LHR` handing. Those rows are close review
candidates, not automatic duplicates.

V1 uses a deliberately narrow rule:

- a non-NULL product code plus the exact description, manufacturer,
  specification, size and finish forms one artifact-scoped `PROVISIONAL`
  identity;
- a NULL product code forms one `UNRESOLVED` identity per line occurrence;
- `MODEL_BACKED` is reserved for a future approved mapping and is never
  emitted by guessing.

That rule produces 120 coded exact-tuple identities and 52 unresolved
occurrence identities for the canonical Bridgeport artifact. It also leaves
100 singleton identities. The singleton report is a review tool, not a merge
machine: repeated uncoded “Power Supply - By Security Contractor” lines may
or may not be interchangeable products, so they remain separate.

The [Bridgeport singleton audit](../marts/IDENTITY_REVIEW_BRIDGEPORT.md)
showed why we prefer **under-clustering to over-clustering** in V1:

| Reviewed pair | What the review tells us |
| --- | --- |
| `RX-MEL-24-R-C ... LHR ... CON 965 x 2147 Door` vs `... 965 x 2134 Door` | The reviewer judged the hinge hardware equivalent: the door height affects hinge position, not the hinge itself. The exact-tuple rule keeps the lines separate, an example of under-clustering. |
| `24-R L 630 RHR 4' LENGTH 965 x 2147 Door` vs `... 965 x 2134 Door` | The reviewer identified different-size sweeps for the two doors. The separation is intentional even though the same kind of dimension difference appears in the text. |

These are review judgments, not edits to the canonical descriptions or
identity mappings. Handing (`LHR` vs `RHR`) likewise needs component-specific
review: it may be installation context for one item and identify a different
orderable part for another. Don't strip dimensions or handing globally.
Separate rows preserve the evidence and can be grouped later; a mistaken
merge makes the variants harder to find. Future semantic extraction could
separate orderable attributes from door and installation context, but no
upstream extraction or V1 identity rules change for this run.

### Partial does not mean complete

A component can have some computable contributions and some unknown ones.
For example, two compatible `EA`/`PER_SET` lines with quantities `3` and
NULL produce `takeoff_quantity = 3` and `quantity_status = PARTIAL`: three
is a known subtotal, not the full requirement. If nothing is computable, the
quantity is NULL/`UNKNOWN`, never zero.

Missing units are their own bucket. `EA` and `each` remain separate until a
versioned equivalence rule exists, and no unit conversion is implicit.
`PER_OPENING` uses only individually enumerated openings of the positional
parent; opening groups are diagnostic and are never expanded as multipliers.
The positional JSON pointer, not a repeated hardware-set label, is the safe
parent key.

### Configuration changes interpretation, not extraction

Activating a config revision must not rerun extraction, canonicalisation or
raw publication. It creates a new deterministic mart event against the
already successful raw owner. Raw success and config activation stay durable
even if Airflow is unavailable; a later reconciler compares the current raw
owner and active revision with deterministic run IDs and retries delivery.
A stale event revalidates both before building and again before publication.

The mart has the same two-table visibility problem as raw WAP but a different
implementation detail: Snowflake's read-committed visibility is per statement,
so checking input ownership before a transaction is not enough. The publisher
checks again after its write lock is acquired. That prevents an older queued
build from overwriting a newer committed projection while still allowing a
newer event to correct an in-flight build afterwards.

Offline compilation and DuckDB drills prove the logic and failure branches,
not warehouse privileges or Snowflake execution. Those remain part of the
separate live approval gate in [the mart runbook](../marts/README.md).

## What we have proved so far

The offline suite checked fixture reconstruction and exercised the publication
transaction in DuckDB with simulated stage and dbt inputs. The dbt SQL compiled,
and the Airflow DAGs imported. These are useful but different kinds of evidence:
compilation is not a warehouse execution, and importing a DAG is not a DAG run.

The component mart implementation extends that evidence rather than replacing
it: its offline tests cover exact identities, partial quantities, immutable
config activation, candidate publication, rollback, stale input and lost commit
acknowledgements. The live schema, grants, config activation and scheduler
triggers remain separate operational decisions.

### What the live mart run added

The first live dbt compile passed, but Snowflake rejected the dimension
materialisation with `Unsupported subquery type cannot be evaluated`.
The shared scope query had nested correlated checks. Aggregating the pinned
raw counts and active config revision before joining preserved the ownership,
cardinality and revision checks and worked on Snowflake. No mart rows were
published by the failed attempt.

The retry published both marts from the same raw run and activated config.
All four live dbt tests passed and the Snowflake worksheet confirmed 172
complete EA facts covering 731 occurrences. Their summed quantity matched
the raw printed sum of 23,363, with extracted basis and unit fields still
NULL. This establishes live materialisation and reconciliation for this
artifact, not a live rollback or Airflow delivery test. The
[mart runbook](../marts/README.md#verified-live-result) links to the checks
and records the exact run and revision.
