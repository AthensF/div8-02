import {
  getDagRun,
  getTaskInstances,
  getTaskLog,
  getXcomValue,
  type AirflowDagRun,
  type AirflowTaskInstance,
} from "./airflow";
import {
  BATCH_REGISTRY_TABLE, BATCH_TASK, EXTRACTION_DAG, checkpointProgress,
  readExtractionActivity, readExtractionPlan,
} from "./extraction-activity";
import { findRecoveredPublication } from "./result-publication";
import { snowflakeQuery } from "./snowflake";
import type { BatchProgress, PipelineStage, RunFailure, RunStatus, StageKey, StageState } from "./types";

const ORCHESTRATOR = "div8_frontend_takeoff";
const MARKDOWN_DAG = "div8_bridgeport_markdown";
const RELATIONAL_DAG = "div8_relationalisation";

type Tasks = AirflowTaskInstance[];

interface ChildSnapshot {
  run?: AirflowDagRun;
  tasks: Tasks;
  lookupFailed?: boolean;
}

function stateOf(tasks: Tasks, taskId: string, mapIndex = -1): StageState | "missing" {
  const task = tasks.find((item) => item.task_id === taskId && item.map_index === mapIndex);
  if (!task) return "missing";
  if (!task.state) return "pending";
  if (task.state === "success") return "success";
  if (task.state === "failed") return "failed";
  if (task.state === "upstream_failed") return "blocked";
  if (task.state === "running" || task.state === "deferred") return "running";
  return "queued";
}

function dagState(run?: AirflowDagRun): StageState | "missing" {
  if (!run) return "missing";
  if (run.state === "success") return "success";
  if (run.state === "failed") return "failed";
  if (run.state === "running") return "running";
  return "queued";
}

function stageFromTask(
  key: StageKey,
  label: string,
  state: StageState,
  tasks: Tasks,
  taskId?: string,
  detail?: string,
): PipelineStage {
  const task = taskId ? tasks.find((item) => item.task_id === taskId && item.map_index === -1) : undefined;
  return { key, label, state, detail, startedAt: task?.start_date, endedAt: task?.end_date };
}

function earliestTaskState(tasks: Tasks, taskIds: string[]): StageState {
  const states = taskIds.map((taskId) => stateOf(tasks, taskId));
  if (states.includes("failed")) return "failed";
  if (states.includes("blocked")) return "blocked";
  if (states.every((state) => state === "success")) return "success";
  if (states.includes("running")) return "running";
  if (states.includes("queued")) return "queued";
  return "pending";
}

async function childSnapshot(dagId: string, runId?: string): Promise<ChildSnapshot> {
  if (!runId) return { tasks: [] };
  let run: AirflowDagRun;
  try {
    run = await getDagRun(dagId, runId);
  } catch (error) {
    const notFound = error instanceof Error && error.message.startsWith("airflow_http_404");
    return { tasks: [], lookupFailed: !notFound };
  }
  return { run, tasks: await getTaskInstances(dagId, runId).catch(() => []) };
}

function batchProgress(tasks: Tasks): BatchProgress {
  const batches = tasks.filter((item) => item.task_id === BATCH_TASK && item.map_index >= 0);
  return {
    total: batches.length,
    succeeded: batches.filter((item) => item.state === "success").length,
    running: batches.filter((item) => item.state === "running" || item.state === "deferred").length,
    failed: batches.filter((item) => item.state === "failed" || item.state === "upstream_failed").length,
    pending: batches.filter((item) => !item.state || ["queued", "scheduled", "up_for_retry", "restarting"].includes(item.state)).length,
    errors: [],
  };
}

function statusFromBatchRegistry(rows: Array<Record<string, unknown>>, progress: BatchProgress) {
  progress.errors = rows
    .filter((row) => row.ERROR_CODE || row.error_code)
    .map((row) => ({
      ordinal: Number(row.BATCH_ORDINAL ?? row.batch_ordinal ?? 0),
      code: String(row.ERROR_CODE ?? row.error_code),
    }));
}

export function normalizeXcomObject(value: unknown): Record<string, unknown> | null {
  if (typeof value === "string") {
    try {
      return JSON.parse(value) as Record<string, unknown>;
    } catch {
      return null;
    }
  }
  return value && typeof value === "object" ? value as Record<string, unknown> : null;
}

async function batchRegistry(extractionRunId?: string) {
  if (!extractionRunId) return [];
  try {
    return await snowflakeQuery(
      `select batch_ordinal,status,error_code,
              try_parse_json(observed):hardware_sets::number as validated_sets,
              input_tokens,cached_input_tokens,output_tokens,reasoning_output_tokens
       from ${BATCH_REGISTRY_TABLE}
       where airflow_run_id = ? order by batch_ordinal`,
      [extractionRunId],
    );
  } catch {
    return [];
  }
}

