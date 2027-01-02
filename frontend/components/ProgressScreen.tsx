"use client";

import type { RunStatus, TokenUsage } from "@/lib/types";

function formatElapsed(seconds?: number | null) {
  if (seconds === null || seconds === undefined) return "—";
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  if (minutes < 60) return `${minutes}m ${remainder}s`;
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

function stateLabel(state: string) {
  return { pending: "Pending", queued: "Queued", running: "Running", success: "Complete", failed: "Failed", blocked: "Not run" }[state] || state;
}

function codexEventLabel(event: string | undefined, lifecycle: string) {
  if (!event) return "No Codex lifecycle event observed yet";
  if (event === "thread.started") return "Codex session established";
  if (event === "turn.started") return "Codex extraction turn started";
  if (event === "turn.completed") return lifecycle === "events_observed" ? "Codex turn completed; validation pending" : "Codex turn completed";
  if (event === "turn.failed") return "Codex turn failed";
  if (event === "error") return "Codex reported an error";
  if (event === "item.started") return "Codex operation started";
  if (event === "item.updated") return "Codex operation updated";
  if (event === "item.completed") return "Codex operation completed";
  return "Codex activity observed";
}

function hardwareSetSummary(count?: number, refs?: string[]) {
  if (!count) return "Not reported yet";
  const first = refs?.length === count ? refs[0] : undefined;
  const last = refs?.length === count ? refs.at(-1) : undefined;
  if (first && last && first !== last) return `${count} sets · first ${first} · last ${last}`;
  if (first) return `${count} sets · ${first}`;
  return `${count} sets`;
}

function formatUsage(usage: TokenUsage) {
  return `${usage.input_tokens?.toLocaleString() ?? "—"} in / ${usage.output_tokens?.toLocaleString() ?? "—"} out`;
}

function lifecycleLabel(lifecycle: string) {
  return {
    starting: "Waiting for Codex activity",
    events_observed: "Codex activity observed",
    failed: "Batch failure reported",
    validated: "Checkpoint saved; waiting for Airflow",
  }[lifecycle] || lifecycle;
}

export default function ProgressScreen({
  status,
  backendError,
  resultsError,
  resumeBusy,
  resultsBusy,
  onResume,
  onStartOver,
  onViewResults,
}: {
  status: RunStatus | null;
  backendError: string | null;
  resultsError: string | null;
  resumeBusy: boolean;
  resultsBusy: boolean;
  onResume: () => void;
  onStartOver: () => void;
  onViewResults: () => void;
}) {
  if (!status) {
    return (
      <section className="panel progress-panel">
        <div className="eyebrow">Step 3 · Processing progress</div>
        <h1>Connecting to the backend…</h1>
        <p className="lede">Run status is recovered from Airflow after a page refresh.</p>
        {backendError && <div className="error-note">Backend unavailable. Airflow status could not be reached.</div>}
      </section>
    );
  }

  const current = status.state === "failed"
    ? status.stages.find((stage) => stage.key === status.failure?.stage)
    : status.stages.find((stage) => stage.state === "running" || stage.state === "queued");
  const { extractionActivity: activity, extraction } = status;
  return (
    <section className="panel progress-panel">
      <div className="progress-heading">
        <div>
          <div className="eyebrow">Step 3 · Processing progress</div>
          <h1>{status.projectName}</h1>
          <p className="lede">
            This can take several minutes or longer. Progress below is reported from Airflow and the extraction registry; no percentage is estimated.
          </p>
        </div>
        <div className="elapsed">
          <span>Elapsed</span>
          <strong>{formatElapsed(status.elapsedSeconds)}</strong>
        </div>
      </div>

      {status.mock && <div className="mock-banner">Synthetic mock state — not extraction output</div>}
      {backendError && <div className="error-note">Backend unavailable. The displayed state may be stale.</div>}

      <div className="run-meta">
        <span className={`run-state ${status.recoveredPublication ? "success" : status.state}`}>
          {status.recoveredPublication ? "Results recovered" : status.state.replace("_", " ")}
        </span>
        {current && <span>{status.state === "failed" ? "Failed stage" : "Current stage"}: <strong>{current.label}</strong></span>}
        <code>{status.runId}</code>
      </div>

      {status.state === "failed" && (status.extractionRunState === "running" || status.extractionRunState === "queued") && (
        <p className="activity-note">The extraction child run is still {status.extractionRunState} in Airflow. Its status will keep updating here.</p>
      )}

      <ol className="pipeline">
        {status.stages.map((stage, index) => (
          <li key={stage.key} className={`stage ${stage.state}`}>
            <div className="stage-marker"><span>{index + 1}</span></div>
            <div className="stage-content">
              <div className="stage-title">
                <strong>{stage.label}</strong>
                <span>{stateLabel(stage.state)}</span>
              </div>
              {stage.detail && <p>{stage.detail}</p>}
            </div>
          </li>
        ))}
      </ol>

      {extraction && (
        <div className="batch-card">
          <div>
            <strong>Semantic extraction batches</strong>
            <span>{extraction.succeeded}/{extraction.total} complete</span>
          </div>
          <div className="batch-bar">
            {extraction.total > 0 && <i style={{ width: `${(extraction.succeeded / extraction.total) * 100}%` }} />}
          </div>
          <div className="batch-counts">
            <span>{extraction.running} running</span>
            <span>{extraction.pending} pending</span>
            <span>{extraction.failed} failed</span>
          </div>
          {extraction.plannedSets !== undefined && (
            <p className="activity-note">
              {extraction.validatedSets !== undefined
                ? <><strong>{extraction.validatedSets} of {extraction.plannedSets}</strong> hardware sets validated in batch checkpoints</>
                : <>{extraction.plannedSets} hardware sets planned · validated count unavailable</>}
            </p>
          )}
          {activity && (
            <div className="activity-panel">
              <div className="activity-heading">
                <strong>Current Codex batch activity</strong>
                <span>Batch {activity.batchOrdinal} of {extraction.total} · {lifecycleLabel(activity.lifecycle)}</span>
              </div>
              <div className="activity-grid">
                <div>
                  <span>Hardware sets in batch</span>
                  <strong>{hardwareSetSummary(activity.setCount, activity.setRefs)}</strong>
                </div>
                <div>
                  <span>Current batch elapsed</span>
                  <strong>{formatElapsed(activity.elapsedSeconds)}</strong>
                </div>
                <div>
                  <span>Last Codex event</span>
                  <strong title={activity.lastEventAt}>{codexEventLabel(activity.lastEvent, activity.lifecycle)}</strong>
                  <small>
                    {activity.logUnavailable
                      ? "Unable to read live task logs."
                      : activity.lastEvent && activity.silenceSeconds !== undefined
                        ? `${formatElapsed(activity.silenceSeconds)} since the last event`
                        : "Waiting for the first event"}
                  </small>
                </div>
                <div>
                  <span>Token usage</span>
                  <strong>{activity.usage ? formatUsage(activity.usage) : "Reported at turn completion"}</strong>
                </div>
              </div>
              {activity.setRefs && (
                <div className="set-ref-list" aria-label="Hardware set references in this batch">
                  {activity.setRefs.map((ref, index) => <code key={`${ref}-${index}`}>{ref}</code>)}
                </div>
              )}
              {activity.errorCode && <div className="error-note">Observed batch error: <code>{activity.errorCode}</code></div>}
              <p className="activity-note">
                Codex may go quiet while generating a response. A completed turn is not a validated checkpoint.
              </p>
            </div>
          )}
          {extraction.lastRecordedUsage && (
            <p className="activity-note">
              Batch {extraction.lastRecordedUsage.batchOrdinal} recorded token usage: {formatUsage(extraction.lastRecordedUsage.usage)}
            </p>
          )}
          {extraction.errors.length > 0 && (
            <div className="batch-errors">
              {extraction.errors.slice(0, 4).map((error) => <code key={error.ordinal}>batch {error.ordinal}: {error.code}</code>)}
            </div>
          )}
        </div>
      )}

      {status.failure && (
        <div className="failure-card">
          <strong>{status.failure.code}</strong>
          <p>{status.failure.message}</p>
          {status.recoveredPublication ? (
            <div className="recovery-notice">
              <strong>Results recovered downstream</strong>
              <p>
                A later relationalisation run completed and published mart results for this document&apos;s
                canonical artifact using this run&apos;s exact takeoff configuration. This run&apos;s history is
                unchanged, but the results are available.
              </p>
              <button className="primary" disabled={resultsBusy} onClick={onViewResults}>
                {resultsBusy ? "Loading recovered results…" : "View recovered results"}
              </button>
            </div>
          ) : (
            <>
              {status.canResume && (
                  <button className="primary" disabled={resumeBusy || resultsBusy} onClick={onResume}>
                  {resumeBusy ? "Starting resumed run…" : "Resume using extraction checkpoints"}
                </button>
              )}
              {!status.mock && (
                <>
                  <button className="ghost" disabled={resultsBusy || resumeBusy} onClick={onViewResults}>
                    {resultsBusy ? "Checking published marts…" : "Check for published results"}
                  </button>
                  <p className="activity-note">
                    If a later relationalisation run already published marts for this document&apos;s canonical artifact
                    with this run&apos;s exact takeoff configuration, they can be viewed without rerunning extraction.
                  </p>
                </>
              )}
            </>
          )}
        </div>
      )}

      <details className="trace-panel">
        <summary>Traceability for troubleshooting</summary>
        <p>
          These identifiers correlate Airflow runs, pipeline artifacts and Snowflake rows.
          {status.mock
            ? " Synthetic preview identifiers are shown for layout only."
            : <> A machine-readable version is available at <a href={`/api/runs/${encodeURIComponent(status.runId)}/trace`} target="_blank" rel="noreferrer">the trace endpoint</a>.</>}
        </p>
        <dl className="trace-grid">
          <div><dt>Orchestrator run</dt><dd><code>div8_frontend_takeoff / {status.runId}</code></dd></div>
          <div><dt>PDF event</dt><dd><code>{status.artifacts.eventId || "—"}</code></dd></div>
          <div><dt>Markdown run</dt><dd><code>{status.artifacts.childRunIds?.markdown ? `div8_bridgeport_markdown / ${status.artifacts.childRunIds.markdown}` : "—"}</code></dd></div>
          <div><dt>Extraction run</dt><dd><code>{status.artifacts.childRunIds?.extraction ? `semantic_extraction_batched / ${status.artifacts.childRunIds.extraction}` : "—"}</code></dd></div>
          <div><dt>Relationalisation run</dt><dd><code>{status.artifacts.childRunIds?.relationalisation ? `div8_relationalisation / ${status.artifacts.childRunIds.relationalisation}` : "—"}</code></dd></div>
          <div><dt>Markdown conversion</dt><dd><code>{status.artifacts.markdownConversionId || "—"}</code></dd></div>
          <div><dt>Extraction ID</dt><dd><code>{status.artifacts.extractionId || "—"}</code></dd></div>
          <div><dt>Canonical artifact</dt><dd><code>{status.artifacts.canonicalArtifactId || "—"}</code></dd></div>
          <div><dt>Relational run</dt><dd><code>{status.artifacts.relationalRunId || "—"}</code></dd></div>
          <div><dt>Config revision</dt><dd><code>{status.artifacts.configRevisionId || "—"}</code></dd></div>
          <div><dt>Mart run</dt><dd><code>{status.artifacts.martRunId || "—"}</code></dd></div>
        </dl>
      </details>

      {resultsError && <div className="error-note">{resultsError}</div>}

      <div className="actions split">
        <button className="ghost" onClick={onStartOver}>Start a new document</button>
        {status.state === "success" && (
          <button className="primary" disabled={resultsBusy} onClick={onViewResults}>
            {resultsBusy ? "Loading results…" : "View takeoff results"}
          </button>
        )}
      </div>
    </section>
  );
}
