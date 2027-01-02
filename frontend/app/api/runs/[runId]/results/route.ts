import { NextResponse } from "next/server";
import { getXcomValue } from "@/lib/airflow";
import { componentIdForRawLine } from "@/lib/component-identity";
import { findRecoveredPublication, MART, ORCHESTRATOR, RAW } from "@/lib/result-publication";
import { snowflakeQuery } from "@/lib/snowflake";
import type { ResultComponent, ResultsPayload } from "@/lib/types";

export const runtime = "nodejs";
export const maxDuration = 30;

interface Params {
  params: Promise<{ runId: string }>;
}

type Row = Record<string, unknown>;

function value(row: Row, key: string) {
  return row[key] ?? row[key.toUpperCase()];
}

function text(row: Row, key: string) {
  const result = value(row, key);
  return result === null || result === undefined ? null : String(result);
}

function numberValue(row: Row, key: string) {
  const result = value(row, key);
  if (result === null || result === undefined) return null;
  const numeric = Number(result);
  return Number.isFinite(numeric) ? numeric : null;
}

function integer(row: Row, key: string) {
  return numberValue(row, key) ?? 0;
}

function xcomObject(value: unknown): Row | null {
  if (typeof value === "string") {
    try {
      return JSON.parse(value) as Row;
    } catch {
      return null;
    }
  }
  return value && typeof value === "object" ? value as Row : null;
}