async function failureDetail(
  failedOrchestratorTask: string | undefined,
  markdown: ChildSnapshot,
  extraction: ChildSnapshot,
  relational: ChildSnapshot,
  batchRows: Array<Record<string, unknown>>,
): Promise<RunFailure> {
  if (failedOrchestratorTask === "trigger_markdown" || dagState(markdown.run) === "failed") {
    if (dagState(markdown.run) === "success") {
      return {
        stage: "orchestration", code: "markdown_trigger_failed_child_succeeded", recoverable: false,
        message: "The orchestrator's Markdown trigger failed, but the linked Markdown run completed successfully.",
      };
    }
    if (!markdown.run) {
      return {
        stage: "markdown",
        code: markdown.lookupFailed ? "markdown_run_status_unavailable" : "markdown_run_not_started",
        recoverable: false,
        message: markdown.lookupFailed
          ? "The Airflow launch task failed and the Markdown run's status could not be verified."
          : "Airflow could not start the Markdown run. Check the orchestrator's trigger_markdown task and the scheduler's execution API.",
      };
    }
    if (stateOf(markdown.tasks, "schedule_integrity") === "failed") {
      try {
        const log = await getTaskLog(MARKDOWN_DAG, markdown.run!.dag_run_id, "schedule_integrity");
        if (log.includes("NO_SCHEDULE_FOUND")) {
          return {
            stage: "integrity", code: "no_schedule_detected", recoverable: false,
            message: "No hardware schedule was detected in the converted document.",
          };
        }
        if (log.includes("NEEDS_REVIEW")) {
          return {
            stage: "integrity", code: "integrity_review_required", recoverable: false,
            message: "Markdown integrity checks require review before extraction can proceed.",
          };
        }
      } catch {
        // Generic integrity failure below.
      }
      return {
        stage: "integrity", code: "markdown_integrity_failed", recoverable: false,
        message: "Schedule discovery or Markdown integrity validation failed.",
      };
    }
    if (stateOf(markdown.tasks, "convert_pdf") === "failed") {
      return {
        stage: "markdown", code: "pdf_conversion_failed", recoverable: false,
        message: "The PDF could not be converted into page-level Markdown.",
      };
    }
    if (["prepare_snowflake", "upload_markdown", "dbt_build"].some((taskId) => stateOf(markdown.tasks, taskId) === "failed")) {
      return {
        stage: "markdown", code: "markdown_landing_failed", recoverable: false,
        message: "The converted Markdown could not be uploaded or verified in Snowflake.",
      };
    }
    return {
      stage: "markdown", code: "markdown_run_failed", recoverable: false,
      message: "The Markdown workflow did not complete. Check the Airflow run and task logs for details.",
    };
  }
  if (failedOrchestratorTask === "trigger_extraction" || dagState(extraction.run) === "failed") {
    if (extraction.run?.state === "queued" || extraction.run?.state === "running") {
      return {
        stage: "orchestration", code: "extraction_trigger_failed_child_active", recoverable: false,
        message: "The orchestration task failed, but Airflow still reports an active extraction run. Its status is shown separately.",
      };
    }
    const first = batchRows.find((row) => row.error_code || row.ERROR_CODE);
    const code = String(first?.error_code ?? first?.ERROR_CODE ?? "semantic_extraction_failed");
    const usage = code === "codex_usage_limit";
    const timeout = code === "codex_timeout";
    return {
      stage: "extraction", code,
      recoverable: code.startsWith("codex_") && batchProgress(extraction.tasks).total > 0,
      message: usage
        ? "The LLM provider reported a usage limit. Completed batches are checkpointed."
        : timeout
          ? "The LLM provider timed out. Completed batches are checkpointed."
          : code === "codex_output_incomplete"
            ? "The LLM output was incomplete and the affected batch failed validation."
            : "Semantic extraction did not complete. Successful batches may be reusable through the existing checkpoint contract.",
    };
  }
  if (failedOrchestratorTask === "canonicalise_and_register") {
    return {
      stage: "canonicalisation", code: "canonicalisation_failed", recoverable: false,
      message: "The extracted JSON could not be canonicalised, verified or registered.",
    };
  }
  if (failedOrchestratorTask === "trigger_relationalisation" || dagState(relational.run) === "failed") {
    return {
      stage: "relationalisation", code: "relationalisation_failed", recoverable: false,
      message: "Relationalisation or its validation audit failed.",
    };
  }
  if (failedOrchestratorTask === "configure_takeoff") {
    return {
      stage: "marts", code: "takeoff_config_activation_failed", recoverable: false,
      message: "The submitted takeoff configuration could not be activated for the extracted artifact.",
    };
  }
  if (failedOrchestratorTask === "publish_component_marts") {
    return {
      stage: "marts", code: "mart_publication_failed", recoverable: false,
      message: "Component mart generation or publication failed.",
    };
  }
  return {
    stage: "orchestration", code: "pipeline_orchestration_failed", recoverable: false,
    message: "The pipeline orchestration failed before a more specific backend error was available.",
  };
}

