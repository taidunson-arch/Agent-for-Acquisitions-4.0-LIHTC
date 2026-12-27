import { summaries, indexCase } from "../lib/lists";
import { randomUUID } from "node:crypto";
import { SignCommitteeBody } from "@workspace/api-zod";
import { db, dealsTable, signaturesTable, type DealRow } from "@workspace/db";
import { and, desc, eq } from "drizzle-orm";
import { Router, type IRouter, type Request, type Response } from "express";
import { verifiedId } from "../lib/workbooks";
import { principal } from "../lib/access";
import { committeeCase, eligible, diligence, exception, nextVersion, isConflict } from "../lib/committee";

type Obj = Record<string, any>;
const router: IRouter = Router();
const own = (req: Request, res: Response) =>
  and(eq(dealsTable.id, String(req.params.id)), eq(dealsTable.firm, principal(res).firm));
const isLocked = (stage: string) => stage === "closed" || stage === "passed";

async function view(deal: DealRow, res: Response) {
  const p = principal(res);
  const c = await committeeCase(db, deal, p);
  return {
    updatedAt: deal.updatedAt.toISOString(),
    revision: c.revision,
    status: c.status,
    blocks: c.blocks,
    allowed: isLocked(deal.stage) ? [] : eligible(c.events, c.revision, p.email, p.role, !!c.blocks.length),
    events: c.events.map(({ firm: _firm, dealId: _deal, at, ...e }) => ({ ...e, at: at.toISOString() })),
  };
}

router.get("/committee", async (_req, res) => {
  const p = principal(res);
  res.json(await summaries(p.firm, "committee"));
});
router.get("/deals/:id/committee/:eventId", async (req, res) => {
  const t = signaturesTable;
  const [event] = await db
    .select({ snapshot: t.snapshot })
    .from(t)
    .where(
      and(
        eq(t.firm, principal(res).firm),
        eq(t.dealId, String(req.params.id)),
        eq(t.id, String(req.params.eventId)),
        eq(t.action, "submit"),
      ),
    );
  if (!event?.snapshot) return void res.status(404).json({ error: "Submission not found." });
  res.json(event.snapshot);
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
        const accepting = !!deal.spec.verdict_override && (action === "review" || action === "approve");
        if (accepting && body.data.acceptOverride !== true) return 422;
        const results = deal.results as Obj | null;
        await tx.insert(signaturesTable).values({
          id: randomUUID(),
          firm: p.firm,
          dealId: deal.id,
          action,
          actor: p.email,
          role: p.role,
          workbookId: action === "approve" ? await verifiedId(tx, deal) : null,
          note: note.trim() + (accepting ? `\n[Accepted analyst override: ${deal.spec.verdict_override}]` : ""),
          revision,
          snapshot:
            action === "submit"
              ? {
                  name: deal.name,
                  spec: deal.spec,
                  headline: results?.headline,
                  tests: results?.tests,
                  sources: results?.sources,
                  qc: results?.qc,
                  buyBox: c.box ?? null,
                  checklist: diligence(deal),
                  exception: exception(deal),
                  blocks: c.blocks,
                }
              : null,
        });
        await tx
          .update(dealsTable)
          .set({ stage: action === "approve" ? "ic_approved" : "due_diligence", updatedAt: nextVersion(deal) })
          .where(own(req, res));
        await indexCase(tx, deal, c.revision, !!c.blocks.length);
        return 200;
      },
      { isolationLevel: "serializable" },
    )
    .catch((error) => {
      if (isConflict(error)) return 409;
      throw error;
    });
  if (outcome === 409) res.status(409).json({ error: "The case changed. Refresh before signing." });
  else if (outcome === 422) res.status(422).json({ error: "Explicitly accept the analyst override before signing." });
  else if (outcome === 403) res.status(403).json({ error: "You are not eligible for this step." });
  else {
    const [deal] = await db.select().from(dealsTable).where(own(req, res));
    res.json(await view(deal, res));
  }
});

export default router;
