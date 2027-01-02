import assert from "node:assert/strict";
import test from "node:test";
import { matchRecoveredPublication } from "../lib/result-publication";

const artifactId = "a".repeat(64) + "_canonical_" + "b".repeat(64);
const runId = "88EBDF834A4B5C15B21ADBB1F22A44CD";
const revisionId = "D2E53BD75306162C16B49D5B71CB24B3";
const revisionSha = "c".repeat(64);

const savedEntries = {
  ARTIFACT: {
    quantity_basis_override: "PER_OPENING",
    quantity_unit_override: null,
    reason: "User-confirmed quantity interpretation for this uploaded document.",
    configured_by: "frontend-user",
  },
};

function row(scope: string, overrides: Record<string, unknown> = {}) {
  return {
    ARTIFACT_ID: artifactId,
    SOURCE_RELATIONAL_RUN_ID: runId,
    CONFIG_REVISION_ID: revisionId,
    CONFIG_REVISION_SHA256: revisionSha,
    SCOPE_KEY: scope,
    QUANTITY_BASIS_OVERRIDE: "PER_OPENING",
    QUANTITY_UNIT_OVERRIDE: null,
    REASON: "User-confirmed quantity interpretation for this uploaded document.",
    CONFIGURED_BY: "frontend-user",
    ...overrides,
  };
}

test("exact configuration match resolves the recovered publication", () => {
  const match = matchRecoveredPublication([row("ARTIFACT")], savedEntries);
  assert.deepEqual(match, {
    artifactId,
    relationalRunId: runId,
    configRevisionId: revisionId,
    configRevisionSha256: revisionSha,
  });
});

test("lowercase row keys are also accepted", () => {
  const lower = Object.fromEntries(Object.entries(row("ARTIFACT")).map(([key, val]) => [key.toLowerCase(), val]));
  assert.equal(matchRecoveredPublication([lower], savedEntries)?.relationalRunId, runId);
});

test("a differing basis, unit, reason or actor never matches", () => {
  for (const overrides of [
    { QUANTITY_BASIS_OVERRIDE: "PER_SET" },
    { QUANTITY_UNIT_OVERRIDE: "EA" },
    { REASON: "different reason" },
    { CONFIGURED_BY: "someone-else" },
  ]) {
    assert.equal(matchRecoveredPublication([row("ARTIFACT", overrides)], savedEntries), undefined);
  }
});

test("multiple matching publications are ambiguous and rejected", () => {
  const other = row("ARTIFACT", { SOURCE_RELATIONAL_RUN_ID: "F".repeat(32) });
  assert.equal(matchRecoveredPublication([row("ARTIFACT"), other], savedEntries), undefined);
});

test("a publication whose scope entries do not cover the saved config is rejected", () => {
  const scopedEntries = {
    ...savedEntries,
    "/hardware_sets/0": { ...savedEntries.ARTIFACT },
  };
  assert.equal(matchRecoveredPublication([row("ARTIFACT")], scopedEntries), undefined);
  const both = [row("ARTIFACT"), row("/hardware_sets/0")];
  assert.equal(matchRecoveredPublication(both, scopedEntries)?.configRevisionId, revisionId);
});

test("duplicate scopes within one publication are rejected", () => {
  assert.equal(matchRecoveredPublication([row("ARTIFACT"), row("ARTIFACT")], savedEntries), undefined);
});

test("missing artifact policy or malformed entries are rejected", () => {
  assert.equal(matchRecoveredPublication([row("ARTIFACT")], {}), undefined);
  assert.equal(matchRecoveredPublication([row("ARTIFACT")], null), undefined);
  assert.equal(matchRecoveredPublication([row("ARTIFACT")], "nonsense"), undefined);
  assert.equal(matchRecoveredPublication([], savedEntries), undefined);
});

test("null overrides compare exactly against null config values", () => {
  const withUnit = {
    ARTIFACT: { ...savedEntries.ARTIFACT, quantity_unit_override: "EA" },
  };
  assert.equal(matchRecoveredPublication([row("ARTIFACT", { QUANTITY_UNIT_OVERRIDE: "EA" })], withUnit)?.configRevisionId, revisionId);
  assert.equal(matchRecoveredPublication([row("ARTIFACT")], withUnit), undefined);
});
