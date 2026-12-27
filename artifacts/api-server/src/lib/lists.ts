import {
  db,
  dealsTable as d,
  signaturesTable as s,
  buyBoxesTable as b,
  type DealRow,
  type BuyBoxRow,
} from "@workspace/db";
import { and, desc, eq, isNotNull, sql } from "drizzle-orm";
import { createHash } from "node:crypto";
import { evaluate, exception, status } from "./committee";
import { rollup } from "./engine";

// The list index is a read optimization, never an authority for signing. Bind it to
// the actual JSONB columns, not updatedAt (edits outside the app need detection too).
const guard = sql`encode(sha256(convert_to(jsonb_build_array(${d.spec},${d.checklist},${d.results},${d.buyBoxId},
 (select to_jsonb(box) from lihtc_buy_boxes box where box.id=lihtc_deals.buy_box_id and box.owner=lihtc_deals.owner))::text,'UTF8')),'hex')`;
export async function indexCase(tx: Pick<typeof db, "update">, row: DealRow, revision: string, blocked: boolean) {
  await tx
    .update(d)
    .set({
      caseIndex: sql`jsonb_build_object('revision',${revision}::text,'blocked',${blocked}::boolean,'guard',${guard})`,
    })
    .where(and(eq(d.id, row.id), eq(d.firm, row.firm)));
}
const common = [
  "MODEL_VERDICT",
  "VERDICT",
  "FAIL_COUNT",
  "WARN_COUNT",
  "TDC_TOTAL",
  "TOTAL_TC_EQUITY",
  "ANNUAL_CREDIT",
  "DCR_MIN",
];
const comparison = [
  "TDC_PER_UNIT",
  "ELIGIBLE_BASIS",
  "APPLICABLE_FRACTION",
  "QUALIFIED_BASIS",
  "PERM_LOAN",
  "DEFERRED_DEV_FEE",
  "DDF_PCT_OF_FEE",
  "NOI",
  "DCR_Y1",
  "EXP_RATIO_STAB",
  "LP_IRR",
  "BOND_TEST_PCT",
];
function metrics(keys: string[]) {
  return sql<Record<
    string,
    unknown
  > | null>`case when ${d.results} is not null then (select jsonb_object_agg(key,value) from jsonb_each(${d.results}->'headline') where key in (${sql.join(
    keys.map((k) => sql`${k}::text`),
    sql`, `,
  )})) end`;
}
const override = sql<string | null>`${d.spec}->>'verdict_override'`;
const reason = sql<string | null>`${d.spec}->>'verdict_override_reason'`;
export async function summaries(firm: string, mode: "viewer" | "team" | "committee") {
  const latest = db
    .selectDistinctOn([s.dealId], { deal: s.dealId, action: s.action, revision: s.revision })
    .from(s)
    .where(eq(s.firm, firm))
    .orderBy(s.dealId, desc(s.at))
    .as("latest");
  // Only pre-index signatures and externally edited cases need the canonical evaluator.
  // No historic submission, review or workbook bytes are read.
  const fallback = sql<{
    spec: DealRow["spec"];
    results: DealRow["results"];
    checklist: DealRow["checklist"];
    box?: BuyBoxRow;
  } | null>`case when ${latest.action} is not null and ${d.stage} not in ('closed','passed') and (${d.caseIndex}->>'guard') is distinct from ${guard} then jsonb_build_object('spec',${d.spec},'results',${d.results},'checklist',${d.checklist},'box',case when ${b.id} is not null then jsonb_build_object('id',${b.id},'firm',${b.firm},'name',${b.name},'minDcr',${b.minDcr},'maxDeferredFeePct',${b.maxDeferredFeePct},'maxTdcPerUnit',${b.maxTdcPerUnit},'minLpIrrPct',${b.minLpIrrPct}) end) end`;
  const rows = await db
    .select({
      id: d.id,
      name: d.name,
      stage: d.stage,
      updatedAt: d.updatedAt,
      buyBoxId: d.buyBoxId,
      index: d.caseIndex,
      action: latest.action,
      signed: latest.revision,
      fallback,
      headline: metrics(
        mode === "committee" ? common.slice(0, 2) : mode === "viewer" ? common : [...common, ...comparison],
      ),
      override,
      reason: mode === "viewer" ? sql<string>`'Restricted to the deal team'` : reason,
      ...(mode === "committee"
        ? {}
        : { dealType: sql`${d.spec}#>>'{deal,deal_type}'`, units: sql`${d.spec}#>'{deal,total_units}'` }),
    })
    .from(d)
    .leftJoin(latest, eq(latest.deal, d.id))
    .leftJoin(b, and(eq(b.id, d.buyBoxId), eq(b.firm, d.firm)))
    .where(and(eq(d.firm, firm), mode === "committee" ? isNotNull(latest.action) : undefined))
    .orderBy(desc(d.updatedAt));
  return rows.map(
    ({
      id,
      name,
      stage,
      updatedAt,
      buyBoxId,
      index,
      action,
      signed,
      fallback,
      headline,
      override,
      reason,
      ...fields
    }) => {
      const events = action && signed ? [{ action, revision: signed, actor: "" }] : [];
      const checked = fallback
        ? evaluate({ id, name, stage, firm, buyBoxId, ...fallback } as DealRow, fallback.box ?? undefined, events)
        : undefined;
      const revision = checked?.revision ?? index?.revision ?? "";
      const locked = stage === "passed" || stage === "closed";
      const approved =
        action === "approve" && signed === revision && (checked ? !checked.blocks.length : index?.blocked === false);
      if (!locked) stage = approved ? "ic_approved" : stage === "ic_approved" ? "due_diligence" : stage;
      const ex = exception({
        name,
        spec: { verdict_override: override, verdict_override_reason: reason },
        results: headline ? { headline } : null,
      });
      return mode === "committee"
        ? {
            dealId: id,
            name,
            stage,
            status: locked ? (stage === "closed" ? "Closed" : "Passed") : status(events, revision),
            exception: ex,
          }
        : { id, name, stage, updatedAt, ...fields, headline, exception: ex };
    },
  );
}

