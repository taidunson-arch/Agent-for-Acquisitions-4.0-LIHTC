import { readFileSync } from "node:fs";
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
  if (method === "PATCH" && !body.expectedUpdatedAt && status !== 403 && status !== 404) body = {...body, expectedUpdatedAt:(await get(path,name)).updatedAt};
  const r = await call(name && who[name], method, path, body, headers);
  assert.equal(r.status, status, `${name ?? "signed out"} ${method} ${path}: ${JSON.stringify(r.body)?.slice(0, 200)}`);
  return r.body;
}
const get = (path, name = "analyst") => expect(200, name, "GET", path);
const setRole = (name, role, by = "first") => expect(204, by, "POST", "/team", { email: `${name}@example.test`, role });

async function sign(status, name, deal, action, override = {}) {
  const c = await get(`/deals/${deal}/committee`);
  return expect(status, name, "POST", `/deals/${deal}/committee`, { action, revision: c.revision, last: c.events[0]?.id ?? "", note: `test ${action}`, acceptOverride:true, ...override });
}
/** A fully diligenced deal submitted as a justified exception. */
async function approvable() {
  const deal = await expect(201, "analyst", "POST", "/deals", { templateId: "millrace-9pct-nc" });
  deal.spec.verdict_override = "Go";
  deal.spec.verdict_override_reason = "Committed reserve funding covers the initial operating shortfall.";
  return expect(200, "analyst", "PATCH", `/deals/${deal.id}`, { spec: deal.spec, checklist:deal.checklist.map(x=>({...x,done:true})) });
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
    for(const key of ['spec','results','checklist','review'])assert.equal(seen[key],undefined);
    assert.equal(seen.units,40);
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
    deal.spec.verdict_override_reason = "Committed reserve funding covers the initial operating shortfall.";
    await expect(200, "analyst", "PATCH", `/deals/${id}`, { spec: deal.spec, checklist:deal.checklist.map(x=>({...x,done:true})) });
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

describe('underwriting input integrity', () => {
  before(async () => { await get("/access", "first"); await setRole("analyst", "analyst"); });
  test('107 rows preserve Millrace costs, long notes and workbook warnings', async () => {
    const original = await expect(201, 'analyst', 'POST', '/deals', {templateId:'millrace-9pct-nc'});
    const {spec} = original;
    const hard = spec.budget.find(b => b.amount === 9170000);
    spec.budget = spec.budget.filter(b => b !== hard);
    for (let i=0;i<90;i++) spec.budget.push({...hard, name:`Trade ${i+1}`, amount:i===89 ? hard.amount - 89 * 101890 : 101890});
    spec.notes.push('a'.repeat(5000), '  ==1+2');
    spec.debt.soft_sources[0].mandatory = true;
    spec.debt.soft_sources[0].annual_payment = 0;
    const deal = await expect(201,'analyst','POST','/deals',{spec});
    const stored = await get(`/deals/${deal.id}`);
    assert.equal(stored.spec.budget.length,107);
    assert.equal(stored.spec.budget.reduce((s,b)=>s+b.amount,0),14449500);
    assert.equal(stored.results.headline.TDC_TOTAL, original.results.headline.TDC_TOTAL);
    assert.equal(stored.results.qc.status,'PASS');
    assert.equal(stored.spec.notes.at(-2).length,5000);
    assert.equal(stored.spec.notes.at(-1),'1+2');
    assert.match(stored.inputWarnings.join(' '),/mandatory-pay/);
  });
  test('draft gaps and unused keys stay visible; counterparty names are recognized', async () => {
    const deal = await expect(201,'analyst','POST','/deals',{spec:{operations:{vacancy:0.25},credit:{price_per_credit:0.8},parties:{syndicator:'Example'},budget:[{amunt:5}]}});
    assert.equal(deal.results,null);
    assert.equal(deal.inputWarnings.length,3);
    assert.match(deal.inputWarnings.join(' '),/operations.vacancy/);
    assert.match(deal.inputWarnings.join(' '),/budget\[0\].amunt/);
    for (const key of ['Assumptions date','Rent limits effective date','Utility allowance effective date','QAP year','Placed-in-service year']) assert.ok(deal.missing.includes(key));
    await expect(422,'analyst','POST',`/deals/${deal.id}/underwrite`);
  });
  test('invalid types, dates and excessive sizes are refused by path before writing', async () => {
    const deal = await expect(201,'analyst','POST','/deals',{name:'Safe draft'});
    for (const [spec,field] of [
      [{assumption_vintage:{date:'08/15/2026'}},'assumption_vintage.date'],
      [{assumption_vintage:{ami_effective_date:'2026-02-29'}},'assumption_vintage.ami_effective_date'],
      [{assumption_vintage:{ua_effective_date:'invalid'}},'assumption_vintage.ua_effective_date'],
      [{operations:{vacancy_pct:'5%'}},'operations.vacancy_pct'],
      [{budget:[{amount:'1'}]},'budget[0].amount'], [{unit_mix:[null]},'unit_mix[0]'],
      [{budget:Array(501).fill({})},'budget: maximum list length is 500'],
      [{notes:['a'.repeat(10001)]},'notes[0]: maximum length is 10000'],
      [{notes:Array(21).fill('a'.repeat(10000))},'200000'],
      [{deep:[[[[[[[[0]]]]]]]]},'depth is 8'],
      [{fields:Object.fromEntries(Array.from({length:121},(_,i)=>[i,i]))},'120 fields'],
    ]) {
      const failure = await expect(422,'analyst','PATCH',`/deals/${deal.id}`,{spec});
      assert.ok(failure.error.includes(field),failure.error);
    }
    assert.deepEqual(await get(`/deals/${deal.id}`),deal);
  });
});

test('intake keeps a repairable draft when individual extracted fields are invalid', async () => {
  await get('/access','first');
  await setRole('analyst','analyst');
  globalThis.testExtraction = { spec: {
    verdict_override: 777, verdict_override_reason: {},
    deal:{deal_name:'Example', qct_dda:'yes'},
    assumption_vintage:{date:'April 1, 2026',ua_effective_date:null,ami_effective_date:'2026-02-03'},
    operations:{vacancy_pct:'6.5%',vacancy:0.4},
    budget:[{amount:100,name:'Good'}, {amount:'??',name:'Keep this line'}],
  }};
  try {
    const draft = await expect(200,'analyst','POST','/intake',{documents:[{fileName:'example.txt',text:'Example'}]});
    assert.deepEqual(draft.spec.budget,[{amount:100,name:'Good'},{name:'Keep this line'}]);
    assert.deepEqual(draft.spec.assumption_vintage,{ami_effective_date:'2026-02-03'});
    assert.equal(draft.spec.verdict_override,undefined);
    for (const field of ['Assumptions date','Utility allowance effective date','budget[1].amount']) assert.ok(draft.missing.includes(field));
    for (const value of ['April 1, 2026','null','6.5%','yes','operations.vacancy','budget[1].amount']) assert.ok(draft.warnings.join(' ').includes(value));
    draft.spec.credit.applicable_pct = null;
    const saved = await expect(201,'analyst','POST','/deals',{spec:draft.spec});
    assert.equal(saved.results,null);
    assert.equal(saved.spec.credit.applicable_pct,undefined);
  } finally { delete globalThis.testExtraction; }
});

describe("signed case consistency", () => {
  const reason = "Committed reserve funding covers the initial operating shortfall.";
  const sample = () => ({
    ...JSON.parse(readFileSync(here("../lihtc/assets/test_specs/millrace_commons_9pct.json"), "utf8")),
    verdict_override: "Go",
    verdict_override_reason: reason,
  });
  const create = (spec) => expect(201, "analyst", "POST", "/deals", { spec });
  const patch = (id, body, status = 200) => expect(status, "analyst", "PATCH", `/deals/${id}`, body);
  const complete = (d) => patch(d.id, { checklist: d.checklist.map((x) => ({ ...x, done: true })) });
  test("missing records, legacy stages and replaced requirements", async () => {
    await expect(404, "admin", "DELETE", "/deals/missing");
    await expect(404, "admin", "DELETE", "/buy-boxes/missing");
    const { id } = await create({ deal: { deal_name: "Older draft" } });
    await db.query("update lihtc_deals set stage='ic_approved', checklist='[]' where id=$1", [id]);
    const d = await get(`/deals/${id}`);
    assert.equal(d.stage, "due_diligence");
    assert.equal(d.checklist.length, 10);
    assert.equal((await get("/deals")).find((x) => x.id === id).stage, d.stage);
    assert.deepEqual((await get(`/deals/${id}/committee`)).allowed, ["submit"]);
    await patch(id, { checklist: [] }, 422);
    await patch(id, { checklist: d.checklist.map((x) => ({ ...x, title: "substitute" })) }, 422);
    await sign(200, "analyst", id, "submit");
    await sign(200, "reviewer", id, "return");
  });
  test("justification, diligence, separate exception decisions, reversions and mixed stage requests", async () => {
    for (const text of [undefined, "  ", "test"])
      await expect(422, "analyst", "POST", "/deals", { spec: { verdict_override: "Go", verdict_override_reason: text } });
    const d = await create(sample());
    const { id, spec } = d;
    const path = `/deals/${id}`;
    assert.equal(d.exception.model, "No-Go");
    assert.equal(d.exception.effective, "Go");
    assert.equal((await get("/deals", "viewer")).find((x) => x.id === id).exception.reason, "Restricted to the deal team");
    assert.ok((await get("/portfolio")).exceptions.some((x) => x.reason === reason));
    const c = await sign(200, "analyst", id, "submit");
    assert.ok(c.blocks.some((x) => x.includes("diligence")));
    await sign(403, "reviewer", id, "review");
    await sign(200, "reviewer", id, "return");
    const done = await complete(d);
    const submitted = await sign(200, "analyst", id, "submit");
    assert.equal(submitted.events[0].snapshot,undefined);
    assert.equal(submitted.events[0].hasSnapshot,true);
    const snapshotPath=`/deals/${id}/committee/${submitted.events[0].id}`;
    assert.equal((await get(snapshotPath)).exception.reason, reason);
    await expect(403,'viewer','GET',snapshotPath);
    await expect(404,'rival','GET',snapshotPath);
    await sign(422, "reviewer", id, "review", { acceptOverride: undefined });
    await sign(200, "reviewer", id, "review");
    await sign(422, "approver", id, "approve", { acceptOverride: false });
    const approved = await sign(200, "approver", id, "approve");
    assert.ok(approved.events.slice(0, 2).every((e) => e.note.includes("Accepted analyst override")));
    await db.query("update lihtc_deals set stage='due_diligence' where id=$1", [id]);
    assert.equal(await stageOf(id), "ic_approved");
    for (const body of [
      { stage: "passed" },
      { stage: "ic_approved", spec },
      { stage: "ic_approved", buyBoxId: null },
      { stage: "screening", spec },
    ])
      await patch(id, body, 409);
    assert.equal((await patch(id, { spec })).stage, "ic_approved");
    assert.equal((await patch(id, { spec: { deal: { deal_name: "Incomplete" } } })).stage, "due_diligence");
    assert.equal((await patch(id, { spec })).stage, "ic_approved");
    const box = await expect(201, "admin", "POST", "/buy-boxes", {
      name: "Test",
      minDcr: 0,
      maxDeferredFeePct: 100,
      maxTdcPerUnit: 1e9,
      minLpIrrPct: -100,
    });
    await patch(id, { buyBoxId: box.id });
    assert.equal((await patch(id, { buyBoxId: null })).stage, "ic_approved");
    await patch(id, { buyBoxId: box.id });
    await expect(204, "admin", "DELETE", `/buy-boxes/${box.id}`);
    assert.equal(await stageOf(id), "ic_approved");
    await patch(id, { checklist: [] }, 422);
    assert.equal((await patch(id, { checklist: d.checklist })).stage, "due_diligence");
    await expect(409, "approver", "PATCH", path, { stage: "closed" });
    assert.deepEqual((await get(`${path}/committee`)).allowed, ["submit"]);
    await patch(id, { checklist: done.checklist });
    d.results.tests.find((t) => t.id === "D1").status = "FAIL";
    await db.query("update lihtc_deals set results=$1 where id=$2", [d.results, id]);
    assert.ok((await get(`${path}/committee`)).blocks.some((x) => x.includes("Integrity")));
    assert.equal((await get("/committee")).find((x) => x.dealId === id).stage, "due_diligence");
  });
  test("Passed survives checklist reversions and buy box deletion; reactivation requires submission", async () => {
    const d = await create(sample());
    const { id } = d;
    const path = `/deals/${id}`;
    const extra = { id: "local", category: "Other", title: "Local requirement", done: true };
    await db.query("update lihtc_deals set checklist=checklist || $1::jsonb where id=$2", [JSON.stringify([extra]), id]);
    const done = await complete(await get(path));
    assert.deepEqual(done.checklist.at(-1), extra);
    await approve(id);
    const undone = done.checklist.map((x, i) => (i ? x : { ...x, done: false }));
    await patch(id, { checklist: undone });
    await patch(id, { stage: "passed" });
    assert.equal((await patch(id, { checklist: done.checklist })).stage, "passed");
    await expect(409, "approver", "PATCH", path, { stage: "closed" });
    assert.equal((await get(`${path}/committee`)).status, "Passed");
    assert.equal((await patch(id, { stage: "due_diligence" })).stage, "due_diligence");
    assert.deepEqual((await get(`${path}/committee`)).allowed, ["submit"]);
    await approve(id);
    const box = await expect(201, "admin", "POST", "/buy-boxes", {
      name: "Test",
      minDcr: 0,
      maxDeferredFeePct: 100,
      maxTdcPerUnit: 1e9,
      minLpIrrPct: -100,
    });
    await patch(id, { buyBoxId: box.id });
    // A stored legacy Passed stage with no intervening register entry.
    await db.query("update lihtc_deals set stage='passed' where id=$1", [id]);
    await expect(204, "admin", "DELETE", `/buy-boxes/${box.id}`);
    assert.equal(await stageOf(id), "passed");
    await expect(409, "approver", "PATCH", path, { stage: "closed" });
    assert.equal((await patch(id, { stage: "intake" })).stage, "intake");
    assert.deepEqual((await get(`${path}/committee`)).allowed, ["submit"]);
  });
  test("legacy closed workbook can export without weakening new writes", async () => {
    const d = await create(sample());
    await db.query(
      `update lihtc_deals set stage='closed',results=results-'runId',spec=jsonb_set(jsonb_set(spec,'{verdict_override_reason}','"test"'),'{credit,applicable_pct_acq}','null') where id=$1`,
      [d.id],
    );
    const r = await fetch(base + `/deals/${d.id}/workbook`, { headers: { "x-test-user": who.analyst } });
    assert.equal(r.headers.get("X-Workbook-Origin"),"reconstruction");
    assert.equal(r.status, 200);
    assert.equal(
      Buffer.from(await r.arrayBuffer())
        .subarray(0, 2)
        .toString(),
      "PK",
    );
    await expect(422, "analyst", "POST", "/deals", { spec: { verdict_override: "Go", verdict_override_reason: "test" } });
  });
  test("closing serialization conflict returns a refresh message and keeps approval", async () => {
    const d = await complete(await create(sample()));
    await approve(d.id);
    await db.query(`create function conflict_on_close() returns trigger language plpgsql as $$
        begin raise exception 'simulated serialization failure' using errcode='40001'; end; $$;
      create trigger test_close before update on lihtc_deals for each row
      when (new.stage='closed') execute function conflict_on_close()`);
    try {
      const conflict = await expect(409, "approver", "PATCH", `/deals/${d.id}`, { stage: "closed" });
      assert.match(conflict.error, /Refresh/);
      assert.equal(await stageOf(d.id), "ic_approved");
    } finally {
      await db.query("drop trigger test_close on lihtc_deals; drop function conflict_on_close()");
    }
    const legacy = await create({ deal: { deal_name: "Legacy approval" } });
    await db.query(
      `insert into lihtc_signatures (id,firm,deal_id,action,actor,role,note,revision)
      select 'old-approval',owner,id,'approve','prior','approver','signed before diligence','old' from lihtc_deals where id=$1`,
      [legacy.id],
    );
    await db.query("update lihtc_deals set stage='ic_approved' where id=$1", [legacy.id]);
    assert.equal(await stageOf(legacy.id), "due_diligence");
    const c = await get(`/deals/${legacy.id}/committee`);
    assert.deepEqual(c.allowed, ["submit"]);
    assert.equal(c.events[0].note, "signed before diligence");
  });
  test("simultaneous slow saves cannot overwrite each other", async () => {
    const d = await create({ deal: { deal_name: "Before" } });
    const path = `/deals/${d.id}`;
    const requests = ["One", "Two"].map((name) => {
      const spec = sample();
      spec.deal.deal_name = name;
      return call(who.analyst, "PATCH", path, { spec, expectedUpdatedAt: d.updatedAt });
    });
    const results = await Promise.all(requests);
    assert.deepEqual(results.map((x) => x.status).sort(), [200, 409]);
    assert.match(results.find((x) => x.status === 409).body.error, /Refresh/);
    assert.equal((await get(path)).name, results.find((x) => x.status === 200).body.name);
    assert.equal((await call(who.analyst, "PATCH", path, { stage: "passed" })).status, 409);
  });
  test("closing and rerunning both detect vintage changes", async (t) => {
    const now = Date.now(),
      day = 86400000;
    t.mock.timers.enable({ apis: ["Date"], now });
    const spec = sample();
    spec.assumption_vintage.date = new Date(now - 89 * day).toISOString().slice(0, 10);
    const d = await complete(await create(spec));
    const status = (d) => d.results.tests.find((x) => x.id === "F1").status;
    assert.equal(status(d), "PASS");
    await approve(d.id);
    const path = `/deals/${d.id}`;
    t.mock.timers.setTime(now + 3 * day);
    await expect(409, "approver", "PATCH", path, { stage: "closed" });
    assert.equal(status(await get(path)), "WARN");
    assert.equal(await stageOf(d.id), "due_diligence");
    assert.deepEqual((await get(`${path}/committee`)).allowed, ["submit"]);
    await approve(d.id);
    t.mock.timers.setTime(now);
    const rerun = await expect(200, "analyst", "POST", `${path}/underwrite`);
    assert.equal(status(rerun), "PASS");
    assert.equal(rerun.stage, "due_diligence");
    assert.equal((await get(`${path}/committee`)).events.length, 6);
  });
});

test("verified Excel reuse, labels, scope, invalidation and signed bytes", async () => {
  const d = await approvable(),
    path = `/deals/${d.id}`;
  const download = async () => {
    const r = await fetch(base + path + "/workbook", { headers: { "x-test-user": who.analyst } });
    assert.equal(r.status, 200);
    assert.equal(r.headers.get("X-Workbook-Origin"), "verified");
    return Buffer.from(await r.arrayBuffer());
  };
  const first = await download();
  const same = await expect(200, "analyst", "PATCH", path, { spec: d.spec });
  assert.equal(same.results.runId, d.results.runId);
  assert.ok(first.equals(await download()));
  await expect(404, "rival", "GET", path + "/workbook");
  d.spec.deal.analyst = "Revised & checked";
  const edited = await expect(200, "analyst", "PATCH", path, { spec: d.spec });
  assert.notEqual(edited.results.runId, d.results.runId);
  assert.deepEqual(edited.results.headline, d.results.headline);
  const checked = await download();
  execFileSync(
    "python3",
    [
      "-c",
      `import io,sys,openpyxl
wb=openpyxl.load_workbook(io.BytesIO(sys.stdin.buffer.read()),data_only=True)
assert wb['02_Inputs']['C33'].value=='Revised & checked'
assert wb['01_Summary']['A2'].value.endswith('Revised & checked')
assert wb['18_Assumptions_Vintage']['C14'].value=='Revised & checked'`,
    ],
    { input: checked },
  );
  await db.query("update lihtc_workbooks set version='past' where id=$1", [edited.results.runId]);
  const fresh = await expect(200, "analyst", "PATCH", path, { spec: edited.spec });
  assert.notEqual(fresh.results.runId, edited.results.runId);
  const original = await download();
  await approve(d.id);
  const rerun = await expect(200, "analyst", "POST", path + "/underwrite");
  assert.notEqual(rerun.results.runId, fresh.results.runId);
  const latest = await download();
  const closed = await expect(200, "approver", "PATCH", path, { stage: "closed" });
  assert.equal(closed.results.approvedRunId, fresh.results.runId);
  assert.equal(closed.results.runId, rerun.results.runId);
  await db.query("update lihtc_workbooks set version='older' where deal_id=$1", [d.id]);
  assert.ok(original.equals(await download()));
  const closing = await fetch(base + path + "/workbook?version=closing", { headers: { "x-test-user": who.analyst } });
  assert.ok(latest.equals(Buffer.from(await closing.arrayBuffer())));
  await db.query("update lihtc_workbooks set payload='AAAA' where id=$1", [fresh.results.runId]);
  await expect(409, "analyst", "GET", path + "/workbook");
});

test("AI requests honor budgets, deadlines, review sharing and stale writes", async (t) => {
  await setRole("analyst", "analyst");
  const d = await expect(201, "analyst", "POST", "/deals", { templateId: "millrace-9pct-nc" });
  const path = `/deals/${d.id}`,
    review = path + "/analyst";
  const input = {
    documents: [
      { fileName: "om", text: "x".repeat(150000) },
      ...Array.from({ length: 7 }, (_, i) => ({ fileName: String(i), text: "y".repeat(1500) })),
    ],
  };
  const chunk = (content, finish_reason = "stop") => ({ choices: [{ delta: { content }, finish_reason }] });
  const timeout = AbortSignal.timeout;
  t.after(() => {
    delete globalThis.testAI;
    AbortSignal.timeout = timeout;
  });
  AbortSignal.timeout = (ms) => timeout(ms === 45000 ? 500 : ms);
  let calls = 0;
  globalThis.testAI = async (o) => {
    calls++;
    assert.equal(o.stream, true);
    assert.equal(o.model, "gpt-6.1-sol");
    const body = o.messages[1].content;
    assert.ok(body.includes("x".repeat(149500) + "\n"));
    assert.equal(body.split("y".repeat(1500)).length, 8);
    return [chunk('{"spec":{"credit":{"price_per_credit":1}}}')];
  };
  const fs = (await import("node:fs")).default;
  const { syncBuiltinESMExports } = await import("node:module");
  const read = fs.readFileSync;
  const stub = t.mock.method(fs, "readFileSync", (file, ...args) =>
    String(file).endsWith("SKILL.md") ? "## Renamed" : read(file, ...args),
  );

  syncBuiltinESMExports();
  try {
    assert.match((await expect(503, "analyst", "POST", review)).error, /headings/);
    assert.equal(calls, 0);
  } finally {
    stub.mock.restore();
    syncBuiltinESMExports();
  }
  const draft = await expect(200, "analyst", "POST", "/intake", input);
  assert.match(draft.warnings[0], /149,500.*150,000.*500/);
  assert.match(draft.warnings.join(" "), /credit.price_per_credit/);
  for (const [status, pattern, reply] of [
    [422, /token limit/, [chunk("part", "length")]],
    [502, /Empty/, [chunk(" ")]],
    [502, /Malformed/, [chunk("broken", null)]],
    [502, /Malformed/, [chunk(123)]],
    [429, /rate limit/, 429],
    [502, /provider/, 500],
    [503, /model unavailable/, 404],
    [504, /timed out/, null],
  ]) {
    const before = calls;
    globalThis.testAI = async () => {
      calls++;
      if (reply === null) return new Promise(() => {});
      if (typeof reply === "number") throw { status: reply };
      return reply;
    };
    for (const endpoint of ["/intake", review])
      assert.match(
        (await expect(status, "analyst", "POST", endpoint, endpoint === review ? undefined : input)).error,
        pattern,
      );
    assert.equal(calls, before + 2);
  }
  globalThis.testAI = async () => [chunk("{bad")];
  assert.match((await expect(502, "analyst", "POST", "/intake", input)).error, /Malformed/);
  assert.equal((await get(path)).review, null);
  calls = 0;
  globalThis.testAI = async function* () {
    calls++;
    yield chunk("hello", null);
    await new Promise((r) => setTimeout(r, 120));
    yield chunk(" world");
  };
  const [a, b] = await Promise.all([
    expect(200, "analyst", "POST", review),
    fetch(base + review, {
      method: "POST",
      headers: { "x-test-user": who.first, accept: "application/x-ndjson" },
    }).then((r) => r.text()),
  ]);
  assert.equal(calls, 1);
  assert.equal(a.review, "hello world");
  assert.equal(JSON.parse(b.split("\n")[0]).count, 5);
  assert.equal(JSON.parse(b.trim().split("\n").at(-1)).result.updatedAt, a.updatedAt);
  let started;
  const ready = new Promise((r) => (started = r));
  let pending;
  globalThis.testAI = async (_, signal) => {
    calls++;
    pending = signal;
    started();
    return new Promise(() => {});
  };
  const stale = expect(409, "analyst", "POST", review);
  await Promise.race([ready, new Promise((_, reject) => setTimeout(reject, 1500))]);
  await expect(200, "analyst", "PATCH", path, { checklist: a.checklist });
  await stale;
  assert.ok(pending.aborted);
  await db.query("update lihtc_deals set stage='closed' where id=$1", [d.id]);
  await expect(409, "analyst", "POST", review);
  assert.equal(calls, 2);
});

test("reliability: clean inputs and survive an idle DB disconnect", async () => {
  const { pool, cleanSpec } = await import("./.build/app.mjs");
  assert.deepEqual(cleanSpec({ notes: ["  == 1+2", "x".repeat(5000)] }), { notes: ["1+2", "x".repeat(5000)] });
  assert.throws(() => cleanSpec({ notes: Array(501).fill("x") }), /spec.notes/);
  const client = await pool.connect();
  const pid = client.processID;
  client.release();
  assert.ok(pool.listenerCount("error") > 0);
  const lost = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(Error("idle disconnect not detected")), 3000);
    pool.once("error", () => {
      clearTimeout(timer);
      resolve();
    });
  });
  await db.query("select pg_terminate_backend(pid) from pg_stat_activity where pid=$1 and datname=current_database()", [
    pid,
  ]);
  await lost;
  assert.equal((await pool.query("select 1 as ok")).rows[0].ok, 1);
  await get("/deals");
});

