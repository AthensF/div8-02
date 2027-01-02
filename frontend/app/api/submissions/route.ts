import { NextResponse } from "next/server";
import { listDagRuns } from "@/lib/airflow";
import { summarizeDagRuns } from "@/lib/submissions";

export const runtime = "nodejs";
export const maxDuration = 30;

const ORCHESTRATOR = "div8_frontend_takeoff";
const PAGE_SIZE = 100;
const MAX_PAGES = 5;

export async function GET() {
  try {
    const runs = [];
    let total = 0;
    for (let page = 0; page < MAX_PAGES; page += 1) {
      const data = await listDagRuns(ORCHESTRATOR, { limit: PAGE_SIZE, offset: page * PAGE_SIZE });
      total = data.total_entries;
      runs.push(...data.dag_runs);
      if (runs.length >= total || data.dag_runs.length < PAGE_SIZE) break;
    }
    return NextResponse.json({
      submissions: summarizeDagRuns(runs),
      totalEntries: total,
      truncated: total > runs.length,
    });
  } catch {
    return NextResponse.json({ error: "backend_unavailable" }, { status: 503 });
  }
}
