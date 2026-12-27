import { spawn, type ChildProcess } from "node:child_process";
import { mkdtemp, rm, writeFile, readFile } from "node:fs/promises";
import { rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { performance } from "node:perf_hooks";

export class ModelError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
const busy = () => new ModelError(503, "Underwriting is busy. Retry shortly.");
const timeout = () => new ModelError(504, "Excel recalculation timed out. Retry or contact support.");
const unavailable = () => new ModelError(503, "Python or a required spreadsheet library is unavailable. Contact support.");
const groups = new Set<number>();
function kill(pid?: number) {
  if (!pid || !groups.delete(pid)) return;
  try {
    process.kill(-pid, "SIGKILL");
  } catch (e: any) {
    if (e.code !== "ESRCH") throw e;
  }
}
const homes = new Set<string>();
function shutdown() {
  for (const pid of groups) kill(pid);
  for (const dir of homes) {
    try {
      rmSync(dir, { recursive: true, force: true });
    } catch {
      /* process exit */
    }
  }
}
process.once("exit", shutdown);
for (const sig of ["SIGTERM", "SIGINT"] as const)
  process.once(sig, () => {
    shutdown();
    process.exit(0);
  });

type Slot = { active: boolean; home?: string; firm?: string; warm?: ChildProcess; timer?: NodeJS.Timeout; uses: number };
type Ticket = { take: (s: Slot) => void; download: boolean };
const env = (home: string, profile: string) => ({
  HOME: home,
  PATH: process.env.PATH,
  PYTHONPATH: process.env.PYTHONPATH,
  PYTHONUSERBASE: process.env.PYTHONUSERBASE,
  LANG: "C.UTF-8",
  LIHTC_PROFILE: pathToFileURL(profile).href,
});
async function reset(slot: Slot) {
  clearTimeout(slot.timer);
  kill(slot.warm?.pid);
  slot.warm = undefined;
  const home = slot.home;
  slot.home = undefined;
  slot.uses = 0;
  if (home) {
    await rm(home, { recursive: true, force: true, maxRetries: 2 });
    homes.delete(home);
  }
}
function track(child: ChildProcess) {
  if (child.pid) groups.add(child.pid);
  child.once("exit", () => kill(child.pid));
}
// Both the CLI client and the persistent Calc server own process groups. A timeout
// resets both; killing just the Python parent would leak its LibreOffice children.
function execute(script: string, args: string[], home: string, profile: string, deadline: number) {
  return new Promise<string>((resolve, reject) => {
    if (performance.now() >= deadline) return reject(timeout());
    const child = spawn("python3", [script, ...args], {
      env: env(home, profile),
      detached: true,
      stdio: ["ignore", "pipe", "ignore"],
    });
    track(child);
    let stdout = "",
      expired = false;
    const timer = setTimeout(() => {
      expired = true;
      kill(child.pid);
    }, deadline - performance.now());
    child.stdout.setEncoding("utf8").on("data", (chunk: string) => {
      stdout += chunk;
      if (stdout.length > 20 * 1024 * 1024) kill(child.pid);
    });
    child.once("error", () => {
      clearTimeout(timer);
      reject(unavailable());
    });
    child.once("close", (code) => {
      clearTimeout(timer);
      if (expired) return reject(timeout());
      if (code === 69) return reject(new ModelError(503, "LibreOffice is not installed. Contact support."));
      if (code === 68) return reject(unavailable());
      if (code !== 0)
        return reject(new ModelError(502, "Excel recalculation or verification failed. Retry or contact support."));
      resolve(stdout);
    });
  });
}
export class ModelPool {
  private slots: Slot[] = [
    { active: false, uses: 0 },
    { active: false, uses: 0 },
  ];
  private queue: Ticket[] = [];
  constructor(
    private script: string,
    private limit = 35000,
    private maxWait = 12000,
    private maxQueue = 6,
  ) {}
  private acquire(download: boolean, firm: string) {
    const slot = this.slots.find((s) => !s.active && s.firm === firm) ?? this.slots.find((s) => !s.active);
    if (slot) {
      slot.active = true;
      clearTimeout(slot.timer);
      return Promise.resolve(slot);
    }
    if (this.queue.length >= this.maxQueue) throw busy();
    return new Promise<Slot>((resolve, reject) => {
      const ticket: Ticket = {
        download,
        take: (s) => {
          clearTimeout(timer);
          resolve(s);
        },
      };
      const timer = setTimeout(
        () => {
          this.queue.splice(this.queue.indexOf(ticket), 1);
          reject(busy());
        },
        Math.min(this.maxWait, this.limit),
      );
      this.queue.push(ticket);
    });
  }
  async run(firm: string, spec: unknown, download = false, labels?: Buffer) {
    const deadline = performance.now() + this.limit;
    const slot = await this.acquire(download, firm);
    let dir: string | undefined;
    try {
      if (slot.firm !== firm || slot.uses >= 6 || slot.warm?.exitCode != null || slot.warm?.signalCode) await reset(slot);
      slot.home ??= await mkdtemp(path.join(tmpdir(), "calc-"));
      homes.add(slot.home);
      slot.firm = firm;
      slot.uses++;
      const home = slot.home,
        profile = path.join(home, "profile");
      dir = await mkdtemp(path.join(home, "job-"));
      const input = path.join(dir, "input.json"),
        out = path.join(dir, "model.xlsx"),
        prior = path.join(dir, "prior.xlsx");
      await writeFile(input, JSON.stringify(spec));
      if (labels) await writeFile(prior, labels);
      else if (!slot.warm) {
        const server = spawn("python3", [this.script, "--warm"], {
          env: env(home, profile),
          detached: true,
          stdio: "ignore",
        });
        slot.warm = server;
        track(server);
        server.once("error", () => {
          if (slot.warm === server) slot.warm = undefined;
        });
        server.unref();
      }
      let stdout: string;
      try {
        stdout = await execute(
          this.script,
          labels ? [input, out, prior] : [input, out],
          home,
          profile,
          Math.min(deadline, performance.now() + 14000),
        );
      } catch (e) {
        if (!(e instanceof ModelError) || !(e.status === 502 || (e.status === 504 && deadline - performance.now() > 6000)))
          throw e;
        // Failed warm conversion or unrecognized label layout: isolate a cold build.
        kill(slot.warm?.pid);
        slot.warm = undefined;
        slot.uses = 6;
        stdout = await execute(this.script, [input, out], dir, path.join(dir, "cold"), deadline);
      }
      const { ok, errors, ...results } = JSON.parse(stdout.trim().split("\n").pop()!);
      if (!ok) throw new ModelError(422, errors.join(" "));
      if (!results.headline?.VERDICT || typeof results.headline.TDC_TOTAL !== "number")
        throw new ModelError(502, "Excel returned incomplete calculations. Retry or contact support.");
      return { results: results as Record<string, any>, workbook: await readFile(out) };
    } catch (e) {
      await reset(slot);
      if (e instanceof ModelError) throw e;
      throw new ModelError(502, "Unable to read the verified Excel model. Retry or contact support.");
    } finally {
      try {
        if (dir) await rm(dir, { recursive: true, force: true, maxRetries: 2 });
      } finally {
        const next = this.queue.findIndex((q) => !q.download);
        const ticket = this.queue.splice(Math.max(0, next), 1)[0];
        if (ticket) ticket.take(slot);
        else {
          slot.active = false;
          slot.timer = setTimeout(() => void reset(slot).catch(() => {}), 30000);
          slot.timer.unref();
        }
      }
    }
  }
}
