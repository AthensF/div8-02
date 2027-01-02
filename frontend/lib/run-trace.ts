import {
  getDagRun,
  getTaskInstances,
  getXcomValue,
  AirflowDagRun,
  AirflowTaskInstance,
} from "./airflow";
import { BATCH_REGISTRY_TABLE, EXTRACTION_DAG } from "./extraction-activity";
import { snowflakeQuery } from "./snowflake";
import { normalizeXcomObject } from "./run-status";

const ORCHESTRATOR = "div8_frontend_takeoff";
const CHILD_DAGS = {
  markdown: "div8_bridgeport_markdown",
  extraction: EXTRACTION_DAG,
  relationalisation: "div8_relationalisation",
} as const;

function errorMessage(error: unknown): string {
  const message = error instanceof Error ? error.message : String(error);
  return message.split("\n")[0].slice(0, 300);
}

function summarizeTask(task: AirflowTaskInstance) {
  return {
    taskId: task.task_id,
    mapIndex: task.map_index,
    renderedMapIndex: task.rendered_map_index,
    state: task.state,
    startDate: task.start_date,
    endDate: task.end_date,
    tryNumber: task.try_number,
  };
}

function summarizeRun(run: AirflowDagRun) {
  return {
    state: run.state,
    queuedAt: run.queued_at,
    startDate: run.start_date,
    endDate: run.end_date,
  };
}

async function childTrace(dagId: string, runId: string | undefined) {
  if (!runId) return { dagId, runId: null, status: "not_configured" as const };
  try {
    const [run, tasks] = await Promise.all([
      getDagRun(dagId, runId),
      getTaskInstances(dagId, runId),
    ]);
    return {
      dagId,
      runId,
      status: "available" as const,
      run: summarizeRun(run),
      tasks: tasks.map(summarizeTask),
    };
  } catch (error) {
    return { dagId, runId, status: "unavailable" as const, error: errorMessage(error) };
  }
}

async function xcomTrace(runId: string, taskId: string) {
  try {
    const value = await getXcomValue(ORCHESTRATOR, runId, taskId);
    const object = normalizeXcomObject(value);
    return { available: true as const, value: object ?? value };
  } catch (error) {
    return { available: false as const, error: errorMessage(error) };
  }
}

const BATCH_REGISTRY_COLUMNS = [
  "batch_id", "extraction_id", "airflow_run_id", "markdown_conversion_id",
  "mode", "batch_size", "batch_ordinal", "first_set_ref", "last_set_ref",
  "set_refs", "status", "error_code", "initial_validation_error",
  "input_tokens", "cached_input_tokens", "output_tokens",
  "reasoning_output_tokens", "cost_usd", "elapsed_seconds",
  "artifact_sha256", "reused_from", "started_at", "finished_at",
];

async function batchRegistryTrace(extractionRunId: string | undefined) {
  if (!extractionRunId) {
    return { available: false as const, reason: "no_extraction_child_run" };
  }
  try {
    const rows = await snowflakeQuery(
      `select ${BATCH_REGISTRY_COLUMNS.join(", ")} ` +
      `from ${BATCH_REGISTRY_TABLE} ` +
      "where airflow_run_id = ? order by batch_ordinal",
      [extractionRunId],
    );
    return { available: true as const, rows };
  } catch (error) {
    return { available: false as const, error: errorMessage(error) };
  }
}

