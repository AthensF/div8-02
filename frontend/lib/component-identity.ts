import crypto from "node:crypto";

export interface RawLineIdentityFields {
  sourceJsonPath: string;
  componentDescription: string | null;
  manufacturer: string | null;
  productCode: string | null;
  productSpecification: string | null;
  size: string | null;
  finish: string | null;
}

function encode(value: string | null) {
  if (value === null) return "-1:";
  return `${Array.from(value).length}:${value}`;
}

function digest(payload: string) {
  return crypto.createHash("sha256").update(payload, "utf8").digest("hex");
}

/** Reproduce the published v1 mart identity for attribution only. */
export function componentIdForRawLine(artifactId: string, line: RawLineIdentityFields) {
  if (line.productCode === null) {
    return `U:${digest([
      encode("1.0.0"), encode(artifactId), encode(line.sourceJsonPath),
    ].join("|"))}`;
  }
  return `P:${digest([
    encode("1.0.0"),
    encode(artifactId),
    encode(line.componentDescription),
    encode(line.manufacturer),
    encode(line.productCode),
    encode(line.productSpecification),
    encode(line.size),
    encode(line.finish),
  ].join("|"))}`;
}
