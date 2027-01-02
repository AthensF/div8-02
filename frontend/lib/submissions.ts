import type { AirflowDagRun } from "./airflow";
import type { SubmissionSummary } from "./types";

const RUN_ID = /^frontend_takeoff__[0-9a-f]{32}__[0-9a-f]{12}$/;

function confObject(run: AirflowDagRun) {
  const conf = run.conf;
  return conf && typeof conf === "object" && !Array.isArray(conf) ? conf : undefined;
}

/**
 * A submission exists only when the backend accepted the processing request —
 * which is exactly when the orchestrator DAG run was created. Runs whose conf
 * lacks the required submission shape (manual test triggers, malformed runs)
 * are not submissions and are excluded.
 */
export function summarizeDagRun(run: AirflowDagRun): SubmissionSummary | undefined {
  if (!RUN_ID.test(run.dag_run_id)) return undefined;
  const conf = confObject(run);
  if (!conf) return undefined;
  const eventId = conf.event_id;
  const pdfPath = conf.pdf_path;
  const projectName = conf.project_name;
  if (typeof eventId !== "string" || !/^[0-9a-f]{32}$/.test(eventId)) return undefined;
  if (typeof pdfPath !== "string" || !pdfPath.startsWith(`${eventId}/`)) return undefined;
  if (typeof projectName !== "string" || !projectName.trim()) return undefined;
  if (conf.quantity_attestation !== true) return undefined;
  const fileName = pdfPath.slice(eventId.length + 1);
  if (!fileName.toLowerCase().endsWith(".pdf")) return undefined;
  const state = run.state;
  if (!["queued", "running", "success", "failed"].includes(state)) return undefined;
  return {
    runId: run.dag_run_id,
    eventId,
    projectName: projectName.trim(),
    fileName,
    submittedBy: typeof conf.submitted_by === "string" && conf.submitted_by.trim()
      ? conf.submitted_by.trim() : null,
    submittedAt: run.queued_at || run.start_date || null,
    state: state as SubmissionSummary["state"],
    resumeFromRunId: typeof conf.resume_from_run_id === "string" ? conf.resume_from_run_id : null,
  };
}

export function summarizeDagRuns(runs: AirflowDagRun[]) {
  return runs
    .map(summarizeDagRun)
    .filter((row): row is SubmissionSummary => Boolean(row))
    .sort((left, right) => (right.submittedAt || "").localeCompare(left.submittedAt || ""));
}