export async function getRunTrace(runId: string) {
  const [orchestratorRun, orchestratorTasks] = await Promise.all([
    getDagRun(ORCHESTRATOR, runId),
    getTaskInstances(ORCHESTRATOR, runId),
  ]);
  const conf = (orchestratorRun.conf ?? {}) as Record<string, unknown>;
  const childRunsConf = (conf.child_run_ids ?? {}) as Record<string, string>;

  const [markdown, extraction, relationalisation] = await Promise.all([
    childTrace(CHILD_DAGS.markdown, childRunsConf.markdown),
    childTrace(CHILD_DAGS.extraction, childRunsConf.extraction),
    childTrace(CHILD_DAGS.relationalisation, childRunsConf.relationalisation),
  ]);

  const [conversionXcom, canonicalXcom, configureXcom, publishXcom] = await Promise.all([
    xcomTrace(runId, "resolve_markdown_conversion"),
    xcomTrace(runId, "canonicalise_and_register"),
    xcomTrace(runId, "configure_takeoff"),
    xcomTrace(runId, "publish_component_marts"),
  ]);

  const configure = normalizeXcomObject(
    configureXcom.available ? configureXcom.value : null,
  );
  const canonical = normalizeXcomObject(
    canonicalXcom.available ? canonicalXcom.value : null,
  );

  const batchRegistry = await batchRegistryTrace(childRunsConf.extraction);

  return {
    schemaVersion: 1,
    generatedAt: new Date().toISOString(),
    purpose:
      "Machine-readable troubleshooting trace. Contains identifiers, task states " +
      "and pipeline metadata only; no document content, prompts, LLM payloads or credentials.",
    lineage: {
      orchestratorDagId: ORCHESTRATOR,
      orchestratorRunId: runId,
      eventId: typeof conf.event_id === "string" ? conf.event_id : null,
      projectName: typeof conf.project_name === "string" ? conf.project_name : null,
      pdfPath: typeof conf.pdf_path === "string" ? conf.pdf_path : null,
      childDagIds: CHILD_DAGS,
      childRunIds: {
        markdown: childRunsConf.markdown ?? null,
        extraction: childRunsConf.extraction ?? null,
        relationalisation: childRunsConf.relationalisation ?? null,
      },
      markdownConversionId:
        conversionXcom.available && typeof conversionXcom.value === "string"
          ? conversionXcom.value
          : null,
      extractionId: typeof canonical?.extractionId === "string" ? canonical.extractionId : null,
      canonicalArtifactId:
        typeof canonical?.artifactId === "string"
          ? canonical.artifactId
          : typeof configure?.artifact_id === "string"
            ? configure.artifact_id
            : null,
      relationalRunId:
        typeof configure?.source_relational_run_id === "string"
          ? configure.source_relational_run_id
          : null,
      configRevisionId:
        typeof configure?.config_revision_id === "string" ? configure.config_revision_id : null,
      martRunId: typeof configure?.mart_run_id === "string" ? configure.mart_run_id : null,
      martSchema: typeof configure?.schema_name === "string" ? configure.schema_name : null,
    },
    orchestrator: {
      run: summarizeRun(orchestratorRun),
      tasks: orchestratorTasks.map(summarizeTask),
    },
    children: { markdown, extraction, relationalisation },
    xcoms: {
      resolveMarkdownConversion: conversionXcom,
      canonicaliseAndRegister: canonicalXcom,
      configureTakeoff: configureXcom,
      publishComponentMarts: publishXcom,
    },
    submittedConf: {
      takeoffEntries: conf.takeoff_entries ?? null,
      quantityAttestation: conf.quantity_attestation ?? null,
      resumeFromRunId: conf.resume_from_run_id ?? null,
    },
    snowflake: {
      locations: {
        batchRegistryTable: BATCH_REGISTRY_TABLE,
        rawRelationalSchema: "BOOTCAMP.DIV8_RELATIONAL__V1_0_0",
        martDatabase: "BOOTCAMP",
      },
      batchRegistry,
    },
    airflowInvestigation: {
      taskInstancesTemplate:
        "/api/v2/dags/{dagId}/dagRuns/{runId}/taskInstances",
      xcomTemplate:
        "/api/v2/dags/{dagId}/dagRuns/{runId}/taskInstances/{taskId}/xcomEntries/return_value",
      taskLogTemplate:
        "/api/v2/dags/{dagId}/dagRuns/{runId}/taskInstances/{taskId}/logs/{tryNumber}",
      mappedTaskLogTemplate:
        "/api/v2/dags/{dagId}/dagRuns/{runId}/taskInstances/{taskId}/logs/{tryNumber}?map_index={mapIndex}",
    },
  };
}
