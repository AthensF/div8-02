import { getDagRun, type AirflowDagRun } from "./airflow";
import { snowflakeQuery } from "./snowflake";

export const ORCHESTRATOR = "div8_frontend_takeoff";
export const MART = "BOOTCAMP.STUDENT_MOMO98_DIV8_MART_DEV";
export const RAW = "BOOTCAMP.STUDENT_MOMO98_DIV8_REL_DEV";
const EXTRACTION_REGISTRY = "BOOTCAMP.STUDENT_MOMO98_DIV8.SEMANTIC_EXTRACTION_REGISTRY";
const CONFIG_FIELDS = ["quantity_basis_override", "quantity_unit_override", "reason", "configured_by"] as const;

export type Row = Record<string, unknown>;

export function resultValue(row: Row, key: string) {
  return Object.hasOwn(row, key) ? row[key] : row[key.toUpperCase()];
}

function object(value: unknown): Row | undefined {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Row : undefined;
}

// Match the entire saved configuration, not just the artifact policy or the latest revision.
export function matchRecoveredPublication(rows: Row[], saved: unknown) {
  const entries = object(saved);
  if (!entries || !Object.hasOwn(entries, "ARTIFACT")) return undefined;
  const publications = new Map<string, Row[]>();
  for (const row of rows) {
    const key = JSON.stringify(["artifact_id", "source_relational_run_id", "config_revision_id", "config_revision_sha256"]
      .map((field) => resultValue(row, field)));
    const group = publications.get(key) ?? [];
    group.push(row);
    publications.set(key, group);
  }

  const matches = [...publications.values()].filter((group) => {
    const scopes = new Set();
    return group.length === Object.keys(entries).length && group.every((row) => {
      const scope = resultValue(row, "scope_key");
      if (typeof scope !== "string" || !Object.hasOwn(entries, scope) || scopes.has(scope)) return false;
      scopes.add(scope);
      const entry = object(entries[scope]);
      return entry && Object.keys(entry).length === CONFIG_FIELDS.length
        && CONFIG_FIELDS.every((field) => Object.hasOwn(entry, field) && entry[field] === resultValue(row, field));
    });
  });
  if (matches.length !== 1) return undefined;
  const [match] = matches[0];
  const artifactId = resultValue(match, "artifact_id");
  const relationalRunId = resultValue(match, "source_relational_run_id");
  const configRevisionId = resultValue(match, "config_revision_id");
  const configRevisionSha256 = resultValue(match, "config_revision_sha256");
  if (typeof artifactId !== "string" || typeof relationalRunId !== "string"
    || typeof configRevisionId !== "string" || typeof configRevisionSha256 !== "string") return undefined;
  return { artifactId, relationalRunId, configRevisionId, configRevisionSha256 };
}

export async function findRecoveredPublication(runOrId: AirflowDagRun | string) {
  const run = typeof runOrId === "string" ? await getDagRun(ORCHESTRATOR, runOrId) : runOrId;
  const conf = run.conf;
  const extractionRunId = object(conf?.child_run_ids)?.extraction;
  if (run.state !== "failed" || conf?.quantity_attestation !== true
    || typeof extractionRunId !== "string" || !object(conf.takeoff_entries)) return undefined;

  const rows = await snowflakeQuery(
    `with publications as (
       select distinct a.artifact_id, f.source_relational_run_id, f.config_revision_id, f.config_revision_sha256
       from ${EXTRACTION_REGISTRY} e
       join ${RAW}.EXTRACTION_ARTIFACT_REGISTRY a
         on a.extraction_id=e.extraction_id and a.airflow_run_id=e.airflow_run_id
        and a.parent_artifact_id=e.extraction_id and a.raw_artifact_sha256=e.artifact_sha256
       join ${RAW}.RELATIONALISATION_RUN r
         on r.artifact_id=a.artifact_id and r.artifact_sha256=a.artifact_sha256
       join ${MART}.FCT_COMPONENT_SUMMARY f
         on f.artifact_id=a.artifact_id and f.artifact_sha256=a.artifact_sha256
        and f.source_relational_run_id=r.run_id
       where e.airflow_run_id=? and e.status='succeeded' and r.status='succeeded'
         and a.artifact_kind='canonical' and a.source_kind='document'
     )
     select p.*, c.scope_key, c.quantity_basis_override, c.quantity_unit_override, c.reason, c.configured_by
     from publications p
     join ${MART}.TAKEOFF_CONFIG c on c.artifact_id=p.artifact_id and c.config_revision_id=p.config_revision_id
       and c.revision_sha256=p.config_revision_sha256 and c.activated_at is not null`,
    [extractionRunId],
  );
  return matchRecoveredPublication(rows, conf.takeoff_entries);
}