test("reliability: share verified email, never expired identity or cached roles", async (t) => {
  const id = account("lookup");
  await setRole("lookup", "analyst");
  let calls = 0,
    fail = false;
  globalThis.identityProbe = async (user) => {
    if (user === id) {
      calls++;
      await new Promise((r) => setTimeout(r, 60));
      if (fail) throw Error("offline");
    }
  };
  t.after(() => delete globalThis.identityProbe);
  const check = async (expected) => {
    const replies = await Promise.all(Array.from({ length: 4 }, () => call(id, "GET", "/deals")));
    assert.ok(replies.every((x) => x.status === expected));
  };
  await check(200);
  assert.equal(calls, 1);
  await setRole("lookup", "removed");
  assert.equal((await call(id, "GET", "/deals")).status, 403);
  await setRole("lookup", "analyst");
  const future = Date.now() + 20000;
  t.mock.method(Date, "now", () => future);
  fail = true;
  await check(503);
  assert.equal(calls, 2);
  fail = false;
  await check(200);
  assert.equal(calls, 3);
});

test("reliability: 100 signed deals use one data query per list and no historic payloads", async (t) => {
  const { pool } = await import("./.build/app.mjs");
  for (const [name, role] of [
    ["scale", "analyst"],
    ["observe", "viewer"],
  ]) {
    who[name] = account(name);
    await db.query(`insert into lihtc_members(id,firm,email,user_id,role) values ($1,'scale',$2,$3,$4)`, [
      name,
      name + "@example.test",
      who[name],
      role,
    ]);
  }
  const seed = await expect(201, "scale", "POST", "/deals", { templateId: "millrace-9pct-nc" });
  const c = await get(`/deals/${seed.id}/committee`, "scale");
  await expect(200, "scale", "POST", `/deals/${seed.id}/committee`, {
    action: "submit",
    revision: c.revision,
    last: "",
    note: "test",
  });
  await db.query(
    `insert into lihtc_deals(id,owner,name,stage,spec,results,checklist,case_index) select 'sample-'||n,owner,name,stage,spec,results,checklist,case_index from lihtc_deals cross join generate_series(1,99)n where id=$1`,
    [seed.id],
  );
  await db.query(
    `insert into lihtc_signatures(id,firm,deal_id,action,actor,role,note,revision,snapshot) select 'event-'||n,firm,'sample-'||n,action,actor,role,note,revision,snapshot from lihtc_signatures cross join generate_series(1,99)n where deal_id=$1`,
    [seed.id],
  );
  const original = pool.query.bind(pool);
  const reads = [];
  t.mock.method(pool, "query", async (...args) => {
    const out = await original(...args);
    const text = args[0].text ?? args[0];
    if (/^select/i.test(text)) reads.push({ text, bytes: Buffer.byteLength(JSON.stringify(out.rows)) });
    return out;
  });
  for (const [path, actor] of [
    ["/deals", "scale"],
    ["/deals", "observe"],
    ["/committee", "scale"],
  ]) {
    reads.length = 0;
    const items = await get(path, actor);
    assert.equal(items.length, 100);
    const bytes = Buffer.byteLength(JSON.stringify(items));
    const data = reads.filter((x) => x.text.includes("lihtc_deals"));
    console.log(
      `${actor} ${path}: ${bytes} response bytes, ${reads.length} SELECTs, ${data[0]?.bytes} serialized data bytes`,
    );
    assert.equal(reads.length, 2);
    assert.equal(data.length, 1);
    assert.ok(data[0].bytes < 140000);
    assert.ok(bytes < 100000);
    assert.ok(!data[0].text.includes("snapshot"));
    assert.ok(items.every((x) => !x.spec && !x.results && !x.review && !x.checklist));
    if (path === "/committee") assert.ok(items.every((x) => x.status === "Awaiting review"));
    else {
      assert.equal(items[0].headline.TDC_TOTAL, seed.results.headline.TDC_TOTAL);
      assert.equal(items[0].headline.LP_IRR, actor === "scale" ? seed.results.headline.LP_IRR : undefined);
    }
  }
  const p = await get("/portfolio", "scale");
  assert.equal(p.dealsCounted, 100);
  assert.deepEqual(await get("/portfolio", "scale"), p);
  await db.query(`update lihtc_deals set stage='passed' where id='sample-2'`);
  assert.equal((await get("/portfolio", "scale")).dealsCounted, 99);
  assert.equal((await get("/portfolio", "rival")).dealsCounted, 0);
});

