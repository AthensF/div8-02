# Project: Division 08 Hardware Schedule Extraction
# Assignment: V1 Extraction Contract and Reference Dataset
# Repository: AthensF/div8-01

## 1. Background and business objective

We are building a data engineering pipeline that transforms
unstructured construction project manuals and hardware schedules
into structured data for Division 08 (Openings).

The ultimate business objective is to support the pre-award
construction takeoff process, particularly for door and hardware
suppliers preparing quotations.

The broader architecture will eventually involve:

- Snowflake for document storage and structured data.
- PyMuPDF for lightweight document preprocessing.
- PyMuPDF4LLM for layout-aware Markdown generation.
- LLMs for semantic extraction.
- Pydantic for extraction contracts and validation.
- Airflow for orchestration.
- dbt or SQL for downstream normalization and transformation.

This assignment focuses exclusively on the extraction contract
and the generation of a reference dataset against which future
semantic extraction implementations can be evaluated.

Before implementation, inspect the existing repository structure,
README, AGENTS.md and relevant code. Follow existing conventions
where applicable.

## 2. Objectives

Produce the following:

1. A modular, versioned Pydantic extraction contract.
2. Machine-readable JSON Schemas generated from Pydantic.
3. Candidate ground-truth JSON extracted from supplied PDFs.
4. A validation utility for the generated JSON files.
5. An annotation manifest and record of ambiguous cases.
6. Documentation describing extraction rules and assumptions.
7. Automated tests covering the extraction contract.

Use Python and Pydantic v2.

The initial schema version is 1.0.0.

## 3. Core design principles

### 3.1 Extract first, normalize later

The objective is to faithfully capture information contained
in the source document.

Do not perform unnecessary business transformations, enrichment,
catalog matching, classification or calculations.

Examples:

- Preserve "1.5HR" rather than converting it to 90 minutes.
- Preserve manufacturer abbreviations such as HA and IVE.
- Preserve opening identifiers as strings, including leading zeros.
- Preserve original product codes and punctuation.
- Preserve source spelling mistakes.
- Do not calculate total hardware quantities.
- Do not infer missing manufacturers from product knowledge.
- Do not classify components into a controlled taxonomy.

Semantic interpretation is permitted where necessary to identify
entities, fields and their explicitly supported relationships.

### 3.2 Strict schema, sparse data

All defined JSON keys must be present.

Attributes absent from the source should be explicitly null.

An absent key and an explicit null are different outcomes.

Do not populate missing attributes merely to improve completeness.

A hardware schedule may identify an opening solely by its door tag.
This is a valid extraction.

Use empty arrays when no child records are present in a completely
reviewed source block. Incomplete or unreadable blocks must be
flagged separately.

### 3.3 Source traceability

Every hardware set, opening and component line must be traceable
to supporting evidence in the source PDF.

Use original PDF page numbers, starting at 1.

Do not use the page index within a Markdown excerpt or a printed
section-relative page number as the PDF page number.

### 3.4 Modular schema composition

V1 will use a single nested LLM extraction call per hardware set.

However, design the Pydantic models so that we can subsequently
experiment with three independent extraction calls:

1. Hardware set attributes.
2. Openings.
3. Component lines.

Do not tightly couple the three entity models in a way that
prevents independent schema generation or evaluation.

## 4. Domain model and grain

The source hierarchy is:

Hardware Schedule
    Hardware Set
        Hardware Set Attributes
        Openings[]
        Component Lines[]

The grain of each entity is:

- Hardware Set: one explicitly identified hardware set.
- Opening: one explicitly identified opening within a set.
- Component Line: one logical component line as listed in a set.

A pair of door leaves can represent one opening.

A component line is distinct from a master product catalog record.

Do not deduplicate components across sets or consolidate repeated
component lines within a set.

## 5. Pydantic models

Implement the following reusable models.

Use a common base model with extra fields forbidden.

All fields below are required keys. A nullable field must accept
None without silently supplying a default when the key is absent.

