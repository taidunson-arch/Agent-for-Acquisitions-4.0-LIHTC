import { randomUUID } from "node:crypto";
import { SignCommitteeBody } from "@workspace/api-zod";
import { db, dealsTable, signaturesTable, type DealRow } from "@workspace/db";
import { and, desc, eq } from "drizzle-orm";
import { Router, type IRouter, type Request, type Response } from "express";
import { principal } from "../lib/access";
import { committeeCase, eligible } from "../lib/committee";

type Obj = Record<string, any>;
const router: IRouter = Router();
const own = (req: Request, res: Response) => and(eq(dealsTable.id, String(req.params.id)), eq(dealsTable.firm, principal(res).firm));
const isLocked = (stage: string) => stage === "closed" || stage === "passed";

async function view(deal: DealRow, res: Response) {
  const p = principal(res);
  const c = await committeeCase(db, deal, p);
  return {
    revision: c.revision,
    status: c.status,
    blocks: c.blocks,
    allowed: isLocked(deal.stage) ? [] : eligible(c.events, c.revision, p.email, p.role, !!c.blocks.length),
    events: c.events.map(({ firm: _firm, dealId: _deal, at, ...e }) => ({ ...e, at: at.toISOString() })),
  };
}

router.get("/committee", async (_req, res) => {
  const p = principal(res);
  const signed = await db.selectDistinct({ id: signaturesTable.dealId }).from(signaturesTable).where(eq(signaturesTable.firm, p.firm));
  const ids = new Set(signed.map((s) => s.id));
  const deals = await db.select().from(dealsTable).where(eq(dealsTable.firm, p.firm)).orderBy(desc(dealsTable.updatedAt));
  const items = [];
  for (const d of deals.filter((d) => ids.has(d.id))) {
    const c = await committeeCase(db, d, p);
    items.push({ dealId: d.id, name: d.name, stage: d.stage, status: c.status });
  }
  res.json(items);
});

router.get("/deals/:id/committee", async (req, res) => {
  const [deal] = await db.select().from(dealsTable).where(own(req, res));
  if (!deal) res.status(404).json({ error: "Deal not found." });
  else res.json(await view(deal, res));
});

router.post("/deals/:id/committee", async (req, res) => {
  const body = SignCommitteeBody.safeParse(req.body);
  if (!body.success || !body.data.note.trim()) {
    res.status(400).json({ error: "Explain this decision." });
    return;
  }
  const { action, revision, last, note } = body.data;
  const p = principal(res);
  const outcome = await db
    .transaction(
      async (tx) => {
        const [deal] = await tx.select().from(dealsTable).where(own(req, res)).for("update");
        if (!deal || isLocked(deal.stage)) return 409;
        const c = await committeeCase(tx, deal, p);
        // The signer must be looking at what is on file now.
        if (c.revision !== revision || (c.events[0]?.id ?? "") !== last) return 409;
        if (!eligible(c.events, revision, p.email, p.role, !!c.blocks.length).includes(action)) return 403;
        const results = deal.results as Obj | null;
        await tx.insert(signaturesTable).values({
          id: randomUUID(),
          firm: p.firm,
          dealId: deal.id,
          action,
          actor: p.email,
          role: p.role,
          note: note.trim(),
          revision,
          snapshot:
            action === "submit"
              ? { name: deal.name, spec: deal.spec, headline: results?.headline, tests: results?.tests, sources: results?.sources, qc: results?.qc, buyBox: c.box ?? null, checklist: deal.checklist, blocks: c.blocks }
              : null,
        });
        await tx.update(dealsTable).set({ stage: action === "approve" ? "ic_approved" : "due_diligence", updatedAt: new Date() }).where(own(req, res));
        return 200;
      },
      { isolationLevel: "serializable" },
    )
    .catch((error) => {
      if ((error.cause ?? error).code === "40001") return 409;
      throw error;
    });
  if (outcome === 409) res.status(409).json({ error: "The case changed. Refresh before signing." });
  else if (outcome === 403) res.status(403).json({ error: "You are not eligible for this step." });
  else {
    const [deal] = await db.select().from(dealsTable).where(own(req, res));
    res.json(await view(deal, res));
  }
});

export default router;
