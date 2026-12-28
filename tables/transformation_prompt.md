# Division 08 — Relational Transformation of Semantic Parser Output

## Objective

Transform the nested JSON output from our Division 08 semantic parser into a relational data model consisting of four tables, organised into three functional groups:

1. Hardware sets.
2. Openings.
3. Component lines and components.

I will provide the JSON file as the input.

This is a deterministic data transformation task, not an additional LLM extraction task.

## 1. Inspect the input

Before implementation, inspect:

- The supplied JSON file.
- The existing Pydantic schemas.
- The repository's existing naming conventions and data models.
- Any existing project, document and extraction run identifiers.

Establish the actual JSON structure, relationships, field definitions and entity grains.

Use the existing extraction contract as the source of truth. Do not invent attributes or infer information that is not present in the source data.

## 2. Define the target tables

### Table A — `hardware_sets`

**Grain:** One row per hardware set within its project and schedule context.

Include:

- A unique hardware set primary key.
- The original hardware set identifier.
- Project and document references.
- Hardware set descriptive attributes.
- Source citations.
- Extraction run metadata, where available.

Hardware set identifiers must not be assumed to be globally unique across projects or documents.

### Table B — `openings`

**Proposed grain:** One row per identifiable physical opening.

Include:

- A unique opening primary key.
- The original opening identifier.
- Foreign key to the associated hardware set.
- Opening-specific attributes.
- Source citations.
- Extraction run metadata, where available.

If a source record contains several explicitly identified openings, expand them into separate rows.

For example, a hardware set referencing doors A101, A102 and A103 should produce three opening records referencing the same hardware set.

However, if the source describes a grouped quantity without individual opening identifiers, do not fabricate identifiers or physical opening records. Identify how such records should be represented and flag this as a modelling decision.

Check whether the data supports an opening belonging to multiple hardware sets. If it does, propose an appropriate relationship model rather than forcing a one-to-many relationship.

### Table C — `component_lines`

**Grain:** One row per component line within a hardware set.

Include:

- A unique component line primary key.
- Foreign key to the hardware set.
- Foreign key to the component.
- Quantity.
- Unit of measure, where available.
- Line-specific requirements and attributes.
- Original line ordering, where available.
- Source citations.
- Extraction run metadata.

Preserve legitimate duplicate component lines.

Do not aggregate component lines prematurely.

Do not multiply component quantities by opening quantities. Preserve the quantity and quantity basis as represented in the source.

### Table D — `components`

**Proposed grain:** One row per distinct component specification.

Potential attributes include:

- Component primary key.
- Component type.
- Description.
- Manufacturer.
- Model or product number.
- Finish.
- Dimensions.
- Other product-defining attributes supported by the source schema.

Establish appropriate rules for identifying distinct components.

A product number alone may not uniquely identify a component if finishes, dimensions or other specifications differ.

Do not merge components based solely on similar descriptions. Where component identity cannot be established confidently, preserve separate records rather than introducing false matches.

Document which attributes belong to the component itself and which belong to the component line or its application within a hardware set.

## 3. Primary keys and relationships

Define and document:

- Primary keys.
- Foreign keys.
- Natural keys.
- Surrogate keys, where appropriate.
- Uniqueness constraints.
- Relationship cardinalities.
- Identifier scope across projects, documents and extraction runs.

Prefer reproducible identifiers where possible, so running the transformation twice on the same input produces consistent results.

Do not silently overwrite records from different extraction runs or document revisions.

## 4. Transformation architecture

Implement the transformation as an independent module downstream of the semantic parser.

Suggested functional boundaries:

- `load_extraction()`
- `validate_extraction()`
- `transform_hardware_sets()`
- `transform_openings()`
- `transform_component_lines()`
- `resolve_components()`
- `validate_relationships()`
- `export_tables()`

These function names are suggestions. Follow existing repository conventions where applicable.

The transformation should work independently of the LLM provider, model and extraction strategy.

It should be capable of processing both gold-standard JSON and predicted JSON, provided they follow the same extraction contract.

Do not modify the original JSON or existing semantic parser.

## 5. Data quality and reconciliation

Implement validation checks for:

- Primary key uniqueness and non-nullability.
- Foreign key integrity.
- Orphaned records.
- Unexpected duplicate records.
- Preservation of original hardware set identifiers.
- Preservation of component quantities.
- Opening expansion and grouped opening reconciliation.
- Completeness of source citations.
- Component identity and deduplication rules.

Compare the original JSON against the transformed tables to reconcile:

- Hardware set counts.
- Opening reference counts.
- Identifiable opening counts.
- Grouped opening quantities.
- Component line counts.
- Component quantities, using comparable quantity definitions.
- Distinct component counts.

Explain any difference between the input and output counts.

No records should be silently dropped.

## 6. Deliverables

Produce:

1. The four relational datasets, initially as CSV files.
2. Snowflake-compatible DDL defining the target tables and their column types.
3. The reusable Python transformation module.
4. An entity relationship diagram.
5. A data dictionary documenting each column, its source, data type and transformation rule.
6. A validation and reconciliation report.
7. Automated tests covering the transformation and relationship logic.
8. a report providing summary stats for each table, e.g. X openings, X components etc.

Do not deploy tables into Snowflake or introduce Airflow orchestration at this stage.

## 7. Implementation sequence

Before writing code, present:

1. Your understanding of the supplied JSON structure.
2. The proposed grain of each table.
3. The proposed column definitions and data types.
4. The primary and foreign key strategy.
5. The component identity and deduplication strategy.
6. Any unresolved modelling decisions.
7. A sample of how one actual hardware set from the supplied JSON would appear across all four tables.

Wait for my approval of the proposed data model before proceeding with implementation.