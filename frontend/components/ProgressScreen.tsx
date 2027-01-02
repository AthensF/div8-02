"use client";

import type { RunStatus } from "@/lib/types";

function formatElapsed(seconds?: number | null) {
  if (seconds === null || seconds === undefined) return "—";
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  if (minutes < 60) return `${minutes}m ${remainder}s`;
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

function stateLabel(state: string) {
  return { pending: "Pending", queued: "Queued", running: "Running", success: "Complete", failed: "Failed" }[state] || state;
}

export default function ProgressScreen({
  status,
  backendError,
  resumeBusy,
  onResume,
  onStartOver,
  onViewResults,
}: {
  status: RunStatus | null;
  backendError: string | null;
  resumeBusy: boolean;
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

  const current = status.stages.find((stage) => stage.state === "running" || stage.state === "queued");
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
        <span className={`run-state ${status.state}`}>{status.state.replace("_", " ")}</span>
        {current && <span>Current stage: <strong>{current.label}</strong></span>}
        <code>{status.runId}</code>
      </div>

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

      {status.extraction && (
        <div className="batch-card">
          <div>
            <strong>Semantic extraction batches</strong>
            <span>{status.extraction.succeeded}/{status.extraction.total} complete</span>
          </div>
          <div className="batch-bar">
            {status.extraction.total > 0 && <i style={{ width: `${(status.extraction.succeeded / status.extraction.total) * 100}%` }} />}
          </div>
          <div className="batch-counts">
            <span>{status.extraction.running} running</span>
            <span>{status.extraction.pending} pending</span>
            <span>{status.extraction.failed} failed</span>
          </div>
          {status.extraction.errors.length > 0 && (
            <div className="batch-errors">
              {status.extraction.errors.slice(0, 4).map((error) => <code key={error.ordinal}>batch {error.ordinal}: {error.code}</code>)}
            </div>
          )}
        </div>
      )}

      {status.failure && (
        <div className="failure-card">
          <strong>{status.failure.code}</strong>
          <p>{status.failure.message}</p>
          {status.canResume && (
            <button className="primary" disabled={resumeBusy} onClick={onResume}>
              {resumeBusy ? "Starting resumed run…" : "Resume using extraction checkpoints"}
            </button>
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

      <div className="actions split">
        <button className="ghost" onClick={onStartOver}>Start a new document</button>
        {status.state === "success" && <button className="primary" onClick={onViewResults}>View takeoff results</button>}
      </div>
    </section>
  );
}
