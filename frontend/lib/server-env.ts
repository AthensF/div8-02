import fs from "node:fs";
import path from "node:path";

let loaded = false;

export function repoRoot() {
  return path.resolve(process.env.DIV8_REPO_ROOT || path.join(process.cwd(), ".."));
}

export function loadBackendEnv() {
  if (loaded) return;
  loaded = true;
  const envPath = path.join(repoRoot(), "airflow", ".env");
  if (!fs.existsSync(envPath)) return;
  for (const line of fs.readFileSync(envPath, "utf8").split(/\r?\n/)) {
    const match = /^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)\s*$/.exec(line);
    if (!match || process.env[match[1]] !== undefined) continue;
    let value = match[2].trim();
    if ((value.startsWith("'") && value.endsWith("'")) || (value.startsWith('"') && value.endsWith('"'))) {
      value = value.slice(1, -1);
    }
    process.env[match[1]] = value;
  }
}

export function inboxRoot() {
  return process.env.DIV8_INBOX_ROOT || path.join(repoRoot(), ".div8", "inbox");
}

export function requireEnv(name: string) {
  const value = process.env[name];
  if (!value) throw new Error(`missing_${name.toLowerCase()}`);
  return value;
}
