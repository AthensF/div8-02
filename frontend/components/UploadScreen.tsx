"use client";

import { useRef, useState } from "react";

export interface UploadedFileInfo {
  eventId: string;
  fileName: string;
  fileSize: number;
  sha256: string;
}

function formatBytes(bytes: number) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function UploadScreen({
  file,
  projectName,
  submittedBy,
  uploaded,
  busy,
  error,
  onFile,
  onProjectName,
  onSubmittedBy,
  onUpload,
  onContinue,
}: {
  file: File | null;
  projectName: string;
  submittedBy: string;
  uploaded: UploadedFileInfo | null;
  busy: boolean;
  error: string | null;
  onFile: (file: File | null) => void;
  onProjectName: (value: string) => void;
  onSubmittedBy: (value: string) => void;
  onUpload: () => void;
  onContinue: () => void;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [selectionError, setSelectionError] = useState<string | null>(null);
  const selectFile = (selected: File | null | undefined) => {
    if (!selected) return;
    if (!selected.name.toLowerCase().endsWith(".pdf")) {
      setSelectionError("Choose a file with a .pdf extension.");
      onFile(null);
      return;
    }
    setSelectionError(null);
    onFile(selected);
    if (!projectName) {
      onProjectName(selected.name.replace(/\.pdf$/i, "").replace(/[._-]+/g, " ").trim());
    }
  };

  return (
    <section className="panel upload-panel">
      <div className="eyebrow">Step 1 · Document upload</div>
      <h1>Upload a Division 08 hardware schedule PDF</h1>
      <p className="lede">
        The document remains untouched until you explicitly submit processing. No extraction or inference starts at upload time.
      </p>

      <div
        className={`dropzone${dragging ? " dragging" : ""}${file ? " has-file" : ""}`}
        onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          selectFile(event.dataTransfer.files?.[0]);
        }}
        onClick={() => inputRef.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(event) => { if (event.key === "Enter") inputRef.current?.click(); }}
      >
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf,.pdf"
          hidden
          onChange={(event) => selectFile(event.target.files?.[0])}
        />
        <div className="drop-icon">PDF</div>
        {file ? (
          <>
            <strong>{file.name}</strong>
            <span>{formatBytes(file.size)} · selected</span>
          </>
        ) : (
          <>
            <strong>Drag and drop your PDF here</strong>
            <span>or click to choose a file</span>
          </>
        )}
      </div>

      <label className="field">
        <span>Project name</span>
        <input
          value={projectName}
          onChange={(event) => onProjectName(event.target.value)}
          placeholder="e.g. Community hospital hardware schedule"
          maxLength={160}
        />
      </label>

      <label className="field">
        <span>Your name <small>(optional — shown in submission history)</small></span>
        <input
          value={submittedBy}
          onChange={(event) => onSubmittedBy(event.target.value)}
          placeholder="e.g. A. Estimator"
          maxLength={120}
        />
      </label>

      {uploaded && (
        <div className="success-note">
          <span className="status-dot success" />
          <div>
            <strong>{uploaded.fileName}</strong> is stored for processing.
            <small>SHA-256 {uploaded.sha256.slice(0, 16)}… · no pipeline run has started</small>
          </div>
        </div>
      )}
      {(selectionError || error) && <div className="error-note">{selectionError || error}</div>}

      <div className="actions">
        {!uploaded ? (
          <button className="primary" disabled={!file || !projectName.trim() || busy} onClick={onUpload}>
            {busy ? "Uploading…" : "Upload document"}
          </button>
        ) : (
          <button className="primary" onClick={onContinue}>Configure takeoff</button>
        )}
      </div>
    </section>
  );
}