export async function GET(_request: Request, { params }: Params) {
  const { runId } = await params;
  try {
    // The primary path is the orchestrator's own configure_takeoff XCom. When the
    // parent run failed before that task (for example a cleared or interrupted run),
    // fall back to a lineage-checked lookup of a later relationalisation recovery
    // publication that exactly matches this run's saved takeoff configuration.
    // A task that never ran (upstream_failed) has no XCom entry: Airflow answers 404.
    // Treat that as "not configured yet" and try the recovery path instead of failing.
    let xcomValue: unknown = null;
    try {
      xcomValue = await getXcomValue(ORCHESTRATOR, runId, "configure_takeoff");
    } catch (error) {
      if (!(error instanceof Error && error.message.startsWith("airflow_http_404"))) throw error;
    }
    const configured = xcomObject(xcomValue);
    const pinned = typeof configured?.artifact_id === "string"
      && typeof configured.source_relational_run_id === "string"
      && typeof configured.config_revision_id === "string"
      ? {
          artifactId: configured.artifact_id,
          relationalRunId: configured.source_relational_run_id,
          configRevisionId: configured.config_revision_id,
        }
      : undefined;
    const recovered = pinned ? undefined : await findRecoveredPublication(runId);
    const publication = pinned ?? recovered;
    if (!publication) {
      return NextResponse.json({ error: "results_not_ready" }, { status: 409 });
    }
    const { artifactId, relationalRunId, configRevisionId } = publication;

    const rows = await snowflakeQuery<Row>(
      `select d.component_id,d.component_description,d.manufacturer,d.product_code,
              d.product_specification,d.size,d.finish,d.identity_status,
              f.unit_bucket,f.quantity_unit,f.takeoff_quantity,f.quantity_status,
              f.hardware_set_count,f.component_line_count,f.valid_contribution_count,
              f.override_conflict_count,f.quantity_reason,f.source_relational_run_id
       from ${MART}.DIM_COMPONENTS d
       join ${MART}.FCT_COMPONENT_SUMMARY f
         on f.artifact_id=d.identity_scope_artifact_id
        and f.component_id=d.component_id
       where d.identity_scope_artifact_id=?
         and f.source_relational_run_id=?
         and f.config_revision_id=?
         ${recovered ? "and f.config_revision_sha256=?" : ""}
       order by f.takeoff_quantity desc nulls last,d.component_id,f.unit_bucket
       limit 10`,
      [artifactId, relationalRunId, configRevisionId, ...(recovered ? [recovered.configRevisionSha256] : [])],
    );
    if (!rows.length) {
      return NextResponse.json({ error: "results_not_published" }, { status: 409 });
    }

    const [sets, lines] = await Promise.all([
      snowflakeQuery<Row>(
        `select source_json_path,set_ordinal,hardware_set_ref
         from ${RAW}.RAW_HW_SETS where artifact_id=? and run_id=?`,
        [artifactId, relationalRunId],
      ),
      snowflakeQuery<Row>(
        `select source_json_path,component_description,manufacturer,product_code,
                product_specification,size,finish
         from ${RAW}.RAW_COMPONENT_LINES where artifact_id=? and run_id=?`,
        [artifactId, relationalRunId],
      ),
    ]);

    const setByPath = new Map(sets.map((row) => [text(row, "source_json_path"), row]));
    const linesByComponentId = new Map<string, Row[]>();
    for (const line of lines) {
      const sourceJsonPath = text(line, "source_json_path");
      if (!sourceJsonPath) continue;
      const id = componentIdForRawLine(artifactId, {
        sourceJsonPath,
        componentDescription: text(line, "component_description"),
        manufacturer: text(line, "manufacturer"),
        productCode: text(line, "product_code"),
        productSpecification: text(line, "product_specification"),
        size: text(line, "size"),
        finish: text(line, "finish"),
      });
      const grouped = linesByComponentId.get(id) || [];
      grouped.push(line);
      linesByComponentId.set(id, grouped);
    }
    const components: ResultComponent[] = rows.map((row) => {
      const dimension = {
        component_description: text(row, "component_description"),
        manufacturer: text(row, "manufacturer"),
        product_code: text(row, "product_code"),
        product_specification: text(row, "product_specification"),
        size: text(row, "size"),
        finish: text(row, "finish"),
      };
      const componentId = text(row, "component_id") || "";
      const matches = linesByComponentId.get(componentId) || [];
      const identityStatus = text(row, "identity_status") === "UNRESOLVED" ? "UNRESOLVED" : "PROVISIONAL";
      const attributionAmbiguous = identityStatus === "UNRESOLVED" && matches.length !== 1;
      const contributingSets: string[] = [];
      if (!attributionAmbiguous) {
        const seen = new Set<string>();
        const ordered = matches
          .map((line) => {
            const linePath = text(line, "source_json_path") || "";
            const setPath = linePath.replace(/\/component_lines\/[0-9]+$/, "");
            const set = setByPath.get(setPath);
            return { set, ordinal: set ? integer(set, "set_ordinal") : Number.MAX_SAFE_INTEGER };
          })
          .sort((left, right) => left.ordinal - right.ordinal);
        for (const match of ordered) {
          const ref = match.set ? text(match.set, "hardware_set_ref") : null;
          if (ref && !seen.has(ref)) {
            seen.add(ref);
            contributingSets.push(ref);
            if (contributingSets.length === 3) break;
          }
        }
      }
      const quantityStatus = text(row, "quantity_status") as ResultComponent["quantityStatus"];
      const unit = text(row, "quantity_unit");
      const flags = [
        ...(quantityStatus !== "COMPLETE" ? ["incomplete_quantity"] : []),
        ...(identityStatus === "UNRESOLVED" ? ["unresolved_identity"] : []),
        ...(!unit ? ["unspecified_unit"] : []),
        ...(integer(row, "override_conflict_count") > 0 ? ["override_conflict"] : []),
        ...(attributionAmbiguous ? ["attribution_ambiguous"] : []),
      ];
      return {
        componentId,
        description: dimension.component_description,
        specification: dimension.product_specification,
        manufacturer: dimension.manufacturer,
        finish: dimension.finish,
        productCode: dimension.product_code,
        size: dimension.size,
        quantity: numberValue(row, "takeoff_quantity"),
        unit,
        quantityStatus: quantityStatus || "UNKNOWN",
        quantityReason: text(row, "quantity_reason"),
        identityStatus,
        hardwareSetCount: integer(row, "hardware_set_count"),
        componentLineCount: integer(row, "component_line_count"),
        validContributionCount: integer(row, "valid_contribution_count"),
        overrideConflictCount: integer(row, "override_conflict_count"),
        contributingSets,
        attributionAmbiguous,
        flags,
      };
    });

    const payload: ResultsPayload = {
      artifactId,
      runId,
      relationalRunId,
      configRevisionId,
      recoveredPublication: Boolean(recovered),
      components,
      incompleteCount: components.filter((component) => component.quantityStatus !== "COMPLETE").length,
      unresolvedCount: components.filter((component) => component.identityStatus === "UNRESOLVED").length,
      unspecifiedUnitCount: components.filter((component) => !component.unit).length,
    };
    return NextResponse.json(payload);
  } catch (error) {
    const message = error instanceof Error ? error.message : "results_unavailable";
    const status = message.startsWith("airflow_http_404") ? 404 : 503;
    return NextResponse.json({ error: status === 404 ? "run_not_found" : "results_backend_unavailable" }, { status });
  }
}
