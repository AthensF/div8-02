export type StageKey =
  | "ingestion"
  | "markdown"
  | "integrity"
  | "batching"
  | "extraction"
  | "canonicalisation"
  | "relationalisation"
  | "marts";

export type StageState = "pending" | "queued" | "running" | "success" | "failed";

export interface PipelineStage {
  key: StageKey;
  label: string;
  state: StageState;
  detail?: string;
  startedAt?: string | null;
  endedAt?: string | null;
}

export interface BatchProgress {
  total: number;
  succeeded: number;
  running: number;
  failed: number;
  pending: number;
  errors: Array<{ ordinal: number; code: string }>;
}

export interface RunFailure {
  stage: StageKey | "orchestration" | "backend";
  code: string;
  message: string;
  recoverable: boolean;
}

export interface RunArtifacts {
  eventId?: string;
  markdownConversionId?: string;
  extractionId?: string;
  canonicalArtifactId?: string;
  relationalRunId?: string;
  configRevisionId?: string;
  martRunId?: string;
  childRunIds?: {
    markdown?: string;
    extraction?: string;
    relationalisation?: string;
  };
}

export interface RunStatus {
  runId: string;
  state: "queued" | "running" | "success" | "failed" | "backend_unavailable";
  projectName: string;
  submittedAt?: string | null;
  elapsedSeconds?: number | null;
  stages: PipelineStage[];
  extraction?: BatchProgress;
  failure?: RunFailure;
  artifacts: RunArtifacts;
  extractionRunId?: string;
  canResume: boolean;
  mock?: boolean;
}

export interface ResultComponent {
  componentId: string;
  description: string | null;
  specification: string | null;
  manufacturer: string | null;
  finish: string | null;
  productCode: string | null;
  size: string | null;
  quantity: number | null;
  unit: string | null;
  quantityStatus: "COMPLETE" | "PARTIAL" | "UNKNOWN";
  quantityReason: string | null;
  identityStatus: "PROVISIONAL" | "UNRESOLVED";
  hardwareSetCount: number;
  componentLineCount: number;
  validContributionCount: number;
  overrideConflictCount: number;
  contributingSets: string[];
  attributionAmbiguous: boolean;
  flags: string[];
}

export interface ResultsPayload {
  artifactId: string;
  runId?: string;
  relationalRunId?: string;
  configRevisionId?: string;
  components: ResultComponent[];
  incompleteCount: number;
  unresolvedCount: number;
  unspecifiedUnitCount: number;
  mock?: boolean;
}

export interface TakeoffOverrideInput {
  scope: string;
  basis?: "PER_SET" | "PER_OPENING" | "";
  unit?: string;
}
