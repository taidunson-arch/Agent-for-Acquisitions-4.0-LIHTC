// Operator shell only: node artifacts/api-server/assign-member.mjs <email> <role> [firm]
// Uses DATABASE_URL, so it applies to whichever database that points to.
import { randomUUID } from "node:crypto";
import { createRequire } from "node:module";

const pg = createRequire(new URL("../../lib/db/package.json", import.meta.url))("pg");
const [email, role, firm = "primary"] = process.argv.slice(2);
if (firm.startsWith("__lihtc_demo__:")) throw Error("Reserved portfolio name.");
if (!email?.includes("@") || !["viewer", "analyst", "reviewer", "approver", "admin", "removed"].includes(role))
  throw Error("Usage: <email> <viewer|analyst|reviewer|approver|admin|removed> [firm]");

const client = new pg.Client({ connectionString: process.env.DATABASE_URL });
await client.connect();
try {
  const { rowCount } = await client.query(
    `insert into lihtc_members (id, firm, email, role) values ($1,$2,$3,$4)
     on conflict (email) do update set role = excluded.role, updated_at = now() where lihtc_members.firm = excluded.firm`,
    [randomUUID(), firm, email.toLowerCase(), role],
  );
  console.log(rowCount ? "Saved. It takes effect when that email signs in." : "Not saved: that email belongs to another firm.");
} finally {
  await client.end();
}
