import { test } from "node:test";
import assert from "node:assert/strict";
import { build } from "esbuild";
import { mkdtemp, writeFile, readFile, rm, symlink } from "node:fs/promises";
import { execFileSync } from "node:child_process";
import { tmpdir } from "node:os";
import path from "node:path";
import { setTimeout as delay } from "node:timers/promises";
const { outputFiles } = await build({ entryPoints: ["src/lib/worker.ts"], platform: "node", format: "esm", write: false });
const { ModelPool } = await import("data:text/javascript;base64," + Buffer.from(outputFiles[0].contents).toString("base64"));
const sample = JSON.parse(await readFile("lihtc/assets/test_specs/millrace_commons_9pct.json"));

test("missing LibreOffice, hung process trees, overload and bounded queue wait", async () => {
  const dir = await mkdtemp(path.join(tmpdir(), "sim-"));
  const old = process.env.PATH;
  try {
    await symlink(execFileSync("which", ["python3"], { encoding: "utf8" }).trim(), dir + "/python3");
    process.env.PATH = dir;
    const script = path.resolve("lihtc/engine.py");
    await assert.rejects(
      new ModelPool(script, 10000).run("firm", sample),
      (e) => e.status === 503 && /LibreOffice/.test(e.message),
    );
    await writeFile(
      dir + "/soffice",
      `#!/bin/sh
  echo $$ >> '${dir}/pids'
  exec '${dir}/python3' -c 'import time;time.sleep(60)'`,
      { mode: 0o700 },
    );
    const pool = new ModelPool(script, 2500, 500, 1);
    const jobs = [1, 2].map(() => assert.rejects(pool.run("firm", sample), (e) => e.status === 504));
    const waiting = assert.rejects(pool.run("firm", sample), (e) => e.status === 503);
    await assert.rejects(pool.run("firm", sample), (e) => e.status === 503);
    await waiting;
    await Promise.all(jobs);
    await delay(150);
    const pids = (await readFile(dir + "/pids", "utf8")).trim().split("\n");
    assert.ok(pids.length >= 2);
    for (const pid of pids) assert.throws(() => process.kill(Number(pid), 0), { code: "ESRCH" });
  } finally {
    process.env.PATH = old;
    await rm(dir, { recursive: true, force: true });
  }
});

test("queued interactive work precedes downloads, workers reset between firms", async () => {
  const dir = await mkdtemp(path.join(tmpdir(), "sim-"));
  const script = dir + "/fake.py";
  try {
    await writeFile(
      script,
      `import time,sys,json,os
if sys.argv[1]=='--warm':time.sleep(20);sys.exit()
data=json.load(open(sys.argv[1]))
time.sleep(data['delay'])
open(sys.argv[2],'w').write(os.environ['LIHTC_PROFILE'])
print(json.dumps(dict(ok=True,headline=dict(VERDICT='Go',TDC_TOTAL=100))))`,
    );
    const pool = new ModelPool(script);
    const order = [];
    const job = async (id, seconds, download = false, firm = "A") => {
      const result = await pool.run(firm, { delay: seconds }, download);
      order.push(id);
      return result.workbook.toString();
    };
    const profiles = await Promise.all([job(1, 0.2), job(2, 1), job(3, 0, true), job(4, 0)]);
    assert.ok(order.indexOf(4) < order.indexOf(3));
    assert.notEqual(profiles[0], profiles[1]);
    assert.equal(profiles[0], profiles[3]);
    const next = await job(5, 0, false, "B");
    assert.ok(!profiles.includes(next));
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('a failed warm conversion falls back to an isolated cold profile and restarts', async () => {
  const dir=await mkdtemp(path.join(tmpdir(),'sim-'));
  try {
    const script=dir+'/retry.py';
    await writeFile(script,`import sys,os,json,time
if sys.argv[1]=='--warm': time.sleep(60);sys.exit()
profile=os.environ['LIHTC_PROFILE']
if profile.endswith('/profile'):sys.exit(70)
open(sys.argv[2],'w').write(profile)
print(json.dumps(dict(ok=True,headline=dict(VERDICT='Go',TDC_TOTAL=1))))`);
    const pool=new ModelPool(script);
    const a=await pool.run('a',{}),b=await pool.run('a',{});
    assert.match(a.workbook.toString(),/\/cold$/);
    assert.notEqual(a.workbook.toString().split('/job-')[0],b.workbook.toString().split('/job-')[0]);
  }finally{await rm(dir,{recursive:true,force:true})}
});
