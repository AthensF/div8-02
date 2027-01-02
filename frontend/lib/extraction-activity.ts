import { getTaskLogChunk, type AirflowTaskInstance } from "./airflow";
import type { BatchProgress, ExtractionActivity, TokenUsage } from "./types";

export const CODEX_ACTIVITY_PREFIX = "DIV8_CODEX_ACTIVITY:";
export const BATCH_REGISTRY_TABLE = "BOOTCAMP.STUDENT_MOMO98_DIV8.SEMANTIC_EXTRACTION_BATCH_REGISTRY";
export const EXTRACTION_DAG = "semantic_extraction_batched";
export const BATCH_TASK = "extract_and_validate_batch";
const USAGE_KEYS = ["input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens"] as const;
const EVENTS = new Set(["thread.started", "turn.started", "item.started", "item.updated", "item.completed",
  "turn.completed", "turn.failed", "error"]);
const ERROR_CODE = /^[a-z0-9_]{1,60}(?::[a-z0-9_,]{1,100})?$/;

function validTimestamp(value: unknown) {
  return typeof value === "string" && Number.isFinite(Date.parse(value)) ? value : undefined;
}

function positiveInteger(value: unknown) {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0 ? value : undefined;
}

function cleanRefs(value: unknown) {
  if (!Array.isArray(value)) return undefined;
  const refs = value.filter((item): item is string => typeof item === "string" && /^[A-Za-z0-9./\- \t]{1,80}$/.test(item)).slice(0, 90);
  return refs.length ? refs : undefined;
}

function cleanUsage(value: unknown): TokenUsage | undefined {
  if (!value || typeof value !== "object" || Array.isArray(value)) return undefined;
  const fields = value as Record<string, unknown>;
  const usage: TokenUsage = {};
  for (const key of USAGE_KEYS) {
    const count = fields[key] ?? fields[key.toUpperCase()];
    if (typeof count === "number" && Number.isSafeInteger(count) && count >= 0) usage[key] = count;
  }
  return Object.keys(usage).length ? usage : undefined;
}

function* activityRecords(log: string): Generator<Record<string, unknown>> {
  for (const line of log.split("\n")) {
    if (!line.startsWith(CODEX_ACTIVITY_PREFIX) || line.length > 16_384) continue;
    try {
      const record = JSON.parse(line.slice(CODEX_ACTIVITY_PREFIX.length));
      if (record?.v === 1 && typeof record.kind === "string") yield record;
    } catch {
      // A missing or incomplete marker does not affect run status.
    }
  }
}

export function parseExtractionActivity(
  log: string, mapIndex: number, now = Date.now(), previous?: ExtractionActivity,
): ExtractionActivity {
  const activity: ExtractionActivity = previous?.mapIndex === mapIndex
    ? { ...previous }
    : { batchOrdinal: mapIndex + 1, mapIndex, lifecycle: "starting" };

  for (const payload of activityRecords(log)) {
    const at = validTimestamp(payload.at);
    const id = payload.batchId;
    if (!at || payload.batchOrdinal !== activity.batchOrdinal || typeof id !== "string"
      || !/^[a-f0-9]{64}$/.test(id) || (activity.batchId && activity.batchId !== id)) continue;

    if (payload.kind === "batch_started") {
      const count = positiveInteger(payload.setCount);
      if (!count || count > 90) continue;
      activity.startedAt = at;
      activity.setCount = count;
      activity.setRefs = cleanRefs(payload.setRefs);
    } else if (payload.kind === "codex_event" && typeof payload.event === "string" && EVENTS.has(payload.event)) {
      activity.lastEvent = payload.event;
      activity.lastEventAt = at;
      activity.lastItemType = payload.event.startsWith("item.")
        && (payload.itemType === "agent_message" || payload.itemType === "reasoning" || payload.itemType === "other")
        ? payload.itemType : undefined;
      if (payload.event === "turn.completed") activity.usage = cleanUsage(payload.usage);
      if (activity.lifecycle === "starting") activity.lifecycle = "events_observed";
    } else if (payload.kind === "batch_failed") {
      activity.lifecycle = "failed";
      if (typeof payload.errorCode === "string" && ERROR_CODE.test(payload.errorCode)) activity.errorCode = payload.errorCode;
    } else if (payload.kind === "batch_validated") {
      activity.lifecycle = "validated";
      activity.validatedSets = positiveInteger(payload.validatedSets);
    } else {
      continue;
    }
    activity.batchId = id;
  }

  return withTimes(activity, now);
}

function withTimes(activity: ExtractionActivity, now: number): ExtractionActivity {
  const started = activity.startedAt ? Date.parse(activity.startedAt) : Number.NaN;
  if (Number.isFinite(started)) {
    activity.elapsedSeconds = Math.max(0, Math.round((now - started) / 1000));
  }
  const lastEvent = activity.lastEventAt ? Date.parse(activity.lastEventAt) : Number.NaN;
  if (Number.isFinite(lastEvent)) {
    activity.silenceSeconds = Math.max(0, Math.round((now - lastEvent) / 1000));
  } else if (activity.elapsedSeconds !== undefined) {
    activity.silenceSeconds = activity.elapsedSeconds;
  }
  return activity;
}

