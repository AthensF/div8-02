import assert from "node:assert/strict";
import test from "node:test";
import {
  BATCH_TASK, CODEX_ACTIVITY_PREFIX, checkpointProgress, parseExtractionActivity,
  readExtractionActivity, readExtractionPlan,
} from "../lib/extraction-activity";

function marker(payload: Record<string, unknown>) {
  return `${CODEX_ACTIVITY_PREFIX}${JSON.stringify({
    v: 1, batchId: "b".repeat(64), batchOrdinal: 2, at: "2026-01-01T00:00:00Z", ...payload,
  })}`;
}

test("Codex turn completion and validation remain distinct", () => {
  const started = "2026-01-01T00:00:00.000Z";
  const turnCompleted = "2026-01-01T00:00:45.000Z";
  const log = [
    "ordinary task output",
    marker({ v: 1, kind: "batch_started", at: started, batchOrdinal: 2, batchId: "b".repeat(64), setCount: 20, setRefs: ["001", "002"], firstSetRef: "001", lastSetRef: "002" }),
    marker({ v: 1, kind: "codex_event", at: turnCompleted, batchOrdinal: 2, batchId: "b".repeat(64), event: "turn.completed", usage: { input_tokens: 10, output_tokens: 4, unexpected: 99 } }),
  ].join("\n");
  const activity = parseExtractionActivity(log, 1, Date.parse("2026-01-01T00:01:05.000Z"));
  assert.equal(activity.batchOrdinal, 2);
  assert.equal(activity.lifecycle, "events_observed");
  assert.equal(activity.lastEvent, "turn.completed");
  assert.deepEqual(activity.usage, { input_tokens: 10, output_tokens: 4 });
  assert.equal(activity.elapsedSeconds, 65);
  assert.equal(activity.silenceSeconds, 20);
  assert.equal(activity.validatedSets, undefined);
});

test("terminal batch records expose failure and validation truthfully", () => {
  const failure = parseExtractionActivity(
    marker({ v: 1, kind: "batch_failed", at: "2026-01-01T00:02:00Z", batchOrdinal: 3, batchId: "c".repeat(64), errorCode: "codex_timeout" }),
    2,
    Date.parse("2026-01-01T00:03:00Z"),
  );
  assert.equal(failure.lifecycle, "failed");
  assert.equal(failure.errorCode, "codex_timeout");

  const validated = parseExtractionActivity(
    marker({ v: 1, kind: "batch_validated", at: "2026-01-01T00:02:00Z", batchOrdinal: 3, batchId: "c".repeat(64), validatedSets: 20 }),
    2,
  );
  assert.equal(validated.lifecycle, "validated");
  assert.equal(validated.validatedSets, 20);
});

test("malformed or unrelated log lines leave an honest starting state", () => {
  const log = [
    `noise\n${CODEX_ACTIVITY_PREFIX}{not-json`, `${CODEX_ACTIVITY_PREFIX}null`,
    marker({ kind: "batch_validated", validatedSets: 20 }),
    marker({ kind: "codex_event", batchOrdinal: 5, event: "private prompt content" }),
  ].join("\n");
  const activity = parseExtractionActivity(log, 4, Date.parse("2026-01-01T00:00:30Z"));
  assert.deepEqual(activity, {
    batchOrdinal: 5,
    mapIndex: 4,
    lifecycle: "starting",
  });
});

test("uses the mapped attempt and continuation token, not stale activity from a prior try", async (t) => {
  const originalToken = process.env.DIV8_AIRFLOW_API_TOKEN;
  process.env.DIV8_AIRFLOW_API_TOKEN = "synthetic-test-token";
  t.after(() => {
    if (originalToken === undefined) delete process.env.DIV8_AIRFLOW_API_TOKEN;
    else process.env.DIV8_AIRFLOW_API_TOKEN = originalToken;
  });

  const requests: URL[] = [];
  const replies = [
    Response.json({ content: [{ event: marker({ kind: "batch_started", setCount: 2, setRefs: ["001", "025"] }) }], continuation_token: "cursor+1" }),
    Response.json({ content: [{ event: marker({ kind: "codex_event", event: "turn.started" }) }], continuation_token: "cursor+2" }),
    Response.json({ detail: "unavailable" }, { status: 404 }),
    Response.json({ content: [{ event: marker({ kind: "batch_plan", setCounts: [20, 2] }) }] }),
  ];
  t.mock.method(globalThis, "fetch", async (url: string) => {
    requests.push(new URL(url));
    return replies.shift()!;
  });
  const run = "synthetic__mapped:test";
  const running = { task_id: BATCH_TASK, map_index: 1, state: "running", try_number: 2 };
  assert.equal((await readExtractionActivity(run, [running]))?.lifecycle, "starting");
  const activity = await readExtractionActivity(run, [running]);
  assert.deepEqual(activity?.setRefs, ["001", "025"]);
  assert.equal(activity?.lastEvent, "turn.started");
  assert.equal(requests[0].pathname.endsWith(`/dagRuns/synthetic__mapped%3Atest/taskInstances/${BATCH_TASK}/logs/2`), true);
  assert.equal(requests[0].searchParams.get("map_index"), "1");
  assert.equal(requests[1].searchParams.get("token"), "cursor+1");

  const retry = await readExtractionActivity(run, [{ ...running, try_number: 3 }]);
  assert.equal(requests[2].pathname.endsWith("/logs/3"), true);
  assert.equal(requests[2].searchParams.has("token"), false);
  assert.equal(retry?.logUnavailable, true);
  assert.equal(retry?.lastEvent, undefined);
  assert.equal(await readExtractionActivity(run, [{ ...running, state: "failed" }]), undefined);

  const build = [{ task_id: "build_manifest", state: "success", map_index: -1, try_number: 1 }];
  assert.deepEqual(await readExtractionPlan(run, build), [20, 2]);
  assert.deepEqual(await readExtractionPlan(run, build), [20, 2]);
  assert.equal(requests.length, 4);
});

test("validated sets require Airflow success and a matching checkpoint, including a short reused batch", () => {
  const first = { task_id: BATCH_TASK, map_index: 0, state: "success" };
  const final = { task_id: BATCH_TASK, map_index: 1, state: "running" };
  const checkpoints = [
    { BATCH_ORDINAL: 1, STATUS: "succeeded", VALIDATED_SETS: 20, INPUT_TOKENS: 100 },
    { BATCH_ORDINAL: 2, STATUS: "succeeded", VALIDATED_SETS: 2, INPUT_TOKENS: null },
  ];
  assert.deepEqual(checkpointProgress([first, final], checkpoints, [20, 2]), {
    plannedSets: 22, validatedSets: 20, lastRecordedUsage: { batchOrdinal: 1, usage: { input_tokens: 100 } },
  });
  assert.equal(checkpointProgress([first, { ...final, state: "success" }], checkpoints, [20, 2]).validatedSets, 22);
  assert.equal(checkpointProgress([first, final], [], [20, 2]).validatedSets, undefined);
});
