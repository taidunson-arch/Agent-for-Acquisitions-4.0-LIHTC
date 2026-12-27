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
export function cleanSpec(value: unknown, depth = 0): unknown {
  if (depth > 8) return null;
  if (typeof value === "string") return value.replace(/^[\s=]+/, "").slice(0, 2000);
  if (Array.isArray(value)) return value.slice(0, 80).map((v) => cleanSpec(v, depth + 1));
  if (value && typeof value === "object")
    return Object.fromEntries(
      Object.entries(value)
        .slice(0, 120)
        .map(([k, v]) => [k, cleanSpec(v, depth + 1)]),
    );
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
