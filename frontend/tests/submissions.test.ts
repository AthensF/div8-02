import assert from "node:assert/strict";
import test from "node:test";
import type { AirflowDagRun } from "../lib/airflow";
import { summarizeDagRun, summarizeDagRuns } from "../lib/submissions";

const eventId = "a".repeat(32);
const token = "b".repeat(12);

function run(overrides: Record<string, unknown> = {}, conf: Record<string, unknown> = {}): AirflowDagRun {
  return {
    dag_run_id: `frontend_takeoff__${eventId}__${token}`,
    dag_id: "div8_frontend_takeoff",
    state: "running",
    queued_at: "2026-01-02T10:00:00Z",
    conf: {
      event_id: eventId,
      pdf_path: `${eventId}/schedule.pdf`,
      project_name: "Hospital",
      orchestration_token: token,
      takeoff_entries: { ARTIFACT: {} },
      child_run_ids: {},
      resume_from_run_id: null,
      quantity_attestation: true,
      ...conf,
    },
    ...overrides,
  } as AirflowDagRun;
}

test("a valid accepted run becomes a submission summary", () => {
  const summary = summarizeDagRun(run({}, { submitted_by: "A. Estimator" }));
  assert.deepEqual(summary, {
    runId: `frontend_takeoff__${eventId}__${token}`,
    eventId,
    projectName: "Hospital",
    fileName: "schedule.pdf",
    submittedBy: "A. Estimator",
    submittedAt: "2026-01-02T10:00:00Z",
    state: "running",
    resumeFromRunId: null,
  });
});

test("missing submitter name degrades to null", () => {
  assert.equal(summarizeDagRun(run())?.submittedBy, null);
  assert.equal(summarizeDagRun(run({}, { submitted_by: "  " }))?.submittedBy, null);
});

test("runs without the accepted submission shape are excluded", () => {
  assert.equal(summarizeDagRun(run({ dag_run_id: "manual__test" })), undefined);
  assert.equal(summarizeDagRun(run({}, { quantity_attestation: false })), undefined);
  assert.equal(summarizeDagRun(run({}, { project_name: "" })), undefined);
  assert.equal(summarizeDagRun(run({}, { pdf_path: "other/file.pdf" })), undefined);
  assert.equal(summarizeDagRun(run({}, { event_id: "nothex" })), undefined);
  assert.equal(summarizeDagRun(run({ conf: undefined })), undefined);
  assert.equal(summarizeDagRun(run({ state: "restarting" })), undefined);
});

test("summaries are ordered newest first and invalid runs dropped", () => {
  const older = run({ dag_run_id: `frontend_takeoff__${eventId}__${token}`, queued_at: "2026-01-01T09:00:00Z" });
  const newer = run({ dag_run_id: `frontend_takeoff__${"c".repeat(32)}__${token}`, queued_at: "2026-01-02T11:00:00Z" }, { event_id: "c".repeat(32), pdf_path: `${"c".repeat(32)}/other.pdf` });
  const invalid = run({ dag_run_id: "scheduled__2026" });
  const summaries = summarizeDagRuns([older, invalid, newer]);
  assert.equal(summaries.length, 2);
  assert.equal(summaries[0].runId, newer.dag_run_id);
  assert.equal(summaries[1].runId, older.dag_run_id);
});

test("resume submissions remain distinct rows marked as resumes", () => {
  const summary = summarizeDagRun(run({}, { resume_from_run_id: `semantic_document__${eventId}__${token}` }));
  assert.equal(summary?.resumeFromRunId, `semantic_document__${eventId}__${token}`);
});

test("missing queued_at falls back to start_date then null", () => {
  assert.equal(summarizeDagRun(run({ queued_at: null, start_date: "2026-01-02T10:05:00Z" }))?.submittedAt, "2026-01-02T10:05:00Z");
  assert.equal(summarizeDagRun(run({ queued_at: null, start_date: null }))?.submittedAt, null);
});
