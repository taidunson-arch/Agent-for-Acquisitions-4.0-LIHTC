import { inspectInputs, intakeInputs, omitNullFields } from "../lib/validation";
import { randomUUID } from "node:crypto";
import {
  CreateBuyBoxBody,
  CreateDealBody,
  ExtractIntakeBody,
  UpdateDealBody,
} from "@workspace/api-zod";
import { buyBoxesTable, db, dealsTable, signaturesTable, type DealRow } from "@workspace/db";
import { and, desc, eq, ne, sql } from "drizzle-orm";
import { Router, type IRouter, type Request, type Response } from "express";
import { principal } from "../lib/access";
import { extractSpec, reviewDeal } from "../lib/ai";
import { approvalIsCurrent, committeeCase } from "../lib/committee";
import { cleanSpec, rollup, SpecError, underwrite } from "../lib/engine";
import { blankSpec, missingInputs, templates, templateSpec } from "../lib/spec";

type Obj = Record<string, any>;
const router: IRouter = Router();

const DEFAULT_CHECKLIST = [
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

const today = () => new Date().toISOString().slice(0, 10);
const present = (d: DealRow) => ({
  id: d.id,
  name: d.name,
  stage: d.stage,
  buyBoxId: d.buyBoxId,
  spec: d.spec,
  missing: missingInputs(d.spec),
  inputWarnings: [...inspectInputs(d.spec), ...((d.results as Obj | null)?.warnings ?? [])],
  results: d.results,
  checklist: d.checklist,
  review: d.review,
  updatedAt: d.updatedAt.toISOString(),
});

const own = (req: Request, res: Response) => and(eq(dealsTable.id, String(req.params.id)), eq(dealsTable.firm, principal(res).firm));
/** Closed deals are a record. Writes re-check this in the UPDATE itself. */
const open = (req: Request, res: Response) => and(own(req, res), ne(dealsTable.stage, "closed"));
/** Any change to what was approved sends the deal back to diligence. */
const unapprove = sql`case when ${dealsTable.stage} = 'ic_approved' then 'due_diligence' else ${dealsTable.stage} end`;
const CLOSED = { error: "This deal is closed and can no longer be changed." };
/** Viewers see the pipeline figures only. */
const summary = (d: DealRow) => {
  const spec = d.spec as Obj;
  return {
    ...present(d),
    missing: undefined, inputWarnings: undefined,
    spec: { deal: { deal_type: spec.deal?.deal_type, total_units: spec.deal?.total_units } },
    results: d.results && { headline: (d.results as Obj).headline },
    checklist: [],
    review: null,
  };
};
async function find(req: Request, res: Response) {
  const [deal] = await db.select().from(dealsTable).where(own(req, res));
  if (!deal) res.status(404).json({ error: "Deal not found." });
  return deal;
}

/** Cleans a spec and, when the required inputs are present, underwrites it. */
async function prepare(input: Obj) {
  const spec = omitNullFields(cleanSpec(input) as Obj) as Obj;
  inspectInputs(spec, true);
  spec.deal = { ...(spec.deal ?? {}), build_date: today() };
  if (JSON.stringify(spec).length > 200_000) throw new SpecError(["spec: maximum length is 200000 JSON characters."]);
  if (missingInputs(spec).length) return { spec, results: null };
  const { results } = await underwrite(spec);
  return { spec, results };
}

router.get("/templates", (_req, res) => {
  res.json(templates());
});

router.get("/deals", async (_req, res) => {
  const { firm, role } = principal(res);
  const rows = await db.select().from(dealsTable).where(eq(dealsTable.firm, firm)).orderBy(desc(dealsTable.updatedAt));
  res.json(rows.map(d => role === "viewer" ? summary(d) : present(d)));
});

/** Every underwritten deal the firm has not passed on, closed ones included. */
router.get("/portfolio", async (_req, res) => {
  const deals = await db.select().from(dealsTable).where(eq(dealsTable.firm, principal(res).firm));
  const live = deals.filter((d) => d.stage !== "passed");
  const underwritten = live.filter((d) => typeof (d.results as Obj | null)?.headline?.TDC_TOTAL === "number");
  const rows = underwritten.map((d) => {
    const { deal, parties } = d.spec as Obj;
    const { headline } = d.results as Obj;
    return {
      tdc_total: headline.TDC_TOTAL,
      verdict: headline.VERDICT,
      state: String(deal?.deal_state ?? "").trim().toUpperCase(),
      syndicator: parties?.syndicator,
      construction_lender: parties?.construction_lender,
      perm_lender: parties?.perm_lender,
    };
  });
  res.json({
    ...(await rollup(rows)),
    notUnderwritten: live.length - underwritten.length,
    passed: deals.length - live.length,
    qcFailed: underwritten.filter((d) => (d.results as Obj).qc?.status === "FAIL").length,
  });
});

router.post("/deals", async (req, res) => {
  const body = CreateDealBody.safeParse(req.body);
  if (!body.success) {
    res.status(400).json({ error: "Invalid deal." });
    return;
  }
  const { name, templateId, spec: supplied } = body.data;
  const base = templateId ? templateSpec(templateId) : supplied ? (supplied as Obj) : blankSpec(name || "Untitled deal");
  if (!base) {
    res.status(400).json({ error: "Unknown sample deal." });
    return;
  }
  if (name && base.deal !== undefined) inspectInputs({ deal: base.deal }, true);
  if (name) base.deal = { ...base.deal, deal_name: name };
  const { spec, results } = await prepare(base);
  const [row] = await db
    .insert(dealsTable)
    .values({
      id: randomUUID(),
      firm: principal(res).firm,
      name: String((spec.deal as Obj).deal_name || "Untitled deal").slice(0, 160),
      spec,
      results,
      checklist: DEFAULT_CHECKLIST.map(([category, title]) => ({ id: randomUUID(), category, title, done: false })),
    })
    .returning();
  res.status(201).json(present(row));
});

router.get("/deals/:id", async (req, res) => {
  const deal = await find(req, res);
  if (deal) res.json(present(deal));
});

router.patch("/deals/:id", async (req, res) => {
  const body = UpdateDealBody.safeParse(req.body);
  if (!body.success) {
    res.status(400).json({ error: "Invalid change." });
    return;
  }
  const deal = await find(req, res);
  if (!deal) return;
  const { stage, buyBoxId, checklist, spec } = body.data;
  if (deal.stage === "closed") {
    res.status(409).json(CLOSED);
    return;
  }
  if (stage === "ic_approved" && deal.stage !== "ic_approved") {
    res.status(409).json({ error: "Only a committee approval can mark a deal IC Approved." });
    return;
  }
  if (stage === "closed") {
    // Serializable so an edit cannot slip in between the check and the close.
    const closed = await db.transaction(
      async (tx) => {
        const [current] = await tx.select().from(dealsTable).where(own(req, res)).for("update");
        if (!current || current.stage !== "ic_approved" || !approvalIsCurrent(await committeeCase(tx, current, principal(res)))) return null;
        const [row] = await tx.update(dealsTable).set({ stage: "closed", updatedAt: new Date() }).where(own(req, res)).returning();
        return row;
      },
      { isolationLevel: "serializable" },
    );
    if (!closed) res.status(409).json({ error: "Closing needs a current committee approval." });
    else res.json(present(closed));
    return;
  }
  if (buyBoxId) {
    const [box] = await db.select({ id: buyBoxesTable.id }).from(buyBoxesTable).where(and(eq(buyBoxesTable.id, buyBoxId), eq(buyBoxesTable.firm, principal(res).firm)));
    if (!box) {
      res.status(400).json({ error: "Unknown buy box." });
      return;
    }
  }
  const changes: Obj = { updatedAt: new Date() };
  if (stage) changes.stage = stage;
  if (checklist) changes.checklist = checklist;
  if (buyBoxId !== undefined) {
    changes.buyBoxId = buyBoxId;
    if (buyBoxId !== deal.buyBoxId && !stage) changes.stage = unapprove;
  }
  if (spec) {
    const next = await prepare(spec as Obj);
    changes.spec = next.spec;
    changes.results = next.results;
    changes.review = null;
    changes.name = String((next.spec.deal as Obj).deal_name || deal.name).slice(0, 160);
    changes.stage ??= unapprove;
  }
  const [row] = await db.update(dealsTable).set(changes).where(open(req, res)).returning();
  if (!row) res.status(409).json(CLOSED);
  else res.json(present(row));
});

router.delete("/deals/:id", async (req, res) => {
  const [signed] = await db.select({ id: signaturesTable.id }).from(signaturesTable).where(and(eq(signaturesTable.dealId, String(req.params.id)), eq(signaturesTable.firm, principal(res).firm))).limit(1);
  if (signed) {
    res.status(409).json({ error: "A deal with committee signatures cannot be deleted. Mark it Passed instead." });
    return;
  }
  await db.delete(dealsTable).where(open(req, res));
  res.status(204).end();
});

router.post("/deals/:id/underwrite", async (req, res) => {
  const deal = await find(req, res);
  if (!deal) return;
  const missing = missingInputs(deal.spec as Obj);
  if (missing.length) {
    res.status(422).json({ error: "Missing inputs: " + missing.join(", ") + "." });
    return;
  }
  if (deal.stage === "closed") {
    res.status(409).json(CLOSED);
    return;
  }
  const { spec, results } = await prepare(deal.spec);
  // Skip the write if the inputs were edited while the model was running.
  const [row] = await db
    .update(dealsTable)
    .set({ spec, results, review: null, updatedAt: new Date() })
    .where(and(open(req, res), sql`${dealsTable.spec} = ${JSON.stringify(deal.spec)}::jsonb`))
    .returning();
  if (!row) res.status(409).json({ error: "The deal changed while underwriting. Run it again." });
  else res.json(present(row));
});

router.get("/deals/:id/workbook", async (req, res) => {
  const deal = await find(req, res);
  if (!deal) return;
  if (!deal.results) {
    res.status(409).json({ error: "Underwrite the deal before exporting." });
    return;
  }
  inspectInputs(deal.spec, true);
  const { results, workbook } = await underwrite(omitNullFields(deal.spec));
  // The skill's rule: a workbook that fails quality control is never delivered.
  if ((results.qc as Obj).status === "FAIL") {
    res.status(409).json({ error: "The workbook failed quality control and cannot be delivered." });
    return;
  }
  const file = `${deal.name.replace(/[^A-Za-z0-9]+/g, "_").slice(0, 80) || "Deal"}_LIHTC_Model_${today().replaceAll("-", "")}.xlsx`;
  res.attachment(file).send(workbook);
});

router.post("/deals/:id/analyst", async (req, res) => {
  const deal = await find(req, res);
  if (!deal) return;
  if (!deal.results) {
    res.status(422).json({ error: "Underwrite the deal before asking for a review." });
    return;
  }
  const review = await reviewDeal(deal.spec, deal.results);
  // Only attach the review if the inputs it describes have not changed meanwhile.
  const [row] = await db
    .update(dealsTable)
    .set({ review })
    .where(and(open(req, res), sql`${dealsTable.spec} = ${JSON.stringify(deal.spec)}::jsonb`))
    .returning();
  if (!row) {
    res.status(409).json({ error: "The deal changed during the review. Run it again." });
    return;
  }
  res.json(present(row));
});

router.post("/intake", async (req, res) => {
  const body = ExtractIntakeBody.safeParse(req.body);
  if (!body.success) {
    res.status(400).json({ error: "Attach up to eight documents with readable text." });
    return;
  }
  const extracted = await extractSpec(body.data.documents);
  const spec = blankSpec("New deal") as Obj;
  const { inputs, warnings } = intakeInputs(extracted.spec);
  for (const [key, value] of Object.entries(inputs)) {
    if (value && typeof value === "object" && !Array.isArray(value)) {
      spec[key] = { ...spec[key], ...value };
      if (key === "debt") spec.debt.perm = { ...blankSpec("").debt.perm, ...(value as Obj).perm };
    } else spec[key] = value;
  }
  res.json({ spec, missing: missingInputs(spec), warnings: [...extracted.warnings, ...warnings, ...inspectInputs(spec, true)] });
});

router.get("/buy-boxes", async (_req, res) => {
  res.json(await db.select().from(buyBoxesTable).where(eq(buyBoxesTable.firm, principal(res).firm)).orderBy(buyBoxesTable.name));
});
router.post("/buy-boxes", async (req, res) => {
  const body = CreateBuyBoxBody.safeParse(req.body);
  if (!body.success) {
    res.status(400).json({ error: "Invalid buy box." });
    return;
  }
  const [row] = await db.insert(buyBoxesTable).values({ ...body.data, id: randomUUID(), firm: principal(res).firm }).returning();
  res.status(201).json(row);
});
router.delete("/buy-boxes/:id", async (req, res) => {
  const { firm } = principal(res);
  const id = String(req.params.id);
  await db.transaction(async (tx) => {
    // Closed deals keep their reference; their signed snapshot holds the criteria.
    await tx
      .update(dealsTable)
      .set({ buyBoxId: null, stage: unapprove })
      .where(and(eq(dealsTable.buyBoxId, id), eq(dealsTable.firm, firm), ne(dealsTable.stage, "closed")));
    await tx.delete(buyBoxesTable).where(and(eq(buyBoxesTable.id, id), eq(buyBoxesTable.firm, firm)));
  });
  res.status(204).end();
});

export default router;
