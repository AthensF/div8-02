"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import SiteNav from "@/components/SiteNav";
import type { SubmissionSummary } from "@/lib/types";

function formatDate(value: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString(undefined, {
    year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

function stateLabel(state: SubmissionSummary["state"]) {
  return { queued: "Queued", running: "Processing", success: "Completed", failed: "Failed" }[state];
}

function actionFor(submission: SubmissionSummary) {
  const href = `/?run=${encodeURIComponent(submission.runId)}`;
  return submission.state === "success"
    ? { href, label: "View results" }
    : { href, label: "View progress" };
}

export default function SubmissionsPage() {
  const [submissions, setSubmissions] = useState<SubmissionSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async (showSpinner: boolean) => {
    if (showSpinner) setLoading(true);
    try {
      const response = await fetch("/api/submissions", { cache: "no-store" });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || "backend_unavailable");
      setSubmissions(payload.submissions || []);
      setError(null);
    } catch {
      setError("Submissions are temporarily unavailable. Check that the backend is running.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    const tick = () => { if (!cancelled) load(false); };
    load(true);
    const timer = window.setInterval(tick, 10000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [load]);

  return (
    <main>
      <header className="shell-header">
        <div className="brand"><span>08</span><strong>Division 08 Takeoff</strong></div>
        <div className="header-right"><span className="environment">Airflow · Snowflake · dbt</span><SiteNav /></div>
      </header>

      <section className="panel wide submissions-panel">
        <div className="results-heading">
          <div>
            <div className="eyebrow">Submission history</div>
            <h1>Submissions</h1>
            <p className="lede">
              Shared history of all processing requests accepted by the backend, newest first.
            </p>
          </div>
          <button className="ghost" onClick={() => load(true)} disabled={loading}>
            {loading ? "Refreshing…" : "Refresh"}
          </button>
        </div>

        {error && <div className="error-note">{error}</div>}

        {submissions && submissions.length === 0 && !error && (
          <div className="empty-state">
            <strong>No submissions yet</strong>
            <p>Processing requests appear here after they are submitted and accepted by the backend.</p>
            <Link className="primary link-button" href="/">New submission</Link>
          </div>
        )}

        {submissions && submissions.length > 0 && (
          <div className="submissions-table" role="table" aria-label="Submission history">
            <div className="submissions-row header" role="row">
              <span>Project</span><span>Document</span><span>Submitted by</span><span>Submitted</span><span>Status</span><span>Action</span>
            </div>
            {submissions.map((submission) => {
              const action = actionFor(submission);
              return (
                <div className="submissions-row" role="row" key={submission.runId}>
                  <div className="submission-project">
                    <strong>{submission.projectName}</strong>
                    <small title={submission.runId}><code>{submission.runId.slice(-12)}</code>{submission.resumeFromRunId ? " · resume" : ""}</small>
                  </div>
                  <span className="submission-file" title={submission.fileName}>{submission.fileName}</span>
                  <span>{submission.submittedBy || "—"}</span>
                  <span>{formatDate(submission.submittedAt)}</span>
                  <span><span className={`run-state ${submission.state}`}>{stateLabel(submission.state)}</span></span>
                  <span><Link className="submission-action" href={action.href}>{action.label} →</Link></span>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </main>
  );
}
