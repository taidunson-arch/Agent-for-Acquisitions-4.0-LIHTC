import { createHash, randomUUID } from "node:crypto";
import { clerkClient, getAuth } from "@clerk/express";
import { activityTable, db, membersTable } from "@workspace/db";
import { and, eq, isNull, or, sql } from "drizzle-orm";
import type { Request, RequestHandler, Response } from "express";

export const roles = ["viewer", "analyst", "reviewer", "approver", "admin"] as const;
export type Role = (typeof roles)[number];
export type Principal = { userId: string; email: string; firm: string; role: Role };

export const principal = (res: Response) => res.locals.principal as Principal;

/** One rule table for every route. Committee eligibility is checked again when signing. */
export function permits(role: Role, method: string, path: string, body?: Record<string, unknown>) {
  const read = method === "GET" || method === "HEAD";
  if (path === "/access") return read;
  if (path === "/team") return role === "admin";
  if (role === "viewer") return read && path === "/deals";
  if (read) return true;
  if (/^\/deals\/[^/]+\/committee$/.test(path)) return ["analyst", "reviewer", "approver"].includes(role);
  if (method === "PATCH" && body?.stage === "closed")
    return role === "approver" && Object.keys(body).every((k) => k === "stage" || k === "expectedUpdatedAt");
  if (path.startsWith("/buy-boxes") || (method === "DELETE" && /^\/deals\/[^/]+$/.test(path))) return role === "admin";
  return role === "analyst" || role === "admin";
}

async function verifiedEmail(userId: string) {
  const user = await clerkClient.users.getUser(userId);
  const address = user.primaryEmailAddress;
  return address?.verification?.status === "verified" ? address.emailAddress.toLowerCase() : null;
}

/** The operator names the first administrator by SHA-256 of their email. */
async function initializeFirstAdmin(userId: string, email: string) {
  const configured = process.env.ACQ_FIRST_ADMIN_EMAIL_SHA256;
  if (!configured || createHash("sha256").update(email).digest("hex") !== configured) return;
  await db.transaction(async (tx) => {
    await tx.execute(sql`SELECT pg_advisory_xact_lock(hashtext('lihtc-first-admin'))`);
    // Removed members keep their row, so this can never run twice.
    if ((await tx.select({ id: membersTable.id }).from(membersTable).limit(1)).length) return;
    await tx.insert(membersTable).values({ id: randomUUID(), firm: "primary", email, userId, role: "admin" });
    await tx
      .insert(activityTable)
      .values({ id: randomUUID(), firm: "primary", actor: email, action: "First administrator activated" });
  });
}

class IdentityUnavailable extends Error {}
const pending = new Map<string, Promise<string | null>>();
function lookup(id: string) {
  const existing = pending.get(id);
  if (existing) return existing;
  let timer: ReturnType<typeof setTimeout>;
  const request = Promise.race([
    verifiedEmail(id),
    new Promise<never>((_, reject) => {
      timer = setTimeout(reject, 8000);
    }),
  ])
    .catch(() => {
      throw new IdentityUnavailable();
    })
    .finally(() => {
      clearTimeout(timer);
      pending.delete(id);
    });
  pending.set(id, request);
  return request;
}
// Only the verified address is cached. Membership and role are read every request.
const emails = new Map<string, { email: string; until: number }>();

async function resolve(userId: string): Promise<Principal | null> {
  let email = emails.get(userId)?.until! > Date.now() ? emails.get(userId)!.email : null;
  if (!email) {
    email = await lookup(userId);
    if (!email) return null;
    if (emails.size >= 500) emails.delete(emails.keys().next().value!);
    emails.set(userId, { email, until: Date.now() + 15_000 });
  }
  const find = () => db.select().from(membersTable).where(eq(membersTable.email, email));
  let [member] = await find();
  if (!member) {
    await initializeFirstAdmin(userId, email);
    [member] = await find();
  }
  if (!member || !roles.includes(member.role as Role) || (member.userId && member.userId !== userId)) return null;
  if (!member.userId) {
    const bound = await db
      .update(membersTable)
      .set({ userId, updatedAt: new Date() })
      .where(and(eq(membersTable.id, member.id), or(isNull(membersTable.userId), eq(membersTable.userId, userId))))
      .returning({ id: membersTable.id });
    if (!bound.length) return null;
  }
  return { userId, email, firm: member.firm, role: member.role as Role };
}

export async function record(p: Principal, action: string, details = "") {
  await db
    .insert(activityTable)
    .values({ id: randomUUID(), firm: p.firm, actor: p.email, action, details: details.slice(0, 500) });
}

const demoPrefix = "__lihtc_demo__:";
// Resolve real membership before applying the server-selected practice scope.
export function authorization(mode: "live" | "demo" | "initialize"): RequestHandler {
  return async (req, res, next) => {
    res.set("Cache-Control", "private, no-store");
    const { userId } = getAuth(req);
    if (!userId) {
      res.status(401).json({ error: "Sign in to continue." });
      return;
    }
    let member;
    try {
      member = await resolve(userId);
    } catch (e) {
      if (!(e instanceof IdentityUnavailable)) throw e;
      res
        .set("Retry-After", "15")
        .status(503)
        .json({ error: "Sign-in verification temporarily unavailable. Retry in 15 seconds." });
      return;
    }
    if (!member || member.firm.startsWith(demoPrefix)) {
      res.status(403).json({ error: "Ask your firm administrator to authorize your verified email." });
      return;
    }
    if (mode !== "live") member = { ...member, firm: demoPrefix + member.firm };
    const actor = member;
    res.locals.principal = actor;
    const path = req.path.replace(/\/$/, "").toLowerCase();
    const write = !["GET", "HEAD"].includes(req.method);
    if (write && req.get("sec-fetch-site") === "cross-site") {
      res.status(403).json({ error: "Use the portfolio workbench." });
      return;
    }
    const allowed = mode === "initialize" || permits(actor.role, req.method, path, req.body);
    if (!allowed || write) {
      const fields = Object.keys(req.body ?? {})
        .filter((k) => /^\w{1,30}$/.test(k))
        .join(", ");
      res.once("finish", () => {
        record(actor, `${req.method} ${path.slice(0, 120)}`, `${res.statusCode}${fields ? ` · ${fields}` : ""}`).catch(
          () => req.log.error("Could not record activity"),
        );
      });
    }
    if (!allowed) {
      res.status(403).json({ error: "Your role does not permit this." });
      return;
    }
    next();
  };
}