### 5.1 Source

| Field          | Type             | Nullable |
|----------------|------------------|----------|
| page_numbers   | list[int]        | No       |
| raw_text       | str              | No       |

Requirements:

- page_numbers must contain at least one positive integer.
- Preserve source order without duplicate page references.
- raw_text must contain supporting source evidence.
- Whitespace normalization is permitted.
- Preserve meaningful punctuation, codes and line breaks.
- Do not paraphrase source evidence.

### 5.2 Dimensions

| Field          | Type             | Nullable |
|----------------|------------------|----------|
| width          | int or float     | Yes      |
| leaf_widths    | list[number]     | Yes      |
| height         | int or float     | Yes      |
| thickness      | int or float     | Yes      |
| unit           | str              | Yes      |
| raw_text       | str              | No       |

Examples:

Single door:

{
  "width": 914,
  "leaf_widths": null,
  "height": 2134,
  "thickness": 44,
  "unit": null,
  "raw_text": "914 x 2134 x 44"
}

Paired doors:

{
  "width": null,
  "leaf_widths": [965, 965],
  "height": 2147,
  "thickness": 50,
  "unit": null,
  "raw_text": "965, 965 x 2147 x 50"
}

Do not calculate aggregate widths from leaf widths.

Only populate measurement units when supported by the source
document. Do not assume units solely from numerical magnitude.

Preserve irregular dimensional expressions in raw_text when
structured interpretation is ambiguous.

### 5.3 Opening

| Field              | Type             | Nullable |
|--------------------|------------------|----------|
| opening_tag        | str              | No       |
| hardware_set_refs  | list[str]        | No       |
| description        | str              | Yes      |
| opening_type       | str              | Yes      |
| handing            | str              | Yes      |
| dimensions         | Dimensions       | Yes      |
| door_material      | str              | Yes      |
| frame_material     | str              | Yes      |
| notes              | str              | Yes      |
| source             | Source           | No       |

Extraction rules:

- Preserve identifiers exactly, including punctuation,
  capitalization and leading zeros.
- Expand explicitly grouped opening tags into individual records.
- Do not invent opening tags from an anonymous quantity.
- Preserve shared attributes when their applicability is clear.
- Do not infer handing or materials from component products.
- Do not include a quantity field.
- Do not include a fire-rating field at opening level in V1.
- Flag opening-specific fire-rating exceptions for review.
- hardware_set_refs must include the enclosing hardware set.
- Preserve additional set references only when explicitly supported.
- Use SINGLE, PAIR, DOUBLE or OTHER for clearly identified opening
  types, otherwise null. Document this limited structural mapping.

### 5.4 ComponentLine

| Field                  | Type             | Nullable |
|------------------------|------------------|----------|
| hardware_set_ref       | str              | No       |
| quantity               | int or float     | Yes      |
| quantity_unit          | str              | Yes      |
| component_description  | str              | Yes      |
| manufacturer           | str              | Yes      |
| product_code           | str              | Yes      |
| product_specification  | str              | Yes      |
| size                   | str              | Yes      |
| finish                 | str              | Yes      |
| provided_by            | str              | Yes      |
| notes                  | str              | Yes      |
| source                 | Source           | No       |

Extraction rules:

- One object per logical source component line.
- Preserve the quantity exactly as stated.
- Do not multiply or divide quantities by opening counts.
- Preserve the source description, including its original wording.
- Use component_description, not component_type.
- Preserve the complete product specification even when individual
  attributes have been extracted.
- Identify the primary product code where unambiguous.
- Preserve additional product references in product_specification.
- Preserve size as a string.
- Preserve original finish and manufacturer codes.
- Do not resolve manufacturer codes into company names.
- Capture explicit supplier or trade responsibilities in provided_by.
- Preserve repeated component lines.
- Associate wrapped continuation text with its logical source line.
- Allow component_description to be null when its source column
  is blank.
- Do not turn general operational notes into component lines.
- Do not infer component dimensions from dimensions explicitly
  describing the associated door.

