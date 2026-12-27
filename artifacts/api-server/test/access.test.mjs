import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import { after, before, describe, test } from "node:test";
import { fileURLToPath } from "node:url";

const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const pg = createRequire(here("../../../lib/db/package.json"))("pg");
if (!new URL(process.env.DATABASE_URL).pathname.startsWith("/lihtc_test_")) throw Error("Run through test/run.mjs only.");

const accounts = (globalThis.__testAccounts = new Map());
let server, base, db;

/** A signed-in account. `id` differs from the email so takeover can be tested. */
function account(name, { email = `${name}@example.test`, verified = true } = {}) {
  accounts.set(`user_${name}`, { email, verified });
  return `user_${name}`;
}
const who = Object.fromEntries(["first", "admin", "analyst", "reviewer", "approver", "viewer", "rival", "stranger"].map((n) => [n, account(n)]));

async function call(user, method, path, body, headers = {}) {
  const r = await fetch(base + path, {
    method,
    headers: { "content-type": "application/json", ...(user && { "x-test-user": user }), ...headers },
    body: body && JSON.stringify(body),
  });
  const json = r.headers.get("content-type")?.includes("json");
  return { status: r.status, body: json ? await r.json() : null };
}
async function expect(status, name, method, path, body, headers) {
  const r = await call(name && who[name], method, path, body, headers);
  assert.equal(r.status, status, `${name ?? "signed out"} ${method} ${path}: ${JSON.stringify(r.body)?.slice(0, 200)}`);
  return r.body;
}
const get = (path, name = "analyst") => expect(200, name, "GET", path);
const setRole = (name, role, by = "first") => expect(204, by, "POST", "/team", { email: `${name}@example.test`, role });

async function sign(status, name, deal, action, override = {}) {
  const c = await get(`/deals/${deal}/committee`);
  return expect(status, name, "POST", `/deals/${deal}/committee`, { action, revision: c.revision, last: c.events[0]?.id ?? "", note: `test ${action}`, ...override });
}
/** A deal that passes the model's screens, so it can be approved. */
async function approvable() {
  const deal = await expect(201, "analyst", "POST", "/deals", { templateId: "millrace-9pct-nc" });
  deal.spec.verdict_override = "Go";
  deal.spec.verdict_override_reason = "test";
  return expect(200, "analyst", "PATCH", `/deals/${deal.id}`, { spec: deal.spec });
}
async function approve(id) {
  await sign(200, "analyst", id, "submit");
  await sign(200, "reviewer", id, "review");
  await sign(200, "approver", id, "approve");
}
const stageOf = async (id) => (await get(`/deals/${id}`)).stage;
const members = async () => (await db.query("select email, role, firm from lihtc_members order by email")).rows;

before(async () => {
  const { default: app } = await import("./.build/app.mjs");
  server = app.listen(0, "127.0.0.1");
  await new Promise((done) => server.once("listening", done));
  base = `http://127.0.0.1:${server.address().port}/api`;
  db = new pg.Client({ connectionString: process.env.DATABASE_URL });
  await db.connect();
});
after(async () => {
  server?.closeAllConnections();
  server?.close();
  await db?.end();
  // The app's own connection pool stays open; the runner drops the database next.
  setImmediate(() => process.exit());
});

describe("first administrator", () => {
  test("signed out and unknown accounts are refused and create nothing", async () => {
    await expect(401, null, "GET", "/deals");
    await expect(403, "stranger", "GET", "/deals");
    assert.deepEqual(await members(), []);
  });
  test("the named email must be verified", async () => {
    const unverified = account("unverified", { email: "first@example.test", verified: false });
    assert.equal((await call(unverified, "GET", "/access")).status, 403);
    assert.deepEqual(await members(), []);
  });
  test("the named email becomes admin once", async () => {
    assert.equal((await get("/access", "first")).role, "admin");
    await expect(403, "stranger", "GET", "/access");
    assert.equal((await members()).length, 1);
  });
  test("another account with a bound member's email is refused", async () => {
    const copy = account("copy", { email: "first@example.test" });
    assert.equal((await call(copy, "GET", "/access")).status, 403);
  });
});

