import { randomUUID } from "node:crypto";
import { getAuth } from "@clerk/express";
import {
  CreateBuyBoxBody,
  CreateDealBody,
  ExtractIntakeBody,
  UpdateDealBody,
} from "@workspace/api-zod";
import { buyBoxesTable, db, dealsTable, type DealRow } from "@workspace/db";
import { and, desc, eq, sql } from "drizzle-orm";
import { Router, type IRouter, type Request, type RequestHandler, type Response } from "express";
import { extractSpec, reviewDeal } from "../lib/ai";
import { cleanSpec, SpecError, underwrite } from "../lib/engine";
import { blankSpec, missingInputs, templates, templateSpec } from "../lib/spec";

type Obj = Record<string, any>;
const router: IRouter = Router();

const requireAuth: RequestHandler = (req, res, next) => {
  const { userId } = getAuth(req);
  if (!userId) {
    res.status(401).json({ error: "Sign in to continue." });
    return;
  }
  res.locals.owner = userId;
  next();
};
router.use(requireAuth);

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
  results: d.results,
  checklist: d.checklist,
  review: d.review,
  updatedAt: d.updatedAt.toISOString(),
});

const own = (req: Request, res: Response) => and(eq(dealsTable.id, String(req.params.id)), eq(dealsTable.owner, res.locals.owner));
async function find(req: Request, res: Response) {
  const [deal] = await db.select().from(dealsTable).where(own(req, res));
  if (!deal) res.status(404).json({ error: "Deal not found." });
  return deal;
}

/** Cleans a spec and, when the required inputs are present, underwrites it. */
async function prepare(input: Obj) {
  const spec = cleanSpec(input) as Obj;
  if (JSON.stringify(spec).length > 200_000) throw new SpecError(["The deal inputs are too large."]);
  spec.deal = { ...(spec.deal ?? {}), build_date: today() };
  if (missingInputs(spec).length) return { spec, results: null };
  const { results } = await underwrite(spec);
  return { spec, results };
}

router.get("/templates", (_req, res) => {
  res.json(templates());
});

router.get("/deals", async (_req, res) => {
  const rows = await db.select().from(dealsTable).where(eq(dealsTable.owner, res.locals.owner)).orderBy(desc(dealsTable.updatedAt));
  res.json(rows.map(present));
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
  if (name) base.deal = { ...base.deal, deal_name: name };
  const { spec, results } = await prepare(base);
  const [row] = await db
    .insert(dealsTable)
    .values({
      id: randomUUID(),
      owner: res.locals.owner,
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
  const changes: Partial<DealRow> = { updatedAt: new Date() };
  if (stage) changes.stage = stage;
  if (checklist) changes.checklist = checklist;
  if (buyBoxId !== undefined) changes.buyBoxId = buyBoxId;
  if (spec) {
    const next = await prepare(spec as Obj);
    changes.spec = next.spec;
    changes.results = next.results;
    changes.review = null;
    changes.name = String((next.spec.deal as Obj).deal_name || deal.name).slice(0, 160);
  }
  const [row] = await db.update(dealsTable).set(changes).where(own(req, res)).returning();
  res.json(present(row));
});

router.delete("/deals/:id", async (req, res) => {
  await db.delete(dealsTable).where(own(req, res));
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
  const { spec, results } = await prepare(deal.spec);
  const [row] = await db.update(dealsTable).set({ spec, results, review: null, updatedAt: new Date() }).where(own(req, res)).returning();
  res.json(present(row));
});

router.get("/deals/:id/workbook", async (req, res) => {
  const deal = await find(req, res);
  if (!deal) return;
  if (!deal.results) {
    res.status(409).json({ error: "Underwrite the deal before exporting." });
    return;
  }
  const { results, workbook } = await underwrite(deal.spec);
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
    .where(and(own(req, res), sql`${dealsTable.spec} = ${JSON.stringify(deal.spec)}::jsonb`))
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
  for (const [key, value] of Object.entries(cleanSpec(extracted.spec) as Obj)) {
    if (key === "verdict_override" || key === "verdict_override_reason") continue;
    if (value && typeof value === "object" && !Array.isArray(value)) {
      spec[key] = { ...spec[key], ...value };
      if (key === "debt") spec.debt.perm = { ...blankSpec("").debt.perm, ...(value as Obj).perm };
    } else spec[key] = value;
  }
  res.json({ spec, missing: missingInputs(spec), warnings: extracted.warnings });
});

const boxes = (owner: string) => db.select().from(buyBoxesTable).where(eq(buyBoxesTable.owner, owner)).orderBy(buyBoxesTable.name);
router.get("/buy-boxes", async (_req, res) => {
  res.json(await boxes(res.locals.owner));
});
router.post("/buy-boxes", async (req, res) => {
  const body = CreateBuyBoxBody.safeParse(req.body);
  if (!body.success) {
    res.status(400).json({ error: "Invalid buy box." });
    return;
  }
  const [row] = await db.insert(buyBoxesTable).values({ ...body.data, id: randomUUID(), owner: res.locals.owner }).returning();
  res.status(201).json(row);
});
router.delete("/buy-boxes/:id", async (req, res) => {
  const owner = res.locals.owner as string;
  await db.delete(buyBoxesTable).where(and(eq(buyBoxesTable.id, String(req.params.id)), eq(buyBoxesTable.owner, owner)));
  await db.update(dealsTable).set({ buyBoxId: null }).where(and(eq(dealsTable.buyBoxId, String(req.params.id)), eq(dealsTable.owner, owner)));
  res.status(204).end();
});

export default router;
