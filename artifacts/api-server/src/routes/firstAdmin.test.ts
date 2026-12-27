import { test, after } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { sql } from "drizzle-orm";
import { db, members, activity, pool } from "@workspace/db";
import { initializePrimary, matchesFirstAdmin, sessionMember } from "./access";

const email = "owner@example.test";
const digest = createHash("sha256").update(email).digest("hex");
after(() => pool.end());

test("only the exact verified primary address qualifies", async () => {
  assert.equal(
    await sessionMember("unverified", null, async () => null),
    undefined,
  );
  assert.ok(matchesFirstAdmin(email.toUpperCase(), digest));
  assert.ok(!matchesFirstAdmin("other@example.test", digest));
  assert.ok(!matchesFirstAdmin(email, ""));
  assert.ok(!matchesFirstAdmin("owner+alias@example.test", digest));
});

test("first admin is bound once and never restored after revocation", async () => {
  assert.notEqual(process.env.NODE_ENV, "production");
  await db.transaction(async (tx) => {
    await tx.execute(
      sql`CREATE TEMP TABLE firm_members (LIKE public.firm_members INCLUDING ALL) ON COMMIT DROP`,
    );
    await tx.execute(
      sql`CREATE TEMP TABLE firm_activity (LIKE public.firm_activity INCLUDING ALL) ON COMMIT DROP`,
    );
    await tx.execute(
      sql`CREATE TEMP TABLE firm_readiness (LIKE public.firm_readiness INCLUDING ALL) ON COMMIT DROP`,
    );
    await tx.execute(sql`SET LOCAL search_path TO pg_temp`);
    await initializePrimary(tx, "verified", email);
    await initializePrimary(tx, "other", email);
    assert.deepEqual(
      await tx
        .select({
          firm: members.firm,
          role: members.role,
          userId: members.userId,
          email: members.email,
        })
        .from(members),
      [{ firm: "primary", role: "admin", userId: "verified", email }],
    );
    await tx.execute(sql`UPDATE pg_temp.firm_members SET role='removed'`);
    await initializePrimary(tx, "verified", email);
    assert.equal((await tx.select().from(members))[0].role, "removed");
    await tx.execute(sql`DELETE FROM pg_temp.firm_members`);
    await initializePrimary(tx, "verified", email);
    assert.equal((await tx.select().from(members)).length, 0);
    assert.equal((await tx.select().from(activity)).length, 1);
  });
});