describe("team and roles", () => {
  before(async () => {
    for (const role of ["admin", "analyst", "reviewer", "approver", "viewer"]) await setRole(role, role);
    execFileSync("node", [here("../assign-member.mjs"), "rival@example.test", "admin", "rival-firm"], { stdio: "pipe" });
  });
  test("a removed first admin stays removed", async () => {
    await setRole("first", "removed", "admin");
    await expect(403, "first", "GET", "/access");
    await setRole("first", "admin", "admin");
  });
  test("nobody can change their own role or take another firm's member", async () => {
    await expect(409, "admin", "POST", "/team", { email: "admin@example.test", role: "viewer" });
    await expect(409, "admin", "POST", "/team", { email: "rival@example.test", role: "viewer" });
    assert.equal((await members()).find((m) => m.email === "rival@example.test").firm, "rival-firm");
  });
  test("only admins manage the team and buy boxes, or delete deals", async () => {
    const deal = await expect(201, "analyst", "POST", "/deals", { name: "Blank" });
    for (const name of ["analyst", "reviewer", "approver", "viewer"]) {
      await expect(403, name, "GET", "/team");
      await expect(403, name, "POST", "/team", { email: "x@example.test", role: "admin" });
      await expect(403, name, "POST", "/buy-boxes", {});
      await expect(403, name, "DELETE", `/deals/${deal.id}`);
    }
    await expect(204, "admin", "DELETE", `/deals/${deal.id}`);
    await expect(404, "analyst", "GET", `/deals/${deal.id}`);
  });
  test("reviewers, approvers and viewers cannot create or edit deals", async () => {
    const deal = await expect(201, "analyst", "POST", "/deals", { templateId: "millrace-9pct-nc" });
    for (const name of ["reviewer", "approver", "viewer"]) {
      await expect(403, name, "POST", "/deals", { name: "No" });
      await expect(403, name, "PATCH", `/deals/${deal.id}`, { stage: "screening" });
      await expect(403, name, "POST", `/deals/${deal.id}/underwrite`);
    }
    await expect(403, "viewer", "GET", `/deals/${deal.id}`);
    await expect(403, "viewer", "GET", `/deals/${deal.id}/committee`);
    await expect(403, "viewer", "GET", `/deals/${deal.id}/workbook`);
    const [seen] = await get("/deals", "viewer");
    assert.deepEqual(Object.keys(seen.spec), ["deal"]);
    assert.deepEqual(seen.checklist, []);
    assert.equal(seen.review, null);
  });
  test("cross-site writes are refused and refusals are logged", async () => {
    await expect(403, "analyst", "POST", "/deals", { name: "x" }, { "sec-fetch-site": "cross-site" });
    const { activity } = await get("/team", "admin");
    assert.ok(activity.some((a) => a.actor === "viewer@example.test" && a.details.startsWith("403")));
  });
  test("another firm cannot see or touch a deal", async () => {
    const deal = await expect(201, "analyst", "POST", "/deals", { name: "Private" });
    assert.deepEqual(await get("/deals", "rival"), []);
    await expect(404, "rival", "GET", `/deals/${deal.id}`);
    await expect(404, "rival", "PATCH", `/deals/${deal.id}`, { stage: "passed" });
    await expect(404, "rival", "GET", `/deals/${deal.id}/committee`);
    await call(who.rival, "DELETE", `/deals/${deal.id}`);
    assert.equal((await get(`/deals/${deal.id}`)).stage, deal.stage);
  });
});

describe("three-person signature rule", () => {
  let id;
  before(async () => {
    id = (await expect(201, "analyst", "POST", "/deals", { templateId: "millrace-9pct-nc" })).id;
  });
  // Restore swapped roles even after a failure, so later groups report their own results.
  after(async () => {
    await setRole("analyst", "analyst");
    await setRole("reviewer", "reviewer");
  });
  test("only an analyst submits; a blocked deal can only be returned", async () => {
    for (const name of ["admin", "reviewer", "approver", "viewer"]) await sign(403, name, id, "submit");
    await sign(200, "analyst", id, "submit");
    await sign(403, "reviewer", id, "review");
    await sign(200, "reviewer", id, "return");
  });
  test("steps cannot be skipped, repeated by one person, or signed on stale data", async () => {
    const deal = await get(`/deals/${id}`);
    deal.spec.verdict_override = "Go";
    deal.spec.verdict_override_reason = "test";
    await expect(200, "analyst", "PATCH", `/deals/${id}`, { spec: deal.spec });
    await sign(403, "reviewer", id, "review");
    await sign(200, "analyst", id, "submit");
    await sign(403, "approver", id, "approve");
    await sign(409, "reviewer", id, "review", { revision: "stale" });
    await sign(409, "reviewer", id, "review", { last: "stale" });

    await setRole("analyst", "reviewer");
    await sign(403, "analyst", id, "review");
    await setRole("analyst", "approver");
    await sign(200, "reviewer", id, "review");
    await sign(403, "analyst", id, "approve");
    await setRole("analyst", "analyst");
    await setRole("reviewer", "approver");
    await sign(403, "reviewer", id, "approve");
    await setRole("reviewer", "reviewer");

    await sign(403, "admin", id, "approve");
    await sign(200, "approver", id, "approve");
    assert.equal(await stageOf(id), "ic_approved");
  });
});

