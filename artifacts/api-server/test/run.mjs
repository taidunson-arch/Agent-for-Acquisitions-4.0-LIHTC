// pnpm --filter @workspace/api-server run test:access
// Runs the real API and model against a throwaway database, which is dropped afterwards.
// Sign-in and AI calls are replaced with local stand-ins, so no accounts or running server are needed.
import { spawnSync } from "node:child_process";
import { createHash, randomBytes } from "node:crypto";
import { rm } from "node:fs/promises";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const pg = createRequire(here("../../../lib/db/package.json"))("pg");
if (!process.env.DATABASE_URL) throw Error("DATABASE_URL is required to create the throwaway database.");

const name = `lihtc_test_${randomBytes(6).toString("hex")}`;
const url = new URL(process.env.DATABASE_URL);
url.pathname = "/" + name;

async function admin(sql) {
  const client = new pg.Client({ connectionString: process.env.DATABASE_URL });
  await client.connect();
  try {
    await client.query(sql);
  } finally {
    await client.end();
  }
}

const env = {
  ...process.env,
  DATABASE_URL: url.href,
  NODE_ENV: "production",
  LOG_LEVEL: "silent",
  ACQ_FIRST_ADMIN_EMAIL_SHA256: createHash("sha256").update("first@example.test").digest("hex"),
};
function step(command, args, options = {}) {
  const r = spawnSync(command, args, { env, stdio: "inherit", cwd: here(".."), ...options });
  if (r.status !== 0) throw Error(`${command} ${args.join(" ")} failed`);
}

let created = false;
// Ctrl-C reaches the child too; ignoring it here lets the cleanup below run.
process.on("SIGINT", () => {});
process.on("SIGTERM", () => {});
try {
  await admin(`create database ${name}`);
  created = true;
  step("pnpm", ["--filter", "@workspace/db", "run", "push"], { stdio: ["ignore", "ignore", "inherit"] });
  await build({
    stdin: { contents: `export { default } from "./src/app.ts"; export {pool} from "@workspace/db"; export {cleanSpec} from "./src/lib/engine.ts";`, resolveDir:here(".."), loader:"ts" },
    outfile: here(".build/app.mjs"),
    platform: "node",
    format: "esm",
    bundle: true,
    logLevel: "warning",
    external: ["pg-native"],
    alias: { openai: here("openai-stub.mjs"), "@clerk/express": here("clerk-stub.mjs") },
    banner: { js: "import { createRequire as __cr } from 'node:module'; globalThis.require = __cr(import.meta.url);" },
  });
  step("node", ["--test", "--test-reporter=spec", ...process.argv.slice(2), "test/access.test.mjs"]);
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
} finally {
  await rm(here(".build"), { recursive: true, force: true });
  if (created) await admin(`drop database ${name} with (force)`);
}
