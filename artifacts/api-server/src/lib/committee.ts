import { createHash } from "node:crypto";
import { buyBoxesTable, db, signaturesTable, type BuyBoxRow, type DealRow } from "@workspace/db";
import { and, desc, eq } from "drizzle-orm";
import type { Principal, Role } from "./access";

type Obj = Record<string, any>;
export type Action = "submit" | "review" | "approve" | "return";
type Event = { action: string; actor: string; revision: string };

/** Submit, review and approve must be three different people. */
export function eligible(events: Event[], revision: string, actor: string, role: Role, blocked: boolean): Action[] {
  const last = events[0];
  if (!last || last.revision !== revision || last.action === "return") return role === "analyst" ? ["submit"] : [];
  if (last.action === "submit" && role === "reviewer" && last.actor !== actor) return blocked ? ["return"] : ["review", "return"];
  if (
    last.action === "review" &&
    role === "approver" &&
    events[1]?.action === "submit" &&
    events[1].revision === revision &&
    !events.slice(0, 2).some((e) => e.actor === actor)
  )
    return blocked ? ["return"] : ["approve", "return"];
  return [];
}

export function blockers(deal: DealRow, box?: BuyBoxRow): string[] {
  const results = deal.results as Obj | null;
  if (!results) return ["Underwrite the deal."];
  const h = results.headline as Obj;
  const out: string[] = [];
  if (results.qc.status === "FAIL") out.push("The workbook failed quality control.");
  if (h.VERDICT === "No-Go") out.push("The model verdict is No-Go.");
  if (h.UNSOURCED_CRITICAL > 0) out.push(`${h.UNSOURCED_CRITICAL} critical assumptions have no named source.`);
  if (box) {
    if (!(h.DCR_MIN >= box.minDcr)) out.push(`${box.name}: minimum DCR is below ${box.minDcr}x.`);
    if (!(h.DDF_PCT_OF_FEE * 100 <= box.maxDeferredFeePct)) out.push(`${box.name}: deferred fee exceeds ${box.maxDeferredFeePct}% of the fee.`);
    if (!(h.TDC_PER_UNIT <= box.maxTdcPerUnit)) out.push(`${box.name}: cost per unit exceeds the limit.`);
    if (!(h.LP_IRR * 100 >= box.minLpIrrPct)) out.push(`${box.name}: LP IRR is below ${box.minLpIrrPct}%.`);
  }
  return out;
}

/** What a signature covers. The run date and age counter are left out so that
 *  re-running unchanged inputs does not void an approval. */
export function fingerprint(deal: DealRow, box?: BuyBoxRow) {
  const spec = structuredClone(deal.spec) as Obj;
  delete spec.deal?.build_date;
  const results = deal.results as Obj | null;
  const { VINTAGE_AGE_DAYS: _age, ...headline } = (results?.headline ?? {}) as Obj;
  const value = {
    spec,
    headline,
    qc: results?.qc.status,
    tests: results?.tests.map((t: Obj) => [t.id, t.status]),
    box: box && { ...box, isDefault: undefined },
  };
  // JSONB does not preserve key order.
  const canonical = JSON.stringify(value, (_, v) =>
    v && typeof v === "object" && !Array.isArray(v) ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, v[k]])) : v,
  );
  return createHash("sha256").update(canonical).digest("hex");
}

type Store = Pick<typeof db, "select">;

export async function committeeCase(store: Store, deal: DealRow, p: Principal) {
  const [box] = deal.buyBoxId
    ? await store.select().from(buyBoxesTable).where(and(eq(buyBoxesTable.id, deal.buyBoxId), eq(buyBoxesTable.firm, p.firm)))
    : [];
  const events = await store
    .select()
    .from(signaturesTable)
    .where(and(eq(signaturesTable.dealId, deal.id), eq(signaturesTable.firm, p.firm)))
    .orderBy(desc(signaturesTable.at));
  const revision = fingerprint(deal, box);
  const blocks = blockers(deal, box);
  return { box, revision, blocks, events, status: status(events, revision) };
}

export function status(events: Event[], revision: string) {
  const last = events[0];
  if (!last) return "Not submitted";
  if (last.revision !== revision) return "Changed since last signature";
  return { submit: "Awaiting review", review: "Awaiting approval", approve: "Approved", return: "Returned" }[last.action as Action];
}

/** Closing needs an approval of exactly what is on file now, with nothing blocking. */
export const approvalIsCurrent = (c: { events: Event[]; revision: string; blocks: string[] }) =>
  !c.blocks.length && c.events[0]?.action === "approve" && c.events[0].revision === c.revision;
