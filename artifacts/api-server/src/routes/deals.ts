import { inspectInputs, intakeInputs, omitNullFields } from "../lib/validation";
import { randomUUID } from "node:crypto";
import { CreateBuyBoxBody, CreateDealBody, ExtractIntakeBody, UpdateDealBody } from "@workspace/api-zod";
import { buyBoxesTable, db, dealsTable, signaturesTable, type DealRow } from "@workspace/db";
import { and, desc, eq, ne } from "drizzle-orm";
import { Router, type IRouter, type Request, type Response } from "express";
import { principal } from "../lib/access";
import { obsolete, respond, sharedReview } from "../lib/ai-requests";
import { extractSpec } from "../lib/ai";
import {
  approvalIsCurrent,
  committeeCase,
  register,
  diligence,
  DEFAULT_CHECKLIST,
  exception,
  nextVersion,
  isConflict,
} from "../lib/committee";
import { cleanSpec, rollup, SpecError } from "../lib/engine";
import { calculate, download, retain, verifiedId, archive } from "../lib/workbooks";
import { blankSpec, missingInputs, templates, templateSpec } from "../lib/spec";

type Obj = Record<string, any>;
const router: IRouter = Router();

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
  checklist: diligence(d),
  exception: exception(d),
  review: d.review,
  updatedAt: d.updatedAt.toISOString(),
});

const own = (req: Request, res: Response) =>
  and(eq(dealsTable.id, String(req.params.id)), eq(dealsTable.firm, principal(res).firm));
