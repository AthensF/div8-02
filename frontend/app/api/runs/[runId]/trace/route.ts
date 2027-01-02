import { NextResponse } from "next/server";
import { getRunTrace } from "@/lib/run-trace";

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ runId: string }> },
) {
  try {
    const { runId } = await params;
    return NextResponse.json(await getRunTrace(runId));
  } catch (error) {
    return NextResponse.json(
      { error: error instanceof Error ? error.message : "trace_unavailable" },
      { status: 404 },
    );
  }
}
