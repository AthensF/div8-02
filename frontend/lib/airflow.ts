import { loadBackendEnv } from "./server-env";

export interface AirflowDagRun {
  dag_run_id: string;
  dag_id: string;
  state: string;
  queued_at?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  conf?: Record<string, unknown>;
}

export interface AirflowDag {
  dag_id: string;
  is_paused?: boolean;
}

export interface AirflowTaskInstance {
  task_id: string;
  map_index: number;
  state: string | null;
  start_date?: string | null;
  end_date?: string | null;
  try_number?: number;
  rendered_map_index?: string | null;
}

function baseUrl() {
  loadBackendEnv();
  return (process.env.DIV8_AIRFLOW_API_URL || "http://127.0.0.1:8092").replace(/\/$/, "");
}

let tokenCache: { value: string; expiresAt: number } | null = null;

function loopbackApi(url: string) {
  try {
    return ["127.0.0.1", "localhost", "::1"].includes(new URL(url).hostname);
  } catch {
    return false;
  }
}

async function apiToken(signal?: AbortSignal | null) {
  if (process.env.DIV8_AIRFLOW_API_TOKEN) return process.env.DIV8_AIRFLOW_API_TOKEN;
  const base = baseUrl();
  if (!loopbackApi(base)) throw new Error("missing_div8_airflow_api_token");
  if (tokenCache && tokenCache.expiresAt > Date.now() + 10_000) return tokenCache.value;
  const response = await fetch(`${base}/auth/token`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({
      username: process.env.DIV8_AIRFLOW_API_USERNAME || "admin",
      password: process.env.DIV8_AIRFLOW_API_PASSWORD || "admin",
    }),
    cache: "no-store",
    signal,
  });
  if (!response.ok) throw new Error(`airflow_auth_http_${response.status}`);
  const payload = await response.json() as { access_token?: string };
  if (!payload.access_token) throw new Error("airflow_auth_token_missing");
  tokenCache = { value: payload.access_token, expiresAt: Date.now() + 10 * 60_000 };
  return payload.access_token;
}

export async function airflowJson<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set("Accept", "application/json");
  if (init?.body) headers.set("Content-Type", "application/json");
  headers.set("Authorization", `Bearer ${await apiToken(init?.signal)}`);
  const response = await fetch(`${baseUrl()}${path}`, { ...init, headers, cache: "no-store" });
  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw new Error(`airflow_http_${response.status}${text ? `:${text.slice(0, 120)}` : ""}`);
  }
  return response.json() as Promise<T>;
}

export function encodedRunId(runId: string) {
  return encodeURIComponent(runId);
}

export async function getDag(dagId: string) {
  return airflowJson<AirflowDag>(`/api/v2/dags/${dagId}`);
}

export async function getDagRun(dagId: string, runId: string) {
  return airflowJson<AirflowDagRun>(`/api/v2/dags/${dagId}/dagRuns/${encodedRunId(runId)}`);
}

export async function getTaskInstances(dagId: string, runId: string) {
  const data = await airflowJson<{ task_instances: AirflowTaskInstance[] }>(
    `/api/v2/dags/${dagId}/dagRuns/${encodedRunId(runId)}/taskInstances?limit=500`,
  );
  return data.task_instances;
}

export async function getXcomValue(dagId: string, runId: string, taskId: string) {
  const data = await airflowJson<{ value?: unknown }>(
    `/api/v2/dags/${dagId}/dagRuns/${encodedRunId(runId)}/taskInstances/${taskId}/xcomEntries/return_value`,
  );
  return data.value;
}

export async function getTaskLogChunk(
  dagId: string,
  runId: string,
  taskId: string,
  tryNumber: number,
  { mapIndex, token, fullContent }: { mapIndex?: number; token?: string; fullContent?: boolean } = {},
) {
  const params = new URLSearchParams();
  if (mapIndex !== undefined) params.set("map_index", String(mapIndex));
  if (token) params.set("token", token);
  if (fullContent) params.set("full_content", "true");
  const data = await airflowJson<{ content?: Array<{ event?: string } | string>; continuation_token?: string | null }>(
    `/api/v2/dags/${dagId}/dagRuns/${encodedRunId(runId)}/taskInstances/${taskId}/logs/${tryNumber}?${params}`,
    { signal: AbortSignal.timeout(2500) },
  );
  return {
    log: (data.content || []).map((row) => typeof row === "string" ? row : row.event || "").join("\n"),
    token: data.continuation_token ?? undefined,
  };
}

export async function getTaskLog(dagId: string, runId: string, taskId: string, tryNumber = 1) {
  return (await getTaskLogChunk(dagId, runId, taskId, tryNumber, { fullContent: true })).log;
}

export async function triggerDag(dagId: string, runId: string, conf: Record<string, unknown>) {
  return airflowJson<AirflowDagRun>(`/api/v2/dags/${dagId}/dagRuns`, {
    method: "POST",
    body: JSON.stringify({ dag_run_id: runId, logical_date: null, conf }),
  });
}

export async function listDagRuns(dagId: string, { limit = 100, offset = 0 }: { limit?: number; offset?: number } = {}) {
  const data = await airflowJson<{ dag_runs: AirflowDagRun[]; total_entries: number }>(
    `/api/v2/dags/${dagId}/dagRuns?limit=${limit}&offset=${offset}`,
  );
  return data;
}