const CLOSED = { error: "This deal is closed and can no longer be changed." };
/** Viewers see the pipeline figures only. */
const summary = (d: DealRow) => {
  const spec = d.spec as Obj;
  return {
    ...present(d),
    exception: d.spec.verdict_override ? { ...exception(d), reason: "Restricted to the deal team" } : undefined,
    missing: undefined,
    inputWarnings: undefined,
    spec: {
      deal: {
        deal_type: spec.deal?.deal_type,
        total_units: spec.deal?.total_units,
      },
    },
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
async function prepare(input: Obj, firm: string, id: string, base?: DealRow, force = false) {
  const spec = omitNullFields(cleanSpec(input) as Obj) as Obj;
  inspectInputs(spec, true);
  spec.deal = { ...(spec.deal ?? {}), build_date: today() };
  if (JSON.stringify(spec).length > 200_000) throw new SpecError(["spec: maximum length is 200000 JSON characters."]);
  if (missingInputs(spec).length) return { spec, results: null, run: undefined };
  return { spec, ...(await calculate(spec, firm, id, base, force)) };
}

router.get("/templates", (_req, res) => {
  res.json(templates());
});

router.get("/deals", async (_req, res) => {
  const { firm, role } = principal(res);
  const rows = await db.select().from(dealsTable).where(eq(dealsTable.firm, firm)).orderBy(desc(dealsTable.updatedAt));
  const project = await register(db, firm);
  res.json(
    rows.map((d) => {
      d.stage = project(d).stage;
      return role === "viewer" ? summary(d) : present(d);
    }),
  );
});

/** Every underwritten deal the firm has not passed on, closed ones included. */
router.get("/portfolio", async (_req, res) => {
  const deals = await db
    .select()
    .from(dealsTable)
    .where(eq(dealsTable.firm, principal(res).firm));
  const live = deals.filter((d) => d.stage !== "passed");
  const underwritten = live.filter((d) => typeof (d.results as Obj | null)?.headline?.TDC_TOTAL === "number");
  const rows = underwritten.map((d) => {
    const { deal, parties } = d.spec as Obj;
    const { headline } = d.results as Obj;
    return {
      tdc_total: headline.TDC_TOTAL,
      verdict: headline.MODEL_VERDICT ?? headline.VERDICT,
      state: String(deal?.deal_state ?? "")
        .trim()
        .toUpperCase(),
      syndicator: parties?.syndicator,
      construction_lender: parties?.construction_lender,
      perm_lender: parties?.perm_lender,
    };
  });
  res.json({
    ...(await rollup(rows)),
    exceptions: underwritten.map(exception).filter(Boolean),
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
  const base = templateId
    ? templateSpec(templateId)
    : supplied
      ? (supplied as Obj)
      : blankSpec(name || "Untitled deal");
  if (!base) {
    res.status(400).json({ error: "Unknown sample deal." });
    return;
  }
  if (name && base.deal !== undefined) inspectInputs({ deal: base.deal }, true);
  if (name) base.deal = { ...base.deal, deal_name: name };
  const id = randomUUID(),
    firm = principal(res).firm;
  const { spec, results, run } = await prepare(base, firm, id);
  const row = await db.transaction(async (tx) => {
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
  });
  res.status(201).json(present(row));
});

router.get("/deals/:id", async (req, res) => {
  const deal = await find(req, res);
  if (deal)
    res.json(
      present({
        ...deal,
        stage: (await committeeCase(db, deal, principal(res))).stage,
      }),
    );
});

const stale = "The deal changed. Refresh and compare the latest version before saving.";
// Expensive work runs before the lock. Compare the version again under lock,
// then derive the stage against the exact results about to be persisted.
async function save(
  req: Request,
  res: Response,
  base: DealRow,
  input: Partial<DealRow> & { run?: Parameters<typeof retain>[1] },
  close = false,
) {
  const { run, ...changes } = input;
  const p = principal(res);
  const outcome = await db
    .transaction(
      async (tx) => {
        const [current] = await tx.select().from(dealsTable).where(own(req, res)).for("update");
        if (!current || current.stage === "closed" || +current.updatedAt !== +base.updatedAt) return stale;
        const before = await committeeCase(tx, current, p);
        if (changes.stage && before.stage === "ic_approved") return "An approved deal can only be closed or revised.";
        if (close && !approvalIsCurrent(before)) return "Closing needs a current committee approval. Refresh the case.";
        // Passing is an intervening decision, even if a later edit restores the signed content.
        // Also retire pre-policy signatures when a legacy Passed deal is reactivated.
        const last = before.events[0];
        if (
          changes.stage &&
          (changes.stage === "passed" || current.stage === "passed") &&
          last &&
          last.action !== "return"
        ) {
          await tx.insert(signaturesTable).values({
            id: randomUUID(),
            firm: p.firm,
            dealId: current.id,
            action: "return",
            actor: p.email,
            role: p.role,
            revision: before.revision,
            note: "Deal marked Passed. Fresh submission required on reactivation.",
          });
        }
        const candidate = { ...current, stage: before.stage, ...changes };
        const after = await committeeCase(tx, candidate, p);
        if (changes.buyBoxId && !after.box) return "The buy box changed. Refresh before saving.";
        if (close && (candidate.spec.deal as Obj)?.build_date !== today()) return "Re-run underwriting before closing.";
        const canClose = close && approvalIsCurrent(after);
        await retain(tx, run);
        if (canClose) {
          await verifiedId(tx, candidate);
          const approvedRunId = last?.workbookId;
          if (!approvedRunId)
            throw new SpecError([
              "No archived approval workbook. Resubmit and obtain fresh signatures before closing.",
            ]);
          await archive(tx, current, approvedRunId);
          changes.results = { ...candidate.results, approvedRunId };
        }
        if (changes.spec && before.revision !== after.revision) changes.review = null;
        const [row] = await tx
          .update(dealsTable)
          .set({
            ...changes,
            stage: canClose ? "closed" : after.stage,
            updatedAt: nextVersion(current),
          })
          .where(own(req, res))
          .returning();
        return close && !canClose ? "Updated underwriting changed the case. Refresh and resubmit for approval." : row;
      },
      { isolationLevel: "serializable" },
    )
    .catch((error) => {
      if (isConflict(error)) return stale;
      throw error;
    });
  if (typeof outcome !== "string" || outcome.startsWith("Updated underwriting")) obsolete(base);
  if (typeof outcome === "string") res.status(409).json({ error: outcome });
  else res.json(present(outcome));
}

router.patch("/deals/:id", async (req, res) => {
  const body = UpdateDealBody.safeParse(req.body);
  if (!body.success) return void res.status(400).json({ error: "Invalid change." });
  const deal = await find(req, res);
  if (!deal) return;
  if (deal.stage === "closed") return void res.status(409).json(CLOSED);
  const { expectedUpdatedAt, stage, buyBoxId, checklist, spec } = body.data;
  if (expectedUpdatedAt !== deal.updatedAt.toISOString()) return void res.status(409).json({ error: stale });
  if (stage === "ic_approved" || (stage && Object.keys(req.body).length !== 2))
    return void res.status(409).json({
      error: "Only committee approval sets IC Approved. Change stages separately.",
    });
  if (stage === "closed") {
    const refresh = (deal.spec.deal as Obj)?.build_date !== today();
    if (refresh && !approvalIsCurrent(await committeeCase(db, deal, principal(res))))
      return void res.status(409).json({ error: "Refresh and obtain current committee approval." });
    return save(req, res, deal, refresh ? await prepare(deal.spec, deal.firm, deal.id, deal) : {}, true);
  }
  const changes: Partial<DealRow> = {};
  if (stage) changes.stage = stage;
  if (checklist) {
    const required = diligence(deal);
    if (
      checklist.length !== required.length ||
      required.some(
        (x, i) => x.id !== checklist[i].id || x.category !== checklist[i].category || x.title !== checklist[i].title,
      )
    )
      return void res.status(422).json({
        error: "Only diligence completion can change. Keep every required item.",
      });
    changes.checklist = checklist;
  }
  if (buyBoxId !== undefined) {
    if (buyBoxId !== null) {
      const [box] = await db
        .select()
        .from(buyBoxesTable)
        .where(and(eq(buyBoxesTable.id, buyBoxId), eq(buyBoxesTable.firm, principal(res).firm)));
      if (!box) return void res.status(400).json({ error: "Unknown buy box." });
    }
    changes.buyBoxId = buyBoxId;
  }
  if (spec) {
    const next = await prepare(spec as Obj, deal.firm, deal.id, deal);
    Object.assign(changes, next, {
      name: String(next.spec.deal.deal_name || deal.name).slice(0, 160),
    });
  }
  await save(req, res, deal, changes);
});

router.delete("/deals/:id", async (req, res) => {
  const status = await db.transaction(async (tx) => {
    const [deal] = await tx.select().from(dealsTable).where(own(req, res)).for("update");
    if (!deal) return 404;
    if (deal.stage === "closed" || (await committeeCase(tx, deal, principal(res))).events.length) return 409;
    await tx.delete(dealsTable).where(own(req, res));
    return 204;
  });
  if (status === 204) res.status(status).end();
  else
    res.status(status).json({
      error: status === 404 ? "Deal not found." : "Signed or closed deals cannot be deleted.",
    });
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
  await save(req, res, deal, await prepare(deal.spec, deal.firm, deal.id, deal, true));
});

router.get("/deals/:id/workbook", async (req, res) => {
  const deal = await find(req, res);
  if (!deal) return;
  if (!deal.results) {
    res.status(409).json({ error: "Underwrite the deal before exporting." });
    return;
  }
  if ((deal.results.qc as Obj)?.status === "FAIL")
    return void res.status(409).json({
      error: "The workbook failed quality control and cannot be delivered.",
    });
  if (!deal.results.runId) inspectInputs(deal.spec, true, deal.stage === "closed");
  const closing = deal.stage === "closed" && req.query.version === "closing";
  const { bytes, day, legacy } = await download(deal, closing);
  res.set("X-Workbook-Origin", legacy ? "reconstruction" : "verified");
  const file = `${deal.name.replace(/[^A-Za-z0-9]+/g, "_").slice(0, 80) || "Deal"}_LIHTC_Model_${legacy ? "RECONSTRUCTION_" : closing ? "CLOSING_" : deal.results.approvedRunId ? "APPROVED_" : ""}${day.replaceAll("-", "")}.xlsx`;
  res.attachment(file).send(bytes);
});

router.post("/deals/:id/analyst", async (req, res) => {
  const deal = await find(req, res);
  if (!deal) return;
  if (!deal.results) {
    res.status(422).json({ error: "Underwrite the deal before asking for a review." });
    return;
  }
  if (deal.stage === "closed") return void res.status(409).json(CLOSED);
  if (req.get("If-Unmodified-Version") && req.get("If-Unmodified-Version") !== deal.updatedAt.toISOString())
    return void res.status(409).json({ error: stale });
  await respond(req, res, async (signal, progress) => {
    const row = await sharedReview(deal, signal, progress);
    return present({
      ...row,
      stage: (await committeeCase(db, row, principal(res))).stage,
    });
  });
});

router.post("/intake", async (req, res) => {
  const body = ExtractIntakeBody.safeParse(req.body);
  if (!body.success) {
    res.status(400).json({ error: "Attach up to eight documents with readable text." });
    return;
  }
  if (body.data.documents.some((d) => !d.text.trim()))
    return void res.status(400).json({ error: "Remove empty documents and retry." });
  await respond(req, res, async (signal, progress) => {
    const extracted = await extractSpec(body.data.documents, signal, progress);
    const spec = blankSpec("New deal") as Obj;
    const { inputs, warnings } = intakeInputs(extracted.spec);
    for (const [key, value] of Object.entries(inputs)) {
      if (value && typeof value === "object" && !Array.isArray(value)) {
        spec[key] = { ...spec[key], ...value };
        if (key === "debt")
          spec.debt.perm = {
            ...blankSpec("").debt.perm,
            ...(value as Obj).perm,
          };
      } else spec[key] = value;
    }
    return {
      spec,
      missing: missingInputs(spec),
      warnings: [...extracted.warnings, ...warnings, ...inspectInputs(spec, true)],
    };
  });
});

router.get("/buy-boxes", async (_req, res) => {
  res.json(
    await db
      .select()
      .from(buyBoxesTable)
      .where(eq(buyBoxesTable.firm, principal(res).firm))
      .orderBy(buyBoxesTable.name),
  );
});
router.post("/buy-boxes", async (req, res) => {
  const body = CreateBuyBoxBody.safeParse(req.body);
  if (!body.success) {
    res.status(400).json({ error: "Invalid buy box." });
    return;
  }
  const [row] = await db
    .insert(buyBoxesTable)
    .values({ ...body.data, id: randomUUID(), firm: principal(res).firm })
    .returning();
  res.status(201).json(row);
});
router.delete("/buy-boxes/:id", async (req, res) => {
  const { firm } = principal(res);
  const id = String(req.params.id);
  const status = await db
    .transaction(
      async (tx) => {
        const [removed] = await tx
          .delete(buyBoxesTable)
          .where(and(eq(buyBoxesTable.id, id), eq(buyBoxesTable.firm, firm)))
          .returning();
        if (!removed) return 404;
        const rows = await tx
          .select()
          .from(dealsTable)
          .where(and(eq(dealsTable.buyBoxId, id), eq(dealsTable.firm, firm), ne(dealsTable.stage, "closed")))
          .for("update");
        const project = await register(tx, firm);
        for (const d of rows) {
          const { stage } = project({ ...d, buyBoxId: null });
          await tx
            .update(dealsTable)
            .set({ buyBoxId: null, stage, updatedAt: nextVersion(d) })
            .where(and(eq(dealsTable.id, d.id), eq(dealsTable.firm, firm)));
        }
        return 204;
      },
      { isolationLevel: "serializable" },
    )
    .catch((error) => {
      if (isConflict(error)) return 409;
      throw error;
    });
  if (status === 204) res.status(status).end();
  else res.status(status).json({ error: status === 404 ? "Buy box not found." : stale });
});

export default router;