### 5.5 HardwareSetAttributes

| Field                   | Type             | Nullable |
|-------------------------|------------------|----------|
| hardware_set_ref        | str              | No       |
| hardware_set_label      | str              | No       |
| description             | str              | Yes      |
| fire_rating_raw         | str              | Yes      |
| quantity_basis          | enum             | Yes      |
| operational_description | str              | Yes      |
| notes                   | str              | Yes      |
| source                  | Source           | No       |

Allowed quantity_basis values:

- PER_OPENING
- PER_SET
- null

Extraction rules:

- Preserve original set identifiers.
- Preserve full heading labels.
- Examples of valid labels include:
    Heading #8
    Set #AL 01
    Hardware Group No. 05A
- Store fire ratings as original strings.
- Do not introduce fire_rating_minutes.
- Capture shared operational requirements.
- Preserve general instructions and set-level notes.
- Populate quantity_basis only when supported by explicit source
  language or an applicable documented schedule convention.
- "Each to have:" supports PER_OPENING.
- Apparent numerical patterns alone are insufficient.
- Flag mixed or conflicting quantity bases for review.
- Source evidence should cover the hardware set, including its
  associated openings and component lines.

### 5.6 HardwareSet

Compose the nested hardware set model using the independently
defined models.

Conceptually:

class HardwareSet(HardwareSetAttributes):
    openings: list[Opening]
    component_lines: list[ComponentLine]

### 5.7 HardwareSchedule

class HardwareSchedule(BaseModel):
    hardware_sets: list[HardwareSet]

This is the document-level output contract.

HardwareSet is the intended future per-call output contract.

Also provide independent collection wrappers for Opening and
ComponentLine to support future extraction experiments.

Generate machine-readable JSON Schemas for both the nested and
independent contracts from the Pydantic definitions.

Do not maintain manually duplicated JSON Schema definitions.

## 6. Cross-entity validation

Implement deterministic validation for:

- Component line hardware_set_ref matches its enclosing set.
- Opening hardware_set_refs includes its enclosing set.
- Required identifiers are non-empty.
- Source page references are positive.
- Page references exist within the source PDF when available.
- Child evidence is covered by the parent source pages.
- Unexpected fields are rejected.
- Required but missing keys are rejected.
- Explicit null values are accepted for nullable attributes.

Distinguish structural validation errors from review warnings.

For example, repeated hardware set identifiers, duplicate opening
tags, ambiguous product codes or unusual quantities may warrant
review without automatically being invalid.

Do not silently repair or discard conflicting source information.

## 7. Candidate ground-truth generation

The user will supply original construction PDFs.

For each supplied document:

1. Identify the relevant hardware schedule section.
2. Identify hardware set boundaries.
3. Inspect original PDF pages and their visual layout.
4. Extract hardware set attributes.
5. Extract explicitly identified openings.
6. Extract all associated component lines.
7. Capture appropriate source evidence.
8. Validate the output against the Pydantic models.
9. Record ambiguities in a separate review file.
10. Reconcile extracted records against the visible source.

Use PDF text extraction and rendering tools as appropriate.

Work from the original PDF when producing reference annotations,
independently of the future production Markdown extraction pipeline.

Do not pass the document through the production semantic parser
and automatically designate its predictions as ground truth.

Use page rendering to check column boundaries, wrapped lines,
shared attributes and ambiguous reading order.

For long documents, work in manageable batches with a coverage
ledger so that pages and hardware sets are not silently omitted.

Do not claim complete coverage of a document unless it has been
verified.

If a PDF contains only part of a larger schedule, explicitly
record that limitation.

## 8. Initial pilot documents

When supplied, prioritize these three documents.

### Bridgeport

Known characteristics:

- Hardware sets identified by "Heading #".
- Multiple openings can share one hardware set.
- Shared dimensions and fire-rating expressions.
- Product specifications contain embedded attributes.
- Some component descriptions are blank.
- Some sets span multiple pages.
- Some component lines include subcontractor responsibilities.

