import { createHash, randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import { db, workbooksTable as runs, type DealRow } from "@workspace/db";
import { and, eq } from "drizzle-orm";
import { omitNullFields } from "./validation";
import { LIHTC_DIR } from "./engine";
import { ModelError, ModelPool } from "./worker";

type Obj = Record<string, any>;
type Tx = Pick<typeof db, "select" | "insert">;
type Run = typeof runs.$inferInsert;
const sha = (data: Buffer | string) => createHash("sha256").update(data).digest("hex");
const hash = (data: unknown) =>
  sha(
    JSON.stringify(data, (_, v) =>
      v && typeof v === "object" && !Array.isArray(v)
        ? Object.fromEntries(
            Object.keys(v)
              .sort()
              .map((k) => [k, v[k]]),
          )
        : v,
    ),
  );
const version = sha(
  ["engine.py", "labels.py", "scripts/build_lihtc_model.py", "scripts/verify_lihtc_model.py"]
    .map((f) => sha(readFileSync(path.join(LIHTC_DIR, f))))
    .join(":"),
);
const pool = new ModelPool(path.join(LIHTC_DIR, "engine.py"));
const pending = new Map<string, ReturnType<typeof pool.run>>();
function shared(key: string, run: () => ReturnType<typeof pool.run>) {
  const current = pending.get(key);
  if (current) return current;
  const job = run().finally(() => pending.delete(key));
  pending.set(key, job);
  return job;
}
function financial(spec: Obj) {
  const { analyst, address, sponsor, deal_name, ...deal } = spec.deal;
  const { parties, ...rest } = spec;
  return hash({ ...rest, deal });
}
const unavailable = () =>
  new ModelError(409, "Verified workbook unavailable. Do not substitute a rebuilt copy. Contact support.");
export async function archive(store: Tx, deal: DealRow, id: unknown = deal.results?.runId) {
  if (typeof id !== "string") return;
  const [row] = await store
    .select()
    .from(runs)
    .where(and(eq(runs.firm, deal.firm), eq(runs.dealId, deal.id), eq(runs.id, id)));
  if (!row) throw unavailable();
  const bytes = Buffer.from(row.payload, "base64");
  if (sha(bytes) !== row.digest) throw unavailable();
  return { row, bytes };
}
export async function verifiedId(tx: Tx, deal: DealRow) {
  const saved = await archive(tx, deal);
  if (!saved || saved.row.inputs !== hash(deal.spec))
    throw new ModelError(409, "Re-run underwriting to attach a verified workbook before signing or closing.");
  return saved.row.id;
}
export async function retain(tx: Tx, run?: Run) {
  if (run) await tx.insert(runs).values(run);
}
export async function calculate(
  spec: Obj,
  firm: string,
  dealId: string,
  base?: DealRow,
  force = false,
): Promise<{ results: Obj; run?: Run }> {
  const inputs = hash(spec),
    calculation = financial(spec),
    day = spec.deal.build_date;
  let labels: Buffer | undefined;
  if (!force && base?.results?.runId) {
    // A damaged cache must not prevent a new checked run. Signed downloads and
    // closing still fail closed if the original is missing or corrupt.
    const previous = await archive(db, base).catch((error) => {
      if (error instanceof ModelError && error.status === 409) return undefined;
      throw error;
    });
    if (
      previous &&
      previous.row.day === day &&
      previous.row.version === version &&
      previous.row.inputs === hash(base.spec)
    ) {
      if (previous.row.inputs === inputs) return { results: base.results };
      if (previous.row.calculation === calculation) labels = previous.bytes;
    }
  }
  const { results, workbook } = await shared(hash([firm, dealId, version, inputs, force]), () =>
    pool.run(firm, spec, false, labels),
  );
  if (!["PASS", "PASS_WITH_WARNINGS"].includes(results.qc?.status)) return { results };
  const id = randomUUID();
  return {
    results: { ...results, runId: id },
    run: {
      id,
      firm,
      dealId,
      inputs,
      calculation,
      day,
      version,
      digest: sha(workbook),
      payload: workbook.toString("base64"),
    },
  };
}
export async function download(deal: DealRow, closing = false) {
  const saved = await archive(
    db,
    deal,
    closing ? deal.results?.runId : (deal.results?.approvedRunId ?? deal.results?.runId),
  );
  if (saved) return { bytes: saved.bytes, day: saved.row.day, legacy: false };
  // Original bytes were never recorded for pre-archive deals. Make this unmistakable.
  const spec = omitNullFields(deal.spec);
  const { results, workbook } = await shared(hash([deal.firm, deal.id, spec, "legacy"]), () =>
    pool.run(deal.firm, spec, true),
  );
  if (!["PASS", "PASS_WITH_WARNINGS"].includes(results.qc?.status))
    throw new ModelError(409, "Reconstruction failed workbook quality control.");
  return { bytes: workbook, day: (deal.spec.deal as Obj)?.build_date ?? "unknown", legacy: true };
}
