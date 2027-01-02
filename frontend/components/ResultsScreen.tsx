"use client";

import type { ResultsPayload } from "@/lib/types";

function quantity(component: ResultsPayload["components"][number]) {
  if (component.quantity === null) return "Unknown";
  return `${component.quantity.toLocaleString(undefined, { maximumFractionDigits: 4 })} ${component.unit || ""}`.trim();
}

function flagLabel(flag: string) {
  return flag.replaceAll("_", " ");
}

export default function ResultsScreen({
  results,
  loading,
  error,
  onBackToProgress,
  onStartOver,
}: {
  results: ResultsPayload | null;
  loading: boolean;
  error: string | null;
  onBackToProgress: () => void;
  onStartOver: () => void;
}) {
  if (loading || !results) {
    return (
      <section className="panel results-panel">
        <div className="eyebrow">Step 4 · Takeoff results</div>
        <h1>Loading published mart results…</h1>
        {error && <div className="error-note">{error}</div>}
      </section>
    );
  }

  const hasRankedQuantities = results.components.some((component) => component.quantity !== null);
  return (
    <section className="panel results-panel wide">
      <div className="results-heading">
        <div>
          <div className="eyebrow">Step 4 · Takeoff results</div>
          <h1>{hasRankedQuantities ? "Top components by takeoff quantity" : "Published components"}</h1>
          <p className="lede">Results are read from the published Snowflake component marts for this artifact.</p>
        </div>
        <div className="artifact-id"><span>Artifact</span><code>{results.artifactId.slice(0, 18)}…</code></div>
      </div>

      {results.mock && <div className="mock-banner">Synthetic mock results — not extraction output</div>}

      {results.recoveredPublication && (
        <div className="quality-banner">
          <strong>Recovered downstream publication</strong>
          <span>
            The original Airflow attempt remains failed. These marts were published using recovered data for
            the same document and takeoff configuration.
          </span>
        </div>
      )}

      {!hasRankedQuantities && (
        <div className="quality-banner">No numeric takeoff quantities are available to rank. Showing up to 10 published rows for review.</div>
      )}
      {(results.incompleteCount > 0 || results.unresolvedCount > 0 || results.unspecifiedUnitCount > 0) && (
        <div className="quality-banner">
          <strong>Review flags present</strong>
          <span>{results.incompleteCount} incomplete quantities · {results.unresolvedCount} unresolved identities · {results.unspecifiedUnitCount} unspecified units in this top-10 view</span>
        </div>
      )}

      <details className="trace-panel">
        <summary>Result lineage for troubleshooting</summary>
        <p>
          Results are pinned to the exact artifact, relational run and configuration revision that produced them.
          {results.runId && !results.mock && (
            <> Full pipeline trace: <a href={`/api/runs/${encodeURIComponent(results.runId)}/trace`} target="_blank" rel="noreferrer">trace endpoint</a>.</>
          )}
        </p>
        <dl className="trace-grid">
          <div><dt>Canonical artifact</dt><dd><code>{results.artifactId}</code></dd></div>
          <div><dt>Relational run</dt><dd><code>{results.relationalRunId || "—"}</code></dd></div>
          <div><dt>Config revision</dt><dd><code>{results.configRevisionId || "—"}</code></dd></div>
          <div><dt>Orchestrator run</dt><dd><code>{results.runId ? `div8_frontend_takeoff / ${results.runId}` : "—"}</code></dd></div>
        </dl>
      </details>

      <div className="results-table" role="table" aria-label="Top components">
        <div className="results-row header" role="row">
          <span>{hasRankedQuantities ? "#" : ""}</span><span>Component</span><span>Specification</span><span>Manufacturer / finish</span><span>Takeoff</span><span>Contributing sets</span>
        </div>
        {results.components.map((component, index) => (
          <div className="results-row" role="row" key={`${component.componentId}-${index}`}>
            <span className="rank">{component.quantity !== null ? index + 1 : ""}</span>
            <div className="component-cell">
              <strong>{component.description || "Unnamed component"}</strong>
              <small>{component.productCode ? `Code ${component.productCode}` : "No product code"}</small>
              {component.flags.length > 0 && (
                <div className="flags">{component.flags.map((flag) => <em key={flag}>{flagLabel(flag)}</em>)}</div>
              )}
            </div>
            <div className="spec-cell">
              <span>{component.specification || "—"}</span>
              {component.size && <small>{component.size}</small>}
            </div>
            <div className="maker-cell">
              <span>{component.manufacturer || "—"}</span>
              <small>{component.finish || "No finish"}</small>
            </div>
            <div className={`quantity-cell ${component.quantityStatus.toLowerCase()}`}>
              <strong>{quantity(component)}</strong>
              <small>{component.quantityStatus.toLowerCase()}{component.quantityReason ? ` · ${component.quantityReason}` : ""}</small>
            </div>
            <div className="sets-cell">
              {component.contributingSets.length ? component.contributingSets.map((set) => <code key={set}>{set}</code>) : <span>{component.attributionAmbiguous ? "Ambiguous" : "—"}</span>}
              <small>first {Math.min(3, component.contributingSets.length)} in source order</small>
            </div>
          </div>
        ))}
      </div>

      <div className="actions split">
        <button className="ghost" onClick={onBackToProgress}>Pipeline details</button>
        <button className="primary" onClick={onStartOver}>Process another document</button>
      </div>
    </section>
  );
}
