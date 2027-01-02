"use client";

import type { TakeoffOverrideInput } from "@/lib/types";
import type { UploadedFileInfo } from "./UploadScreen";

export interface TakeoffConfigInput {
  basis: "" | "PER_SET" | "PER_OPENING";
  unitMode: "printed" | "override";
  unit: string;
  reason: string;
  overrides: TakeoffOverrideInput[];
  attestation: boolean;
}

export default function ConfigScreen({
  uploaded,
  projectName,
  config,
  busy,
  error,
  onConfig,
  onBack,
  onSubmit,
}: {
  uploaded: UploadedFileInfo;
  projectName: string;
  config: TakeoffConfigInput;
  busy: boolean;
  error: string | null;
  onConfig: (config: TakeoffConfigInput) => void;
  onBack: () => void;
  onSubmit: () => void;
}) {
  const set = <K extends keyof TakeoffConfigInput>(key: K, value: TakeoffConfigInput[K]) => {
    onConfig({ ...config, [key]: value });
  };
  const updateOverride = (index: number, patch: Partial<TakeoffOverrideInput>) => {
    const overrides = config.overrides.map((item, position) => position === index ? { ...item, ...patch } : item);
    set("overrides", overrides);
  };
  const valid = Boolean(
    config.basis
    && config.reason.trim()
    && (config.unitMode === "printed" || config.unit.trim())
    && config.attestation,
  );

  return (
    <section className="panel config-panel">
      <div className="eyebrow">Step 2 · Takeoff configuration</div>
      <h1>Confirm quantity semantics</h1>
      <p className="lede">
        These values become the user-attested <code>TAKEOFF_CONFIG</code> revision used by the existing mart calculation.
      </p>

      <div className="document-strip">
        <span className="file-badge">PDF</span>
        <div><strong>{projectName}</strong><small>{uploaded.fileName}</small></div>
      </div>

      <div className="config-grid">
        <div className="config-block">
          <h2>Quantity basis</h2>
          <p>How each printed component quantity is multiplied.</p>
          <div className="choice-cards">
            <button className={config.basis === "PER_SET" ? "choice selected" : "choice"} onClick={() => set("basis", "PER_SET")}>
              <strong>Per set</strong>
              <span>Count the printed quantity once for each hardware set.</span>
              <code>PER_SET</code>
            </button>
            <button className={config.basis === "PER_OPENING" ? "choice selected" : "choice"} onClick={() => set("basis", "PER_OPENING")}>
              <strong>Per opening</strong>
              <span>Multiply by the enumerated openings in each parent hardware set.</span>
              <code>PER_OPENING</code>
            </button>
          </div>
        </div>

        <div className="config-block">
          <h2>Quantity unit</h2>
          <p>Choose whether printed units are preserved or one unit is applied.</p>
          <div className="segmented">
            <button className={config.unitMode === "printed" ? "selected" : ""} onClick={() => set("unitMode", "printed")}>
              Use printed units
            </button>
            <button className={config.unitMode === "override" ? "selected" : ""} onClick={() => set("unitMode", "override")}>
              Override all
            </button>
          </div>
          {config.unitMode === "override" && (
            <label className="field compact">
              <span>Unit applied where interpretation requires it</span>
              <input value={config.unit} onChange={(event) => set("unit", event.target.value)} placeholder="EA" maxLength={40} />
            </label>
          )}
          {config.unitMode === "printed" && (
            <div className="hint">A null unit override is stored, so extracted quantity units remain authoritative.</div>
          )}
        </div>
      </div>

      <label className="field">
        <span>Configuration reason / provenance</span>
        <textarea
          value={config.reason}
          onChange={(event) => set("reason", event.target.value)}
          rows={3}
          maxLength={500}
        />
      </label>

      <details className="overrides">
        <summary>Hardware-set-level overrides <span>advanced · exact existing positional scopes</span></summary>
        <p>
          Overrides use the backend’s positional keys such as <code>/hardware_sets/0</code>. They are validated when the extracted artifact exists; an unknown scope fails the run rather than being silently ignored.
        </p>
        {config.overrides.map((override, index) => (
          <div className="override-row" key={index}>
            <input value={override.scope} placeholder="/hardware_sets/0" onChange={(event) => updateOverride(index, { scope: event.target.value })} />
            <select value={override.basis || ""} onChange={(event) => updateOverride(index, { basis: event.target.value as TakeoffOverrideInput["basis"] })}>
              <option value="">No basis override</option>
              <option value="PER_SET">PER_SET</option>
              <option value="PER_OPENING">PER_OPENING</option>
            </select>
            <input value={override.unit || ""} placeholder="Unit override" onChange={(event) => updateOverride(index, { unit: event.target.value })} />
            <button className="ghost danger" onClick={() => set("overrides", config.overrides.filter((_, position) => position !== index))}>Remove</button>
          </div>
        ))}
        <button className="ghost" onClick={() => set("overrides", [...config.overrides, { scope: "", basis: "", unit: "" }])}>Add override</button>
      </details>

      <label className="attestation">
        <input type="checkbox" checked={config.attestation} onChange={(event) => set("attestation", event.target.checked)} />
        <span>I confirm these quantity unit and basis semantics for this document and authorize LLM semantic extraction and mart publication using them.</span>
      </label>

      {error && <div className="error-note">{error}</div>}
      <div className="actions split">
        <button className="ghost" onClick={onBack}>Back</button>
        <button className="primary" disabled={!valid || busy} onClick={onSubmit}>
          {busy ? "Submitting…" : "Submit processing request"}
        </button>
      </div>
    </section>
  );
}