Reference checkpoints for the previously reviewed PDF version:

- PDF page 3, Heading #1, opening 101.
- PDF page 4, Heading #2, opening 101A, 20 component lines.
- PDF page 6, Heading #8, openings 107 and 142,
  six component lines, fire rating "1.5HR".

Verify these checkpoints against the supplied PDF rather than
hardcoding them as extraction logic.

### Gerrard Shelter

Known characteristics:

- Hardware sets identified by "Set #".
- Grouped opening tags.
- Sparse opening attributes.
- Manufacturer abbreviations.
- Operational descriptions.
- Explicit responsibilities assigned to other trades.

Reference checkpoint:

- PDF page 19, Set #AL 01.
- Opening tags D101A, D149A and D153A.
- Continuous hinge specification "780-112HD x LAR EPT Prep".

### Hagerstown Community College

Known characteristics:

- Hardware sets identified by "Hardware Group No."
- Explicit component quantities and units.
- Dedicated manufacturer columns.
- Explicit "Each to have:" quantity basis.
- Large project manual containing unrelated specification sections.

Reference checkpoint:

- PDF page 402, Hardware Group No. 05A.
- Opening tags 150, 180, 181 and 182.
- Hinge quantity 3, unit EA, manufacturer IVE.
- Product specification "5BB1 4.5 X 4.5".
- Quantity basis PER_OPENING.

Source documents may differ in revision or pagination.
Treat the supplied documents as authoritative.

## 9. Expected directory structure

Adapt to existing repository conventions where necessary.

schemas/
    v1/
        models.py
        hardware_schedule.schema.json
        hardware_set.schema.json
        hardware_set_attributes.schema.json
        opening.schema.json
        openings.schema.json
        component_line.schema.json
        component_lines.schema.json

ground_truth/
    bridgeport/
        hardware_sets.json
        annotation_manifest.json
        review_issues.json
    gerrard/
        hardware_sets.json
        annotation_manifest.json
        review_issues.json
    hagerstown/
        hardware_sets.json
        annotation_manifest.json
        review_issues.json

scripts/
    generate_schemas.py
    validate_ground_truth.py
    summarize_ground_truth.py

tests/
    test_models.py
    test_relationships.py
    test_ground_truth.py

docs/
    extraction_contract_v1.md
    annotation_guidelines.md

Keep source PDFs in the project's existing data location.

Avoid unnecessarily committing large source PDFs or duplicating
them in Git.

## 10. Annotation manifest

Maintain pipeline and annotation metadata separately from the
business extraction schema.

Example structure:

{
  "document_name": "bridgeport",
  "source_filename": "...",
  "source_sha256": "...",
  "schema_version": "1.0.0",
  "annotation_method": "AI_ASSISTED",
  "review_status": "PENDING_HUMAN_REVIEW",
  "schedule_page_numbers": [],
  "pages_reviewed": [],
  "hardware_set_count": 0,
  "opening_count": 0,
  "component_line_count": 0,
  "review_issue_count": 0,
  "coverage_status": "PARTIAL"
}

Populate derived counts programmatically.

Use explicit coverage and review statuses.
Never declare annotations human-verified without actual human
review.

## 11. Review issues

Maintain a separate file for ambiguities and source limitations.

Example:

{
  "review_issues": [
    {
      "hardware_set_ref": "8",
      "entity": "hardware_set",
      "field": "quantity_basis",
      "page_numbers": [6],
      "issue_type": "AMBIGUOUS_QUANTITY_BASIS",
      "source_evidence": "6 Standard Hinge",
      "explanation": "The heading lists two openings but does not explicitly establish the quantity basis.",
      "resolution_status": "OPEN"
    }
  ]
}

Other potential review categories:

