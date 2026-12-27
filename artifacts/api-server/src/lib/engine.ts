import { execFile } from "node:child_process";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const exec = promisify(execFile);
// Resolves from both src/lib (tsx) and the bundled dist/ directory.
const here = path.dirname(fileURLToPath(import.meta.url));
export const LIHTC_DIR = path.resolve(here, here.endsWith("dist") ? "../lihtc" : "../../lihtc");

export class SpecError extends Error {
  constructor(public problems: string[]) {
    super(problems.join(" "));
  }
}

// LibreOffice is memory hungry, so only two models are built at once.
let running = 0;
const waiting: Array<() => void> = [];
async function slot<T>(work: () => Promise<T>): Promise<T> {
  if (running >= 2) await new Promise<void>((go) => waiting.push(go));
  else running++;
  try {
    return await work();
  } finally {
    const next = waiting.shift();
    if (next) next();
    else running--;
  }
}

/**
 * Every string lands in a spreadsheet cell. A leading "=" would be executed as
 * a formula during recalculation, so it is stripped before the builder sees it.
 */
export function cleanSpec(value: unknown, depth = 0, field = "spec"): unknown {
  const fail = (message: string): never => { throw new SpecError([`${field}: ${message}.`]); };
  if (depth > 8) fail("maximum nesting depth is 8");
  if (typeof value === "string") {
    const limit = field === "spec.deal.deal_name" ? 160 : 10_000;
    if (value.length > limit) fail(`maximum length is ${limit} characters`);
    if (/[\x00-\x08\x0b\x0c\x0e-\x1f]/.test(value)) fail("unsupported control character");
    return value.replace(/^\s*=[\s=]*/, "");
  }
  if (Array.isArray(value)) {
    if (value.length > 500) fail("maximum list length is 500");
    return value.map((v,i) => cleanSpec(v, depth + 1, `${field}[${i}]`));
  }
  if (value && typeof value === "object") {
    const entries = Object.entries(value);
    if (entries.length > 120) fail("maximum of 120 fields per object");
    return Object.fromEntries(entries.map(([k,v]) => {
      if (k.length > 160 || k.includes("\0")) fail("field names must be at most 160 characters without null bytes");
      return [k, cleanSpec(v, depth + 1, `${field}.${k}`)];
    }));
  }
  return value;
}

/** Concentration shares, computed by the skill's roll-up script. */
export async function rollup(rows: Record<string, unknown>[]) {
  const run = exec("python3", [path.join(LIHTC_DIR, "rollup.py")], {
    env: { PATH: process.env.PATH, PYTHONPATH: process.env.PYTHONPATH, PYTHONUSERBASE: process.env.PYTHONUSERBASE, LANG: "C.UTF-8" },
    timeout: 30_000,
    maxBuffer: 20 * 1024 * 1024,
  });
  run.child.stdin!.end(JSON.stringify(rows));
  return JSON.parse((await run).stdout) as Record<string, unknown>;
}

export function underwrite(spec: Record<string, unknown>) {
  return slot(async () => {
    const dir = await mkdtemp(path.join(tmpdir(), "lihtc-"));
    try {
      const specPath = path.join(dir, "deal.json");
      const out = path.join(dir, "model.xlsx");
      await writeFile(specPath, JSON.stringify(spec));
      // A private HOME keeps concurrent LibreOffice profiles from colliding.
      // Secrets are deliberately not passed to the model process.
      const { stdout } = await exec("python3", [path.join(LIHTC_DIR, "engine.py"), specPath, out], {
        env: { PATH: process.env.PATH, HOME: dir, PYTHONPATH: process.env.PYTHONPATH, PYTHONUSERBASE: process.env.PYTHONUSERBASE, LANG: "C.UTF-8" },
        timeout: 180_000,
        maxBuffer: 20 * 1024 * 1024,
      });
      const { ok, errors, ...results } = JSON.parse(stdout.trim().split("\n").pop()!);
      if (!ok) throw new SpecError(errors);
      return { results: results as Record<string, unknown>, workbook: await readFile(out) };
    } finally {
      await rm(dir, { recursive: true, force: true });
    }
  });
}
