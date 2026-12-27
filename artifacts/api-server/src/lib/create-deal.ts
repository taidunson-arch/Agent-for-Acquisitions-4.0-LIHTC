import { randomUUID } from "node:crypto";
import { db, dealsTable, type DealRow } from "@workspace/db";
import { DEFAULT_CHECKLIST } from "./committee";
import { cleanSpec, SpecError } from "./engine";
import { calculate, retain } from "./workbooks";
import { inspectInputs, omitNullFields } from "./validation";
import { missingInputs } from "./spec";
type Obj = Record<string, any>;
const today = () => new Date().toISOString().slice(0, 10);
/** Cleans a spec and, when the required inputs are present, underwrites it. */
export async function prepare(input: Obj, firm: string, id: string, base?: DealRow, force = false) {
  const spec = omitNullFields(cleanSpec(input) as Obj) as Obj;
  inspectInputs(spec, true);
  spec.deal = { ...(spec.deal ?? {}), build_date: today() };
  if (JSON.stringify(spec).length > 200_000) throw new SpecError(["spec: maximum length is 200000 JSON characters."]);
  if (missingInputs(spec).length) return { spec, results: null, run: undefined };
  return { spec, ...(await calculate(spec, firm, id, base, force)) };
}

export async function prepareNew(base: Obj, firm: string) {
  const id = randomUUID();
  return { id, firm, ...(await prepare(base, firm, id)) };
}
export async function insertNew(
  tx: Pick<typeof db, "insert" | "select">,
  { id, firm, spec, results, run }: Awaited<ReturnType<typeof prepareNew>>,
) {
  const [created] = await tx
    .insert(dealsTable)
    .values({
      id,
      firm,
      name: String((spec.deal as Obj).deal_name || "Untitled deal").slice(0, 160),
      spec,
      results,
      checklist: DEFAULT_CHECKLIST.map(([category, title]) => ({
        id: randomUUID(),
        category,
        title,
        done: false,
      })),
    })
    .returning();
  await retain(tx, run);
  return created;
}
