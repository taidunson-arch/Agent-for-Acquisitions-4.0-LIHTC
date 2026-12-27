import { justified } from "./validation";
import { createHash } from "node:crypto";
import { buyBoxesTable, db, signaturesTable, type BuyBoxRow, type DealRow } from "@workspace/db";
import { and, desc, eq, getTableColumns, isNotNull } from "drizzle-orm";
import type { Principal, Role } from "./access";

type Obj = Record<string, any>;
export type Action = "submit" | "review" | "approve" | "return";
type Event = { action: string; actor: string; revision: string };

/** Submit, review and approve must be three different people. */
export function eligible(events: Event[], revision: string, actor: string, role: Role, blocked: boolean): Action[] {
  const last = events[0];
  if (!last || last.revision !== revision || last.action === "return") return role === "analyst" ? ["submit"] : [];
  if (last.action === "submit" && role === "reviewer" && last.actor !== actor)
    return blocked ? ["return"] : ["review", "return"];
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
  else if (!results.runId) out.push("Re-run to archive the checked workbook before approval.");
  if (diligence(deal).some((x) => !x.done)) out.push("Complete all required diligence items.");
  if (deal.buyBoxId && !box) out.push("Choose an available buy box or clear the assignment.");
  if (results.tests.some((t: Obj) => /^D[0-9]/.test(t.id) && t.status === "FAIL"))
    out.push("Integrity failures cannot be overridden.");
  if (deal.spec.verdict_override && !justified(deal.spec.verdict_override_reason))
    out.push("Justify the override in writing.");
  if (!["Go", "Conditional"].includes(h.VERDICT)) out.push("The effective verdict is No-Go or missing.");
  if (!h.MODEL_VERDICT || (h.MODEL_VERDICT !== h.VERDICT && deal.spec.verdict_override !== h.VERDICT))
    out.push("Re-run to verify the model verdict.");
  if (h.UNSOURCED_CRITICAL > 0) out.push(`${h.UNSOURCED_CRITICAL} critical assumptions have no named source.`);
  if (box) {
    if (!(h.DCR_MIN >= box.minDcr)) out.push(`${box.name}: minimum DCR is below ${box.minDcr}x.`);
    if (!(h.DDF_PCT_OF_FEE * 100 <= box.maxDeferredFeePct))
      out.push(`${box.name}: deferred fee exceeds ${box.maxDeferredFeePct}% of the fee.`);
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
    checklist: diligence(deal),
    buyBoxId: deal.buyBoxId,
    headline,
    qc: results?.qc.status,
    verifiedWorkbook: !!results?.runId,
    tests: results?.tests.map((t: Obj) => [t.id, t.status]),
    box: box && { ...box, isDefault: undefined },
  };
  // JSONB does not preserve key order.
  const canonical = JSON.stringify(value, (_, v) =>
    v && typeof v === "object" && !Array.isArray(v)
      ? Object.fromEntries(
          Object.keys(v)
            .sort()
            .map((k) => [k, v[k]]),
        )
      : v,
  );
  return createHash("sha256").update(canonical).digest("hex");
}

type Store = Pick<typeof db, "select" | "selectDistinctOn">;

export async function committeeCase(store: Store, deal: DealRow, p: Principal) {
  const [box] = deal.buyBoxId
    ? await store
        .select()
        .from(buyBoxesTable)
        .where(and(eq(buyBoxesTable.id, deal.buyBoxId), eq(buyBoxesTable.firm, p.firm)))
    : [];
  const {snapshot,...metadata}=getTableColumns(signaturesTable);
  const events = await store
    .select({...metadata,hasSnapshot:isNotNull(snapshot)})
    .from(signaturesTable)
    .where(and(eq(signaturesTable.dealId, deal.id), eq(signaturesTable.firm, p.firm)))
    .orderBy(desc(signaturesTable.at));
  return { ...evaluate(deal, box, events), events };
}

export function status(events: Event[], revision: string) {
  const last = events[0];
  if (!last) return "Not submitted";
  if (last.revision !== revision) return "Changed since last signature";
  return { submit: "Awaiting review", review: "Awaiting approval", approve: "Approved", return: "Returned" }[
    last.action as Action
  ];
}