// Hash the exact sorted rollup inputs, so writes from any process invalidate reuse.
const cache = new Map<string, { key: string; result: ReturnType<typeof rollup> }>();
export async function portfolio(firm: string) {
  const deals = await db
    .select({
      name: d.name,
      stage: d.stage,
      headline: metrics(["MODEL_VERDICT", "VERDICT", "TDC_TOTAL"]),
      override,
      reason,
      qc: sql`${d.results}#>>'{qc,status}'`,
      state: sql<string>`${d.spec}#>>'{deal,deal_state}'`,
      syndicator: sql`${d.spec}#>>'{parties,syndicator}'`,
      construction_lender: sql`${d.spec}#>>'{parties,construction_lender}'`,
      perm_lender: sql`${d.spec}#>>'{parties,perm_lender}'`,
    })
    .from(d)
    .where(eq(d.firm, firm))
    .orderBy(d.id);
  const live = deals.filter((x) => x.stage !== "passed");
  const ready = live.filter((x) => typeof x.headline?.TDC_TOTAL === "number");
  const rows = ready.map(({ headline: h, state, syndicator, construction_lender, perm_lender }) => ({
    tdc_total: h!.TDC_TOTAL,
    verdict: h!.MODEL_VERDICT ?? h!.VERDICT,
    state: state?.trim().toUpperCase() ?? "",
    syndicator,
    construction_lender,
    perm_lender,
  }));
  const key = createHash("sha256").update(JSON.stringify(rows)).digest("hex");
  let hit = cache.get(firm);
  if (hit?.key !== key) {
    const result = rollup(rows);
    hit = { key, result };
    if (cache.size >= 32) cache.delete(cache.keys().next().value!);
    cache.set(firm, hit);
    result.catch(() => {
      if (cache.get(firm)?.result === result) cache.delete(firm);
    });
  }
  return {
    ...(await hit.result),
    notUnderwritten: live.length - ready.length,
    passed: deals.length - live.length,
    qcFailed: ready.filter((x) => x.qc === "FAIL").length,
    exceptions: ready
      .map((x) =>
        exception({
          name: x.name,
          spec: { verdict_override: x.override, verdict_override_reason: x.reason },
          results: { headline: x.headline },
        }),
      )
      .filter(Boolean),
  };
}