- AMBIGUOUS_PRODUCT_CODE
- MISSING_COMPONENT_DESCRIPTION
- UNIDENTIFIED_OPENING
- AMBIGUOUS_SET_BOUNDARY
- MULTIPAGE_CONTINUATION
- CONFLICTING_SOURCE_VALUES
- UNSUPPORTED_DIMENSION_FORMAT
- OPENING_SPECIFIC_FIRE_RATING
- POSSIBLE_DUPLICATE
- UNREADABLE_SOURCE

Do not automatically flag every legitimate null value as an issue.

## 12. Testing requirements

Include automated tests for:

- Valid nested JSON.
- Independent model validation.
- Missing required attributes.
- Explicit null handling.
- Unexpected attributes.
- Leading zeros in identifiers.
- Alphanumeric hardware set identifiers.
- Paired door leaf widths.
- Grouped openings.
- Duplicate component lines.
- Blank component descriptions.
- Multiline product specifications.
- Missing or incorrect parent references.
- Hardware sets spanning multiple pages.
- Empty child arrays.
- Raw fire-rating preservation.
- Preservation of manufacturer abbreviations.
- JSON Schema regeneration consistency.

Validation should be executable locally without requiring
Snowflake credentials, an LLM API key or an Airflow environment.

## 13. Reporting requirements

Provide a summary for each processed document containing:

- Number of PDF pages.
- Hardware schedule page range(s).
- Number of hardware sets.
- Number of opening records.
- Number of distinct opening tags.
- Number of component lines.
- Number of validation errors.
- Number of review issues.
- Field-level non-null percentages.
- Coverage limitations.
- Examples of information that cannot be represented adequately
  by the current schema.

Clearly distinguish field completeness from extraction accuracy.

Passing Pydantic validation is not evidence of factual correctness.

## 14. Future evaluation considerations

This dataset will eventually support experiments comparing:

A. Single-call nested extraction.
B. Single-call extraction into independent collections.
C. Three specialized extraction calls with shared source context.

Keep reference annotations suitable for independent assessment of:

- Hardware set attributes.
- Opening extraction.
- Component line extraction.
- Parent-child relationships.
- Record completeness.
- Source grounding.
- Hallucination and omission.

The nested hardware_sets.json should remain the canonical
reference artifact for V1.

Independent entity datasets should be reproducible from the
canonical artifact without manual duplication.

Do not implement the full evaluation framework in this assignment.

## 15. Out of scope

Do not implement:

- Production LLM API integration.
- Airflow DAGs.
- Snowflake DDL or stored procedures.
- dbt models.
- Manufacturer catalog enrichment.
- Component entity resolution.
- Product classification.
- Pricing or quoting calculations.
- Fire-rating normalization.
- Training or fine-tuning.

Do not introduce paid API dependencies for this assignment without
explicit approval.

## 16. Implementation sequence

Phase 1:
Inspect the repository and propose the implementation plan.
Identify any unresolved schema ambiguities.

Phase 2:
Implement the Pydantic contracts, schema generation utilities,
documentation and unit tests.

Phase 3:
Generate a small pilot of approximately three representative
hardware sets per available PDF, including challenging examples.

Phase 4:
Report pilot findings, structural limitations and proposed schema
changes before scaling annotation to the full corpus.

Phase 5:
Following pilot review, generate complete candidate reference
datasets and coverage reports.

If the source PDFs are unavailable, complete all work that is
independent of them and identify the files required for the
remaining phases.

## 17. Definition of done

The assignment is complete when:

- The extraction contracts are implemented and versioned.
- Independent and nested JSON Schemas are generated.
- The models can be reused across future inference strategies.
- Automated validation tests pass.
- Candidate reference JSON exists for the agreed source scope.
- Extracted records contain traceable source evidence.
- Parent-child relationships are validated.
- Ambiguities and coverage limitations are documented.
- Validation and summary commands are documented and reproducible.
- No business normalization has been silently introduced.
- Changes are summarized with explicit assumptions, limitations
  and recommendations for the next phase.

Prioritize correctness, traceability, reproducibility and
maintainability over unnecessary architectural complexity.