export async function getRunStatus(runId: string): Promise<RunStatus> {
  const orchestratorRun = await getDagRun(ORCHESTRATOR, runId);
  const orchestratorTasks = await getTaskInstances(ORCHESTRATOR, runId);
  const conf = (orchestratorRun.conf || {}) as Record<string, unknown>;
  const children = (conf.child_run_ids || {}) as Record<string, string | undefined>;
  const [markdown, extraction, relational] = await Promise.all([
    childSnapshot(MARKDOWN_DAG, children.markdown),
    childSnapshot(EXTRACTION_DAG, children.extraction),
    childSnapshot(RELATIONAL_DAG, children.relationalisation),
  ]);

  const markdownTrigger = stateOf(orchestratorTasks, "trigger_markdown");
  const extractionTrigger = stateOf(orchestratorTasks, "trigger_extraction");
  const relationalTrigger = stateOf(orchestratorTasks, "trigger_relationalisation");
  const canonicalState = stateOf(orchestratorTasks, "canonicalise_and_register");
  const configureState = stateOf(orchestratorTasks, "configure_takeoff");
  const martPublishState = stateOf(orchestratorTasks, "publish_component_marts");

  const configureXcom = configureState === "success"
    ? normalizeXcomObject(await getXcomValue(ORCHESTRATOR, runId, "configure_takeoff").catch(() => null))
    : null;

  const markdownDagState = dagState(markdown.run);
  const extractionDagState = dagState(extraction.run);
  const relationalDagState = dagState(relational.run);

  const convertState = stateOf(markdown.tasks, "convert_pdf");
  const integrityState = stateOf(markdown.tasks, "schedule_integrity");
  const batchingState = earliestTaskState(extraction.tasks, ["retrieve_markdown", "build_manifest"]);
  const progress = batchProgress(extraction.tasks);
  const extractionRunId = extraction.run?.dag_run_id;
  const [registryRows, extractionActivity, counts] = await Promise.all([
    extractionRunId && progress.total ? batchRegistry(extractionRunId) : [],
    extractionRunId && extractionDagState === "running" ? readExtractionActivity(extractionRunId, extraction.tasks) : undefined,
    extractionRunId ? readExtractionPlan(extractionRunId, extraction.tasks) : undefined,
  ]);
  statusFromBatchRegistry(registryRows, progress);
  Object.assign(progress, checkpointProgress(extraction.tasks, registryRows, counts));

  let extractionStageState: StageState = "pending";
  if (extractionDagState === "success") extractionStageState = "success";
  else if (extractionDagState === "failed") extractionStageState = "failed";
  else if (batchingState === "success" || progress.total > 0 || extractionDagState === "running") extractionStageState = "running";
  else if (extractionTrigger === "running") extractionStageState = "queued";

  let markdownStageState: StageState = "pending";
  if (convertState !== "missing") markdownStageState = convertState;
  else if (markdownTrigger === "running") markdownStageState = "queued";

  let integrityStageState: StageState = "pending";
  if (integrityState !== "missing") integrityStageState = integrityState;
  else if (convertState === "success") integrityStageState = "queued";

  let batchingStageState: StageState = "pending";
  if (batchingState !== "pending") batchingStageState = batchingState;
  else if (extractionTrigger === "running") batchingStageState = "queued";

  let relationalStageState: StageState = "pending";
  if (relationalDagState !== "missing") relationalStageState = relationalDagState;
  else if (relationalTrigger === "running") relationalStageState = "queued";

  let martStageState: StageState = "pending";
  if (martPublishState !== "missing") martStageState = martPublishState;
  else if (configureState === "running") martStageState = "running";
  else if (configureState === "success") martStageState = "queued";

  const extractionDetail = progress.total
    ? `${progress.succeeded} of ${progress.total} batches complete`
    : extractionStageState === "running" ? "Preparing batch tasks" : undefined;

  const stages: PipelineStage[] = [
    {
      key: "ingestion", label: "PDF ingestion", state: "success",
      detail: "PDF accepted and stored for the submitted run",
      startedAt: orchestratorRun.queued_at, endedAt: orchestratorRun.queued_at,
    },
    stageFromTask("markdown", "Markdown generation", markdownStageState, markdown.tasks, "convert_pdf"),
    stageFromTask("integrity", "Schedule discovery & integrity", integrityStageState, markdown.tasks, "schedule_integrity"),
    stageFromTask("batching", "Batch preparation", batchingStageState, extraction.tasks, "build_manifest"),
    stageFromTask("extraction", "Semantic extraction", extractionStageState, extraction.tasks, "merge_and_validate", extractionDetail),
    stageFromTask("canonicalisation", "JSON canonicalisation", canonicalState === "missing" ? "pending" : canonicalState, orchestratorTasks, "canonicalise_and_register"),
    stageFromTask("relationalisation", "Relationalisation & validation", relationalStageState, orchestratorTasks, "trigger_relationalisation"),
    stageFromTask("marts", "Component mart generation", martStageState, orchestratorTasks, "publish_component_marts"),
  ];

  const canonicalXcom = canonicalState === "success"
    ? normalizeXcomObject(await getXcomValue(ORCHESTRATOR, runId, "canonicalise_and_register").catch(() => null))
    : null;
  const conversionXcom = stateOf(orchestratorTasks, "resolve_markdown_conversion") === "success"
    ? await getXcomValue(ORCHESTRATOR, runId, "resolve_markdown_conversion").catch(() => null)
    : null;

  const failedOrchestratorTask = orchestratorTasks.find((task) => task.state === "failed")?.task_id;
  const overallFailed = orchestratorRun.state === "failed" || failedOrchestratorTask !== undefined;
  const failure = overallFailed
    ? await failureDetail(failedOrchestratorTask, markdown, extraction, relational, registryRows)
    : undefined;

  if (failure) {
    const failedIndex = stages.findIndex((stage) => stage.key === failure.stage);
    if (failedIndex >= 0) {
      stages[failedIndex].state = "failed";
      if (orchestratorRun.state === "failed") {
        for (const stage of stages.slice(failedIndex + 1)) {
          if (stage.state === "pending" || stage.state === "queued") stage.state = "blocked";
        }
      }
    }
  }

  // A terminal-failed run whose extraction completed can still have results:
  // a later relationalisation recovery may have published marts for the same
  // canonical artifact. Detect this once per poll (polling stops at terminal
  // state) and never let a lookup problem break the ordinary status response.
  let recoveredPublication = false;
  if (overallFailed && extractionDagState === "success" && !configureXcom) {
    recoveredPublication = await findRecoveredPublication(orchestratorRun)
      .then((match) => Boolean(match))
      .catch(() => false);
  }

  const start = orchestratorRun.start_date ? Date.parse(orchestratorRun.start_date) : null;
  const end = orchestratorRun.end_date ? Date.parse(orchestratorRun.end_date) : null;
  return {
    runId,
    state: orchestratorRun.state === "success" ? "success" : overallFailed ? "failed" : orchestratorRun.state === "running" ? "running" : "queued",
    projectName: String(conf.project_name || "Untitled project"),
    submittedAt: orchestratorRun.queued_at || orchestratorRun.start_date,
    elapsedSeconds: start ? Math.max(0, Math.round(((end || Date.now()) - start) / 1000)) : null,
    stages,
    extraction: progress.total ? progress : undefined,
    extractionActivity,
    extractionRunState: extractionDagState === "running" || extractionDagState === "queued"
      || extractionDagState === "success" || extractionDagState === "failed" ? extractionDagState : undefined,
    failure,
    artifacts: {
      eventId: typeof conf.event_id === "string" ? conf.event_id : undefined,
      markdownConversionId: typeof conversionXcom === "string" ? conversionXcom : undefined,
      extractionId: typeof canonicalXcom?.extractionId === "string" ? canonicalXcom.extractionId : undefined,
      canonicalArtifactId: typeof canonicalXcom?.artifactId === "string"
        ? canonicalXcom.artifactId
        : typeof configureXcom?.artifact_id === "string" ? configureXcom.artifact_id : undefined,
      relationalRunId: typeof configureXcom?.source_relational_run_id === "string"
        ? configureXcom.source_relational_run_id : undefined,
      configRevisionId: typeof configureXcom?.config_revision_id === "string"
        ? configureXcom.config_revision_id : undefined,
      martRunId: typeof configureXcom?.mart_run_id === "string" ? configureXcom.mart_run_id : undefined,
      childRunIds: {
        markdown: children.markdown,
        extraction: children.extraction,
        relationalisation: children.relationalisation,
      },
    },
    extractionRunId: children.extraction,
    canResume: Boolean(failure?.recoverable && children.extraction),
    recoveredPublication,
  };
}