/** Closing needs an approval of exactly what is on file now, with nothing blocking. */
export const approvalIsCurrent = (c: { events: Event[]; revision: string; blocks: string[] }) =>
  !c.blocks.length && c.events[0]?.action === "approve" && c.events[0].revision === c.revision;
export const DEFAULT_CHECKLIST = [
  ["Program", "Confirm allocating agency QAP requirements (DCR, bond test, fee caps)"],
  ["Program", "Verify QCT/DDA designation on HUD's current locator"],
  ["Program", "Verify rents against current MTSP rent limits and utility allowances"],
  ["Capital", "Executed or current syndicator pricing letter"],
  ["Capital", "Permanent and construction lender term sheets"],
  ["Capital", "Soft funding award or commitment letters"],
  ["Property", "Rent roll reconciled to unit count"],
  ["Property", "Phase I environmental and capital needs assessment"],
  ["Legal", "Site control and title review"],
  ["Legal", "CPA and §42 tax counsel review of eligible basis"],
];

// Only exact, unique legacy requirements can receive credit.
export function diligence(d: DealRow) {
  const required = DEFAULT_CHECKLIST.map(([category, title], i) => {
    const matches = d.checklist.filter((x) => x.category === category && x.title === title);
    const item = matches[0];
    const valid = matches.length === 1 && item.id && d.checklist.filter((x) => x.id === item.id).length === 1;
    return { category, title, id: valid ? item.id : `required-${i}`, done: Boolean(valid && item.done === true) };
  });
  const legacy = d.checklist.filter(
    (x) => !DEFAULT_CHECKLIST.some(([category, title]) => x.category === category && x.title === title),
  );
  return [...required, ...legacy];
}
export function exception(d: Pick<DealRow,"spec"|"results"|"name">) {
  if (!d.spec.verdict_override) return undefined;
  const h = d.results?.headline as Obj | undefined;
  return {
    name: d.name,
    model: h?.MODEL_VERDICT ?? (h ? "Unknown" : "Draft"),
    requested: String(d.spec.verdict_override),
    effective: h?.VERDICT ?? "Draft",
    reason: String(d.spec.verdict_override_reason || "No justification recorded"),
  };
}
export const nextVersion = (deal: DealRow) => new Date(Math.max(Date.now(), deal.updatedAt.getTime() + 1));
export function isConflict(error: any) {
  return ["40001", "40P01"].includes((error.cause ?? error).code);
}

export function evaluate(deal: DealRow, box: BuyBoxRow | undefined, events: Event[]) {
  const revision = fingerprint(deal, box);
  const blocks = blockers(deal, box);
  if (deal.stage === "passed")
    return {
      box,
      revision,
      blocks: [...blocks, "Reactivate this deal and resubmit before approval."],
      stage: "passed",
      status: "Passed",
    };
  const approved = approvalIsCurrent({ revision, blocks, events });
  const stage =
    deal.stage === "closed"
      ? "closed"
      : approved
        ? "ic_approved"
        : deal.stage === "ic_approved"
          ? "due_diligence"
          : deal.stage;
  return { box, revision, blocks, stage, status: stage === "closed" ? "Closed" : status(events, revision) };
}
export async function register(store: Store, firm: string) {
  const boxes = await store.select().from(buyBoxesTable).where(eq(buyBoxesTable.firm, firm));
  const t = signaturesTable;
  const latest = await store
    .selectDistinctOn([t.dealId], { id: t.dealId, action: t.action, revision: t.revision, actor: t.actor })
    .from(t)
    .where(eq(t.firm, firm))
    .orderBy(t.dealId, desc(t.at));
  const byId = new Map(latest.map((e) => [e.id, e]));
  return (d: DealRow) => {
    const event = byId.get(d.id);
    return {
      ...evaluate(
        d,
        boxes.find((b) => b.id === d.buyBoxId),
        event ? [event] : [],
      ),
      signed: !!event,
    };
  };
}
