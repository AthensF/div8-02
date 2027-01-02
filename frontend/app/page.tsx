"use client";

import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import ConfigScreen, { type TakeoffConfigInput } from "@/components/ConfigScreen";
import ProgressScreen from "@/components/ProgressScreen";
import ResultsScreen from "@/components/ResultsScreen";
import SiteNav from "@/components/SiteNav";
import UploadScreen, { type UploadedFileInfo } from "@/components/UploadScreen";
import { mockFailure, mockProgress, mockResults } from "@/lib/mock";
import type { ResultsPayload, RunStatus } from "@/lib/types";

type Step = "upload" | "configure" | "progress" | "results";

const initialConfig: TakeoffConfigInput = {
  basis: "",
  unitMode: "override",
  unit: "",
  reason: "User-confirmed quantity interpretation for this uploaded document.",
  overrides: [],
  attestation: false,
};

function errorMessage(code: string) {
  const messages: Record<string, string> = {
    invalid_pdf_header: "The selected file does not appear to be a valid PDF.",
    pdf_too_large: "The PDF is too large for this upload path.",
    empty_pdf: "The selected PDF is empty.",
    quantity_attestation_required: "Confirm the quantity semantics before submitting.",
    invalid_quantity_basis: "Choose PER_SET or PER_OPENING.",
    invalid_quantity_unit: "Enter a quantity unit or choose printed units.",
    uploaded_pdf_not_found: "The uploaded PDF could not be found on the backend.",
    backend_unavailable: "The backend is unavailable. Check that Airflow and Snowflake settings are configured.",
    airflow_dag_paused: "One or more required Airflow DAGs are paused. Unpause them in the local backend before submitting.",
  };
  if (code.startsWith("airflow_dag_paused")) return messages.airflow_dag_paused;
  return messages[code] || code.replaceAll("_", " ");
}

