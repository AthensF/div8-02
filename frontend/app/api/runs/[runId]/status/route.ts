import { NextResponse } from "next/server";
import { getRunStatus } from "@/lib/run-status";

export const runtime = "nodejs";
export const maxDuration = 30;

interface Params {
  params: Promise<{ runId: string }>;
}

export async function GET(_request: Request, { params }: Params) {
  const { runId } = await params;
  try {
    return NextResponse.json(await getRunStatus(runId));
  } catch (error) {
    const message = error instanceof Error ? error.message : "backend_unavailable";
    const status = message.startsWith("airflow_http_404") ? 404 : 503;
    return NextResponse.json({ error: status === 404 ? "run_not_found" : "backend_unavailable" }, { status });
  }
}
