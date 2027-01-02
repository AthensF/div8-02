import { NextResponse } from "next/server";
import { getDagRun, triggerDag } from "@/lib/airflow";
import { newRunIdentity } from "@/lib/run-submit";

export const runtime = "nodejs";
export const maxDuration = 30;

interface Params {
  params: Promise<{ runId: string }>;
}

export async function POST(_request: Request, { params }: Params) {
  const { runId } = await params;
  try {
    const prior = await getDagRun("div8_frontend_takeoff", runId);
    const conf = { ...(prior.conf || {}) } as Record<string, unknown>;
    const children = (conf.child_run_ids || {}) as Record<string, unknown>;
    if (typeof children.extraction !== "string" || typeof conf.event_id !== "string") {
      return NextResponse.json({ error: "resume_source_unavailable" }, { status: 409 });
    }
    const identity = newRunIdentity(conf.event_id);
    const nextConf = {
      ...conf,
      orchestration_token: identity.token,
      child_run_ids: identity.childRunIds,
      resume_from_run_id: children.extraction,
    };
    const run = await triggerDag("div8_frontend_takeoff", identity.runId, nextConf);
    return NextResponse.json({
      runId: run.dag_run_id,
      state: run.state,
      resumedFromExtractionRunId: children.extraction,
    }, { status: 201 });
  } catch (error) {
    const message = error instanceof Error ? error.message : "backend_unavailable";
    const status = message.startsWith("airflow_http_404") ? 404 : 503;
    return NextResponse.json({ error: status === 404 ? "run_not_found" : "backend_unavailable" }, { status });
  }
}
