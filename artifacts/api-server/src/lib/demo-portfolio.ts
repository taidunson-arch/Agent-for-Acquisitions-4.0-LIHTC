import { db, demoPortfoliosTable as portfolios } from "@workspace/db";
import { eq } from "drizzle-orm";
import { insertNew, prepareNew } from "./create-deal";
import { demos } from "./demos";
import { templateSpec } from "./spec";
import { ModelError } from "./worker";

const pending = new Map<string, Promise<void>>();
export function initializeDemo(firm: string) {
  const existing = pending.get(firm);
  if (existing) return existing;
  const operation = seed(firm).finally(() => pending.delete(firm));
  pending.set(firm, operation);
  return operation;
}

async function seed(firm: string) {
  const [ready] = await db.select().from(portfolios).where(eq(portfolios.firm, firm));
  if (ready) return;
  // Use normal underwriting outside the transaction. Take one worker at a time
  // so other requests can still underwrite while the demo loads.
  const batch: Awaited<ReturnType<typeof prepareNew>>[] = [];
  for (const demo of demos) {
    const item = await prepareNew(templateSpec(demo.id)!, firm);
    if (!item.run) throw new ModelError(503, `Could not verify ${demo.name}. Retry preparing the demo.`);
    batch.push(item);
  }
  await db.transaction(async (tx) => {
    // The unique marker also protects simultaneous starts on different servers.
    const [claim] = await tx.insert(portfolios).values({ firm }).onConflictDoNothing().returning();
    if (!claim) return;
    for (const item of batch) await insertNew(tx, item);
  });
}