test('demo picker creates independent, editable and verified cases with real verdicts',async()=>{
 const choices=(await get('/templates')).filter(x=>x.id.startsWith('demo-'));
 assert.equal(choices.length,4);
 const verdicts=new Set();
 for(const choice of choices){
   const deal=await expect(201,'analyst','POST','/deals',{templateId:choice.id});
   const saved=await get('/deals/'+deal.id);
   assert.equal(saved.name,choice.name);
   assert.equal(saved.spec.deal.total_units,choice.units);
   assert.equal(saved.spec.verdict_override,undefined);
   assert.equal(saved.results.qc.status,'PASS');
   assert.equal(saved.stage,'intake');
   assert.ok(saved.results.runId);
   assert.ok(saved.checklist.every(item=>!item.done));
   console.log(choice.id,saved.results.headline.MODEL_VERDICT,saved.results.headline.TDC_TOTAL,saved.results.headline.DCR_MIN);
   verdicts.add(saved.results.headline.MODEL_VERDICT);
   await expect(200,'analyst','PATCH','/deals/'+deal.id,{stage:'screening'});
 }
 assert.deepEqual(verdicts,new Set(['Go','Conditional','No-Go']));
});

test("Demo Mode starts once, keeps edits and isolates both portfolios, roles and firms", async () => {
  await setRole("analyst", "analyst");
  const start = "/demo/start",
    root = "/demo/api",
    deals = root + "/deals";
  await expect(401, null, "POST", start);
  await expect(403, "stranger", "POST", start);
  await expect(403, "analyst", "POST", start, {}, { "sec-fetch-site": "cross-site" });
  const live = await get("/deals");
  const livePortfolio = await get("/portfolio");
  const reg = await get("/committee");
  const team = await members();
  await Promise.all(["analyst", "admin"].map((actor) => expect(200, actor, "POST", start)));
  const samples = await get(deals);
  assert.equal(samples.length, 4);
  assert.equal(
    samples.reduce((sum, d) => sum + d.units, 0),
    196,
  );
  assert.equal((await get(root + "/portfolio")).dealsCounted, 4);
  assert.deepEqual(await get(deals, "rival"), []);
  assert.equal((await get(deals, "viewer")).length, 4);
  await expect(403, "viewer", "POST", deals, { name: "not allowed" });
  await expect(404, "admin", "POST", root + "/team", { email: "new@example.test", role: "admin" });
  assert.deepEqual(await members(), team);
  const candidate = samples.find((d) => d.headline.MODEL_VERDICT === "Go");
  const path = deals + "/" + candidate.id;
  const realPath = "/deals/" + candidate.id;
  await expect(404, "analyst", "GET", realPath);
  await expect(404, "admin", "DELETE", deals + "/" + live[0].id);
  await expect(404, "analyst", "GET", deals + "/" + live[0].id + "/workbook");
  await expect(404, "analyst", "GET", realPath + "/workbook");
  await expect(200, "analyst", "GET", path + "/workbook");
  await expect(404, "rival", "GET", path);
  const deal = await get(path);
  await expect(200, "analyst", "PATCH", path, { checklist: deal.checklist.map((x) => ({ ...x, done: true })) });
  for (const [actor, action] of [
    ["analyst", "submit"],
    ["reviewer", "review"],
    ["approver", "approve"],
  ]) {
    const c = await get(path + "/committee", actor);
    await expect(200, actor, "POST", path + "/committee", {
      revision: c.revision,
      last: c.events[0]?.id ?? "",
      action,
      note: "Practice decision",
    });
  }
  await expect(200, "analyst", "POST", start);
  assert.equal((await get(path)).stage, "ic_approved");
  assert.equal((await get(deals)).length, 4);
  assert.equal((await get(root + "/committee")).length, 1);
  assert.deepEqual(await get("/deals"), live);
  assert.deepEqual(await get("/portfolio"), livePortfolio);
  assert.deepEqual(await get("/committee"), reg);
});