function parseSetCounts(log: string) {
  for (const { kind, setCounts } of activityRecords(log)) {
    if (kind === "batch_plan" && Array.isArray(setCounts) && setCounts.length > 0 && setCounts.length <= 4096
      && setCounts.every((count) => positiveInteger(count) && count <= 90)) return setCounts as number[];
  }
}

function remember<T>(cache: Map<string, T>, key: string, value: T) {
  cache.delete(key);
  cache.set(key, value);
  if (cache.size > 32) cache.delete(cache.keys().next().value!);
}

const activeLogs = new Map<string, { token?: string; activity: ExtractionActivity }>();
const batchPlans = new Map<string, { counts?: number[]; checkedAt: number }>();

export async function readExtractionPlan(runId: string, tasks: AirflowTaskInstance[]) {
  const task = tasks.find((item) => item.task_id === "build_manifest" && item.state === "success");
  if (!task) return undefined;
  const attempt = task.try_number || 1;
  const key = JSON.stringify([runId, attempt]);
  const previous = batchPlans.get(key);
  if (previous && (previous.counts || previous.checkedAt > Date.now() - 30_000)) return previous.counts;
  try {
    const { log } = await getTaskLogChunk(EXTRACTION_DAG, runId, task.task_id, attempt, { fullContent: true });
    const counts = parseSetCounts(log);
    remember(batchPlans, key, { counts, checkedAt: Date.now() });
    return counts;
  } catch {
    return undefined;
  }
}

export async function readExtractionActivity(runId: string, tasks: AirflowTaskInstance[]) {
  const task = tasks.find((item) => item.task_id === BATCH_TASK && item.map_index >= 0 && item.state === "running");
  if (!task) return undefined;
  const attempt = task.try_number || 1;
  const key = JSON.stringify([runId, task.map_index, attempt]);
  const previous = activeLogs.get(key);
  try {
    const { log, token } = await getTaskLogChunk(EXTRACTION_DAG, runId, task.task_id, attempt, {
      mapIndex: task.map_index, token: previous?.token,
    });
    const activity = parseExtractionActivity(log, task.map_index, Date.now(), previous?.token ? previous.activity : undefined);
    activity.startedAt ??= validTimestamp(task.start_date);
    // Another status request may have advanced this attempt's cursor first.
    if (activeLogs.get(key) === previous) remember(activeLogs, key, { activity, token });
    return withTimes({ ...activity }, Date.now());
  } catch {
    // A stale Airflow cursor should not prevent the next poll from reading the log.
    if (activeLogs.get(key) === previous && previous?.token) remember(activeLogs, key, { activity: previous.activity });
    return withTimes({
      batchOrdinal: task.map_index + 1, mapIndex: task.map_index, lifecycle: "starting",
      startedAt: validTimestamp(task.start_date), ...previous?.activity, logUnavailable: true,
    }, Date.now());
  }
}

export function checkpointProgress(
  tasks: AirflowTaskInstance[], rows: Array<Record<string, unknown>>, counts?: number[],
): Pick<BatchProgress, "plannedSets" | "validatedSets" | "lastRecordedUsage"> {
  const batches = tasks.filter((task) => task.task_id === BATCH_TASK && task.map_index >= 0);
  const byOrdinal = new Map(rows.map((row) => [Number(row.BATCH_ORDINAL ?? row.batch_ordinal), row]));
  const succeeded = batches.filter((task) => task.state === "success");
  const plannedSets = counts?.reduce((total, count) => total + count, 0);
  let validatedSets: number | undefined;
  if (counts && batches.length === counts.length) {
    const confirmed = succeeded.map(({ map_index }) => {
      const row = byOrdinal.get(map_index + 1);
      const count = Number(row?.VALIDATED_SETS ?? row?.validated_sets);
      return (row?.STATUS ?? row?.status) === "succeeded" && count === counts[map_index] ? count : undefined;
    });
    if (confirmed.every((count): count is number => count !== undefined)) {
      validatedSets = confirmed.reduce((total, count) => total + count, 0);
    }
  }
  const newestFirst = batches
    .filter((task) => task.state === "success" || task.state === "failed")
    .sort((a, b) => (b.end_date ?? "").localeCompare(a.end_date ?? "") || b.map_index - a.map_index);
  for (const task of newestFirst) {
    const row = byOrdinal.get(task.map_index + 1);
    if ((row?.STATUS ?? row?.status) !== (task.state === "success" ? "succeeded" : "failed")) continue;
    const usage = cleanUsage(row);
    if (usage) return { plannedSets, validatedSets, lastRecordedUsage: { batchOrdinal: task.map_index + 1, usage } };
  }
  return { plannedSets, validatedSets };
}
