import { randomUUID } from "node:crypto";
import { SetMemberBody } from "@workspace/api-zod";
import { activityTable, db, membersTable } from "@workspace/db";
import { and, desc, eq } from "drizzle-orm";
import { Router, type IRouter } from "express";
import { principal, record } from "../lib/access";

const router: IRouter = Router();

router.get("/access", (_req, res) => {
  const { email, firm, role } = principal(res);
  res.json({ email, firm, role });
});

router.get("/team", async (_req, res) => {
  const { firm } = principal(res);
  const members = await db.select().from(membersTable).where(eq(membersTable.firm, firm)).orderBy(membersTable.email);
  const activity = await db.select().from(activityTable).where(eq(activityTable.firm, firm)).orderBy(desc(activityTable.at)).limit(50);
  res.json({
    members: members.map((m) => ({ id: m.id, email: m.email, role: m.role, active: !!m.userId })),
    activity: activity.map(({ firm: _firm, at, ...a }) => ({ ...a, at: at.toISOString() })),
  });
});

router.post("/team", async (req, res) => {
  const body = SetMemberBody.safeParse(req.body);
  if (!body.success) {
    res.status(400).json({ error: "Check the email and role." });
    return;
  }
  const p = principal(res);
  const email = body.data.email.trim().toLowerCase();
  const { role } = body.data;
  if (email === p.email) {
    res.status(409).json({ error: "You cannot change your own role." });
    return;
  }
  const [existing] = await db.select().from(membersTable).where(eq(membersTable.email, email));
  if (existing && existing.firm !== p.firm) {
    res.status(409).json({ error: "That account is not available." });
    return;
  }
  if (existing)
    await db.update(membersTable).set({ role, updatedAt: new Date() }).where(and(eq(membersTable.id, existing.id), eq(membersTable.firm, p.firm)));
  else if (role !== "removed") await db.insert(membersTable).values({ id: randomUUID(), firm: p.firm, email, role }).onConflictDoNothing();
  await record(p, "Membership changed", `${email}: ${existing?.role ?? "new"} → ${role}`);
  res.status(204).end();
});

export default router;
