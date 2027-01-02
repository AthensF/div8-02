import { NextResponse } from "next/server";
import { getDag, triggerDag } from "@/lib/airflow";
import { newRunIdentity, uploadedFile, validateSubmission } from "@/lib/run-submit";

export const runtime = "nodejs";
export const maxDuration = 30;

export async function POST(request: Request) {
  try {
    const body = await request.json() as Record<string, unknown>;
    const submission = validateSubmission(body);
    const upload = await uploadedFile(submission.eventId);
    const requiredDags = [
      "div8_frontend_takeoff",
      "div8_bridgeport_markdown",
      "semantic_extraction_batched",
      "div8_relationalisation",
    ];
    const dagStates = await Promise.all(requiredDags.map((dagId) => getDag(dagId)));
    const paused = dagStates.filter((dag) => dag.is_paused).map((dag) => dag.dag_id);
    if (paused.length) {
      return NextResponse.json({ error: `airflow_dag_paused:${paused.join(",")}` }, { status: 503 });
    }
    const identity = newRunIdentity(submission.eventId);
    const conf = {
      event_id: submission.eventId,
      pdf_path: upload.pdfPath,
      project_name: submission.projectName,
      orchestration_token: identity.token,
      takeoff_entries: submission.entries,
      child_run_ids: identity.childRunIds,
      resume_from_run_id: null,
      quantity_attestation: true,
      ...(submission.submittedBy ? { submitted_by: submission.submittedBy } : {}),
    };
    const run = await triggerDag("div8_frontend_takeoff", identity.runId, conf);
    return NextResponse.json({
      runId: run.dag_run_id,
      state: run.state,
      projectName: submission.projectName,
      extractionRunId: identity.childRunIds.extraction,
    }, { status: 201 });
  } catch (error) {
    const code = error instanceof Error ? error.message : "submit_failed";
    const status = code.startsWith("airflow_http") || code.includes("fetch") ? 503 : 400;
    return NextResponse.json({ error: code }, { status });
  }
}
