import crypto from "node:crypto";
import fs from "node:fs/promises";
import path from "node:path";
import { inboxRoot } from "./server-env";
import type { TakeoffOverrideInput } from "./types";

const EVENT_ID = /^[0-9a-f]{32}$/;
const SET_SCOPE = /^\/hardware_sets\/(0|[1-9][0-9]*)$/;
const MAX_UPLOAD_BYTES = 100 * 1024 * 1024;

export interface UploadedPdf {
  eventId: string;
  fileName: string;
  fileSize: number;
  sha256: string;
}

export function sanitizePdfName(name: string) {
  const base = path.basename(name).replace(/[\\\0-\x1f\x7f]/g, "_").slice(0, 160);
  const safe = base || "document.pdf";
  return safe.toLowerCase().endsWith(".pdf") ? safe : `${safe}.pdf`;
}

export async function storePdf(file: File): Promise<UploadedPdf> {
  if (file.size <= 0) throw new Error("empty_pdf");
  if (file.size > MAX_UPLOAD_BYTES) throw new Error("pdf_too_large");
  const bytes = Buffer.from(await file.arrayBuffer());
  if (!bytes.subarray(0, Math.min(1024, bytes.length)).includes(Buffer.from("%PDF-"))) {
    throw new Error("invalid_pdf_header");
  }
  const eventId = crypto.randomUUID().replaceAll("-", "");
  const fileName = sanitizePdfName(file.name || "document.pdf");
  const directory = path.join(inboxRoot(), eventId);
  await fs.mkdir(directory, { recursive: true, mode: 0o700 });
  const destination = path.join(directory, fileName);
  const partial = `${destination}.partial`;
  await fs.writeFile(partial, bytes, { mode: 0o600 });
  await fs.rename(partial, destination);
  return { eventId, fileName, fileSize: file.size, sha256: crypto.createHash("sha256").update(bytes).digest("hex") };
}

export async function uploadedFile(eventId: string) {
  if (!EVENT_ID.test(eventId)) throw new Error("invalid_event_id");
  const directory = path.join(inboxRoot(), eventId);
  const names = (await fs.readdir(directory).catch(() => [])).filter((name) => name.toLowerCase().endsWith(".pdf"));
  if (names.length !== 1) throw new Error("uploaded_pdf_not_found");
  return { fileName: names[0], pdfPath: `${eventId}/${names[0]}` };
}

function cleanText(value: unknown, label: string, maxLength: number) {
  if (typeof value !== "string" || !value.trim() || value.length > maxLength) {
    throw new Error(`invalid_${label}`);
  }
  return value.trim();
}

export function buildTakeoffEntries(input: {
  basis: unknown;
  unitMode: unknown;
  unit: unknown;
  reason: unknown;
  overrides: unknown;
}) {
  if (input.basis !== "PER_SET" && input.basis !== "PER_OPENING") throw new Error("invalid_quantity_basis");
  const reason = cleanText(input.reason, "config_reason", 500);
  const unitMode = input.unitMode === "printed" || input.unitMode === "override" ? input.unitMode : null;
  if (!unitMode) throw new Error("invalid_unit_mode");
  let unit: string | null = null;
  if (unitMode === "override") {
    unit = cleanText(input.unit, "quantity_unit", 40);
  }
  const entries: Record<string, {
    quantity_basis_override: "PER_SET" | "PER_OPENING" | null;
    quantity_unit_override: string | null;
    reason: string;
    configured_by: string;
  }> = {
    ARTIFACT: {
      quantity_basis_override: input.basis,
      quantity_unit_override: unit,
      reason,
      configured_by: "frontend_user",
    },
  };
  const overrides = Array.isArray(input.overrides) ? input.overrides as TakeoffOverrideInput[] : [];
  if (overrides.length > 100) throw new Error("too_many_overrides");
  for (const override of overrides) {
    if (!override || typeof override.scope !== "string" || !SET_SCOPE.test(override.scope)) {
      throw new Error("invalid_override_scope");
    }
    if (!override.basis && !override.unit?.trim()) continue;
    if (entries[override.scope]) throw new Error("duplicate_override_scope");
    if (override.basis && override.basis !== "PER_SET" && override.basis !== "PER_OPENING") {
      throw new Error("invalid_override_basis");
    }
    entries[override.scope] = {
      quantity_basis_override: override.basis || null,
      quantity_unit_override: override.unit?.trim() || null,
      reason,
      configured_by: "frontend_user",
    };
  }
  return entries;
}

export function newRunIdentity(eventId: string) {
  const token = crypto.randomBytes(6).toString("hex");
  return {
    token,
    runId: `frontend_takeoff__${eventId}__${token}`,
    childRunIds: {
      markdown: `pdf_arrived__${eventId}__${token}`,
      extraction: `semantic_document__${eventId}__${token}`,
      relationalisation: `relational__${eventId}__${token}`,
    },
  };
}

export function validateSubmission(body: Record<string, unknown>) {
  const eventId = typeof body.eventId === "string" ? body.eventId : "";
  if (!EVENT_ID.test(eventId)) throw new Error("invalid_event_id");
  const projectName = cleanText(body.projectName, "project_name", 160);
  let submittedBy: string | null = null;
  if (body.submittedBy !== undefined && body.submittedBy !== null && body.submittedBy !== "") {
    submittedBy = cleanText(body.submittedBy, "submitted_by", 120);
  }
  if (body.attestation !== true) throw new Error("quantity_attestation_required");
  const config = (body.config || {}) as Record<string, unknown>;
  const entries = buildTakeoffEntries({
    basis: config.basis,
    unitMode: config.unitMode,
    unit: config.unit,
    reason: config.reason,
    overrides: config.overrides,
  });
  return { eventId, projectName, entries, submittedBy };
}
