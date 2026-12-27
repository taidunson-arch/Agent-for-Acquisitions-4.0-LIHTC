import { drizzle } from "drizzle-orm/node-postgres";
import pg from "pg";
import * as schema from "./schema";

const { Pool } = pg;

if (!process.env.DATABASE_URL) {
  throw new Error(
    "DATABASE_URL must be set. Did you forget to provision a database?",
  );
}

export const pool = new Pool({ connectionString: process.env.DATABASE_URL });
// pg discards a broken idle socket. Without this listener the error kills the process.
pool.on("error", (error: NodeJS.ErrnoException) => {
  console.error("Idle database connection lost; pool will reconnect on demand",error.code ?? "unknown");
});
export const db = drizzle(pool, { schema });

export * from "./schema";
