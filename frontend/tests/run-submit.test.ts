import assert from "node:assert/strict";
import test from "node:test";
import { buildTakeoffEntries, newRunIdentity, sanitizePdfName } from "../lib/run-submit";

test("buildTakeoffEntries preserves the existing artifact-level config contract", () => {
  const entries = buildTakeoffEntries({
    basis: "PER_OPENING",
    unitMode: "override",
    unit: "EA",
    reason: "User confirmed unit and basis",
    overrides: [],
  });
  assert.deepEqual(entries, {
    ARTIFACT: {
      quantity_basis_override: "PER_OPENING",
      quantity_unit_override: "EA",
      reason: "User confirmed unit and basis",
      configured_by: "frontend_user",
    },
  });
});

test("printed-unit mode stores a null unit override", () => {
  const entries = buildTakeoffEntries({
    basis: "PER_SET",
    unitMode: "printed",
    unit: "",
    reason: "User confirmed printed units",
    overrides: [],
  });
  assert.equal(entries.ARTIFACT.quantity_unit_override, null);
});

test("set overrides use exact positional scopes", () => {
  const entries = buildTakeoffEntries({
    basis: "PER_OPENING",
    unitMode: "printed",
    unit: "",
    reason: "User confirmed scoped override",
    overrides: [{ scope: "/hardware_sets/3", basis: "PER_SET", unit: "SET" }],
  });
  assert.deepEqual(entries["/hardware_sets/3"], {
    quantity_basis_override: "PER_SET",
    quantity_unit_override: "SET",
    reason: "User confirmed scoped override",
    configured_by: "frontend_user",
  });
  assert.throws(() => buildTakeoffEntries({
    basis: "PER_OPENING",
    unitMode: "printed",
    unit: "",
    reason: "Bad scope",
    overrides: [{ scope: "set 3", basis: "PER_SET" }],
  }), /invalid_override_scope/);
});

test("duplicate override scopes are rejected", () => {
  assert.throws(() => buildTakeoffEntries({
    basis: "PER_OPENING",
    unitMode: "printed",
    unit: "",
    reason: "Duplicate scope",
    overrides: [
      { scope: "/hardware_sets/3", basis: "PER_SET" },
      { scope: "/hardware_sets/3", unit: "SET" },
    ],
  }), /duplicate_override_scope/);
});

test("upload filenames are constrained to a single safe PDF basename", () => {
  assert.equal(sanitizePdfName("../Hardware Schedule"), "Hardware Schedule.pdf");
  assert.equal(sanitizePdfName("schedule.pdf"), "schedule.pdf");
});

test("run identities are unique and carry deterministic child ids", () => {
  const eventId = "0".repeat(32);
  const first = newRunIdentity(eventId);
  const second = newRunIdentity(eventId);
  assert.notEqual(first.runId, second.runId);
  assert.match(first.runId, /^frontend_takeoff__0{32}__[0-9a-f]{12}$/);
  assert.equal(first.childRunIds.markdown.endsWith(first.token), true);
});

test("raw line component identities match the published v1 encoding", async () => {
  const { componentIdForRawLine } = await import("../lib/component-identity");
  assert.equal(componentIdForRawLine("artifact", {
    sourceJsonPath: "/hardware_sets/0/component_lines/0",
    componentDescription: null,
    manufacturer: null,
    productCode: null,
    productSpecification: null,
    size: null,
    finish: null,
  }), "U:9d6c9e9eb18b388958ab60676f000b840a6d3752006cd64ca965b2cd602f9c1c");
  assert.equal(componentIdForRawLine("artifact", {
    sourceJsonPath: "/hardware_sets/0/component_lines/1",
    componentDescription: "HINGE",
    manufacturer: "IVE",
    productCode: "BB1",
    productSpecification: "BB1 4.5",
    size: "4.5",
    finish: "626",
  }), "P:e899ee8ec8a02cee9faa7ae2d66af0724386287a8aec2114f9b9da8bc28be54b");
});