function Home() {
  const searchParams = useSearchParams();
  const mock = searchParams.get("mock");
  const linkedRunId = searchParams.get("run");
  const [step, setStep] = useState<Step>("upload");
  const [file, setFile] = useState<File | null>(null);
  const [projectName, setProjectName] = useState("");
  const [submittedBy, setSubmittedBy] = useState("");
  const [uploaded, setUploaded] = useState<UploadedFileInfo | null>(null);
  const [config, setConfig] = useState(initialConfig);
  const [busy, setBusy] = useState(false);
  const [resumeBusy, setResumeBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const [status, setStatus] = useState<RunStatus | null>(null);
  const [results, setResults] = useState<ResultsPayload | null>(null);
  const [resultsLoading, setResultsLoading] = useState(false);
  const [resultsError, setResultsError] = useState<string | null>(null);
  const resultsRequest = useRef<AbortController | null>(null);

  useEffect(() => {
    if (!mock) return;
    if (mock === "results") {
      setResults(mockResults);
      setStep("results");
    } else {
      setStatus(mock === "failure" ? mockFailure : mockProgress);
      setStep("progress");
    }
  }, [mock]);

  useEffect(() => {
    if (mock) return;
    if (linkedRunId) {
      resultsRequest.current?.abort();
      setResultsLoading(false);
      setResultsError(null);
      setResults(null);
      setStatus(null);
      setRunId(linkedRunId);
      setStep("progress");
      return;
    }
  }, [mock, linkedRunId]);

  const loadResults = useCallback(async (id: string) => {
    resultsRequest.current?.abort();
    const request = new AbortController();
    resultsRequest.current = request;
    setResultsLoading(true);
    setResultsError(null);
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(id)}/results`, { cache: "no-store", signal: request.signal });
      const payload = await response.json();
      if (request.signal.aborted) return;
      if (!response.ok) throw new Error(payload.error || "results_unavailable");
      setResults(payload);
      setStep("results");
    } catch (error) {
      if (request.signal.aborted) return;
      const code = error instanceof Error ? error.message : "results_unavailable";
      const messages: Record<string, string> = {
        results_not_ready: "No published mart results found for this run. A downstream recovery may not have completed yet.",
        results_not_published: "Mart publication has not completed for this run's results yet.",
        results_backend_unavailable: "Results are temporarily unavailable. Please try again.",
      };
      setResultsError(messages[code] || `Results unavailable (${code.replaceAll("_", " ")})`);
    } finally {
      if (!request.signal.aborted) setResultsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!runId || mock) return;
    let cancelled = false;
    let timer: number | undefined;
    const poll = async () => {
      let terminal = false;
      try {
        const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/status`, { cache: "no-store" });
        const payload = await response.json();
        if (!response.ok) throw new Error(payload.error || "backend_unavailable");
        if (cancelled) return;
        setStatus(payload);
        setBackendError(null);
        if ((payload.state === "success" || payload.recoveredPublication) && !results) {
          await loadResults(runId);
        }
        terminal = payload.state === "success" || (payload.state === "failed"
          && payload.extractionRunState !== "running" && payload.extractionRunState !== "queued");
      } catch (error) {
        if (!cancelled) setBackendError(error instanceof Error ? error.message : "backend_unavailable");
      } finally {
        if (!cancelled && !terminal) timer = window.setTimeout(poll, 5000);
      }
    };
    poll();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [runId, mock, loadResults, results]);

  function selectFile(nextFile: File | null) {
    setFile(nextFile);
    setUploaded(null);
    setFormError(null);
  }

  async function upload() {
    if (!file) return;
    setBusy(true);
    setFormError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const response = await fetch("/api/uploads", { method: "POST", body: form });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || "upload_failed");
      setUploaded(payload);
    } catch (error) {
      setFormError(errorMessage(error instanceof Error ? error.message : "upload_failed"));
    } finally {
      setBusy(false);
    }
  }

  async function submit() {
    if (!uploaded) return;
    setBusy(true);
    setFormError(null);
    try {
      const response = await fetch("/api/runs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          eventId: uploaded.eventId,
          projectName,
          submittedBy: submittedBy.trim() || undefined,
          config,
          attestation: config.attestation,
        }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || "submit_failed");
      window.history.replaceState(null, "", `/?run=${encodeURIComponent(payload.runId)}`);
      setRunId(payload.runId);
      setResults(null);
      setStatus(null);
      setStep("progress");
    } catch (error) {
      setFormError(errorMessage(error instanceof Error ? error.message : "submit_failed"));
    } finally {
      setBusy(false);
    }
  }

  async function resume() {
    if (!runId) return;
    setResumeBusy(true);
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/resume`, { method: "POST" });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || "resume_failed");
      window.history.replaceState(null, "", `/?run=${encodeURIComponent(payload.runId)}`);
      setRunId(payload.runId);
      setStatus(null);
      setResults(null);
    } catch (error) {
      setBackendError(error instanceof Error ? error.message : "resume_failed");
    } finally {
      setResumeBusy(false);
    }
  }

  function startOver() {
    resultsRequest.current?.abort();
    setResultsLoading(false);
    if (linkedRunId) window.history.replaceState(null, "", "/");
    setStep("upload");
    setFile(null);
    setUploaded(null);
    setRunId(null);
    setStatus(null);
    setResults(null);
    setBackendError(null);
    setResultsError(null);
    setFormError(null);
    setConfig(initialConfig);
  }

  return (
    <main>
      <header className="shell-header">
        <div className="brand"><span>08</span><strong>Division 08 Takeoff</strong></div>
        <div className="header-right"><span className="environment">Airflow · Snowflake · dbt</span><SiteNav /></div>
      </header>
      <nav className="stepper" aria-label="Workflow">
        {["Upload", "Configure", "Progress", "Results"].map((label, index) => {
          const keys: Step[] = ["upload", "configure", "progress", "results"];
          const active = keys.indexOf(step) >= index;
          const current = keys[index] === step;
          return <span key={label} className={`${active ? "active" : ""}${current ? " current" : ""}`}>{label}</span>;
        })}
      </nav>

      {step === "upload" && (
        <UploadScreen
          file={file}
          projectName={projectName}
          submittedBy={submittedBy}
          uploaded={uploaded}
          busy={busy}
          error={formError}
          onFile={selectFile}
          onProjectName={setProjectName}
          onSubmittedBy={setSubmittedBy}
          onUpload={upload}
          onContinue={() => setStep("configure")}
        />
      )}
      {step === "configure" && uploaded && (
        <ConfigScreen
          uploaded={uploaded}
          projectName={projectName}
          config={config}
          busy={busy}
          error={formError}
          onConfig={setConfig}
          onBack={() => setStep("upload")}
          onSubmit={submit}
        />
      )}
      {step === "progress" && (
        <ProgressScreen
          status={status}
          backendError={backendError}
          resultsError={resultsError}
          resumeBusy={resumeBusy}
          resultsBusy={resultsLoading}
          onResume={resume}
          onStartOver={startOver}
          onViewResults={() => { if (runId) loadResults(runId); }}
        />
      )}
      {step === "results" && (
        <ResultsScreen
          results={results}
          loading={resultsLoading}
          error={backendError}
          onBackToProgress={() => setStep("progress")}
          onStartOver={startOver}
        />
      )}
    </main>
  );
}

export default function Page() {
  return <Suspense><Home /></Suspense>;
}