describe("approval voiding", () => {
  test("IC Approved cannot be set by hand", async () => {
    const { id } = await approvable();
    await expect(409, "analyst", "PATCH", `/deals/${id}`, { stage: "ic_approved" });
    await expect(409, "approver", "PATCH", `/deals/${id}`, { stage: "closed" });
  });
  test("re-running unchanged inputs keeps it; editing inputs voids it", async () => {
    const { id, spec } = await approvable();
    await approve(id);
    await expect(200, "analyst", "POST", `/deals/${id}/underwrite`);
    assert.equal((await get(`/deals/${id}/committee`)).status, "Approved");
    spec.credit.credit_pricing = 0.9;
    assert.equal((await expect(200, "analyst", "PATCH", `/deals/${id}`, { spec })).stage, "due_diligence");
    assert.equal((await get(`/deals/${id}/committee`)).status, "Changed since last signature");
    await expect(409, "approver", "PATCH", `/deals/${id}`, { stage: "closed" });
  });
  test("applying or deleting a buy box voids it", async () => {
    const box = await expect(201, "admin", "POST", "/buy-boxes", { name: "Loose", minDcr: 0, maxDeferredFeePct: 100, maxTdcPerUnit: 1e9, minLpIrrPct: -100 });
    const { id } = await approvable();
    await approve(id);
    assert.equal((await expect(200, "analyst", "PATCH", `/deals/${id}`, { buyBoxId: box.id })).stage, "due_diligence");
    await approve(id);
    await expect(204, "admin", "DELETE", `/buy-boxes/${box.id}`);
    assert.equal(await stageOf(id), "due_diligence");
  });
  test("closing re-checks the approval against what is on file", async () => {
    const { id } = await approvable();
    await approve(id);
    // A change that bypassed the API leaves the stage at IC Approved.
    await db.query("update lihtc_deals set spec = jsonb_set(spec, '{credit,credit_pricing}', '0.5') where id = $1", [id]);
    await expect(409, "approver", "PATCH", `/deals/${id}`, { stage: "closed" });
  });
});

describe("closed-deal locking", () => {
  let deal, path;
  before(async () => {
    deal = await approvable();
    path = `/deals/${deal.id}`;
    await approve(deal.id);
  });
  test("only an approver closes, and changes nothing else while doing it", async () => {
    await expect(403, "analyst", "PATCH", path, { stage: "closed" });
    await expect(403, "admin", "PATCH", path, { stage: "closed" });
    await expect(403, "approver", "PATCH", path, { stage: "closed", spec: deal.spec });
    assert.equal((await expect(200, "approver", "PATCH", path, { stage: "closed" })).stage, "closed");
  });
  test("a closed deal rejects every write", async () => {
    const before = await get(path);
    await expect(409, "analyst", "PATCH", path, { spec: deal.spec });
    await expect(409, "analyst", "PATCH", path, { stage: "screening" });
    await expect(409, "analyst", "PATCH", path, { checklist: [] });
    await expect(409, "analyst", "PATCH", path, { buyBoxId: null });
    await expect(409, "analyst", "POST", `${path}/underwrite`);
    await expect(409, "admin", "DELETE", path);
    await sign(409, "analyst", deal.id, "submit");
    assert.deepEqual(await get(path), before);
    assert.deepEqual((await get(`${path}/committee`)).allowed, []);
  });
  test("a signed deal cannot be deleted even when open", async () => {
    const open = await approvable();
    await sign(200, "analyst", open.id, "submit");
    await expect(409, "admin", "DELETE", `/deals/${open.id}`);
  });
});
