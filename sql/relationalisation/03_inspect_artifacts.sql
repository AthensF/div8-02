-- ============================================================================
-- 03_inspect_artifacts.sql — artifact registry, lineage and staged JSON
-- Substitute <artifact_id> / hashes as needed.
-- ============================================================================

use database BOOTCAMP;
use schema STUDENT_MOMO98_DIV8_REL_DEV;

-- All registered artifacts, newest first.
select artifact_id, artifact_kind, source_kind, parent_artifact_id,
       artifact_sha256, raw_artifact_sha256, extraction_schema_version,
       rules_version, extraction_id, prompt_version, provider, model,
       artifact_bytes, registered_by, registered_at
from EXTRACTION_ARTIFACT_REGISTRY
order by registered_at desc;

-- Canonical artifacts and their raw parents.
select c.artifact_id as canonical_artifact_id,
       c.artifact_sha256 as canonical_sha256,
       c.rules_version,
       c.canonical_derivation_id,
       p.artifact_id as raw_artifact_id,
       p.artifact_sha256 as raw_sha256,
       p.extraction_id
from EXTRACTION_ARTIFACT_REGISTRY c
join EXTRACTION_ARTIFACT_REGISTRY p
  on p.artifact_id = c.parent_artifact_id
where c.artifact_kind = 'canonical';

-- Upstream publication status for document artifacts (read-only reference
-- into the extraction-owned schema; requires no write access there).
select r.extraction_id, r.status, r.error_code, r.schema_version, r.prompt_version,
       r.provider, r.model, r.stage_path is not null as has_stage_path,
       r.finished_at
from BOOTCAMP.STUDENT_MOMO98_DIV8.SEMANTIC_EXTRACTION_REGISTRY r
where r.extraction_id in (
    select extraction_id from EXTRACTION_ARTIFACT_REGISTRY where extraction_id is not null
);

-- Inspect the first set of the approved gold fixture, with empty-array counts.
select st.index as set_ordinal, st.value:hardware_set_ref as set_ref,
       array_size(st.value:openings) as openings, array_size(st.value:opening_groups) as groups_in_set,
       st.value:source as evidence
from @STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_FIXTURE_STAGE/40ddb40038f84422399938540229124406a8b43133a33d17e5a45b5bc30f6d71/hardware_schedule.json
    (file_format => 'STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_JSON') s,
    lateral flatten(input => s.$1:hardware_sets) st
order by st.index;
