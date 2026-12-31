-- ============================================================================
-- 02_register_fixture.sql — inspect fixture registration state
--
-- Fixture upload and byte verification are Python connector operations
-- (PUT/GET + SHA-256), NOT Snowsight steps. Register a fixture from the repo:
--
--   set -a; source airflow/.env; set +a
--   .venv/bin/python -m relationalisation register-fixture \
--     --artifact-id fixture_gold_bridgeport_v1
--
-- This worksheet inspects the result. Substitute your artifact id.
-- ============================================================================

use database BOOTCAMP;
use schema STUDENT_MOMO98_DIV8_REL_DEV;

-- Registry row: identity, provenance class, hash and the stage pointer.
select artifact_id, artifact_kind, source_kind, artifact_sha256, artifact_bytes,
       extraction_schema_version, stage_path, registered_by, registered_at
from EXTRACTION_ARTIFACT_REGISTRY
where artifact_id = 'fixture_gold_bridgeport_v1';

-- The staged object exists at the content-addressed path.
list @STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_FIXTURE_STAGE/40ddb40038f84422399938540229124406a8b43133a33d17e5a45b5bc30f6d71/;

-- Direct stage read proof: expect one JSON document and one array.
select count(*) as json_rows, count_if(is_array($1:hardware_sets)) as schedules
from @STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_FIXTURE_STAGE/40ddb40038f84422399938540229124406a8b43133a33d17e5a45b5bc30f6d71/hardware_schedule.json
    (file_format => 'STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_JSON');

-- Structural input cardinalities straight from the staged JSON.
select count(*) as hardware_set_count
from @STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_FIXTURE_STAGE/40ddb40038f84422399938540229124406a8b43133a33d17e5a45b5bc30f6d71/hardware_schedule.json
    (file_format => 'STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_JSON') s,
    lateral flatten(input => s.$1:hardware_sets) f;

select count(*) as opening_count
from @STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_FIXTURE_STAGE/40ddb40038f84422399938540229124406a8b43133a33d17e5a45b5bc30f6d71/hardware_schedule.json
    (file_format => 'STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_JSON') s,
    lateral flatten(input => s.$1:hardware_sets) st,
    lateral flatten(input => st.value:openings) o;

select count(*) as opening_group_count
from @STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_FIXTURE_STAGE/40ddb40038f84422399938540229124406a8b43133a33d17e5a45b5bc30f6d71/hardware_schedule.json
    (file_format => 'STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_JSON') s,
    lateral flatten(input => s.$1:hardware_sets) st,
    lateral flatten(input => st.value:opening_groups) g;

select count(*) as component_line_count
from @STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_FIXTURE_STAGE/40ddb40038f84422399938540229124406a8b43133a33d17e5a45b5bc30f6d71/hardware_schedule.json
    (file_format => 'STUDENT_MOMO98_DIV8_REL_DEV.RELATIONALISATION_JSON') s,
    lateral flatten(input => s.$1:hardware_sets) st,
    lateral flatten(input => st.value:component_lines) l;
