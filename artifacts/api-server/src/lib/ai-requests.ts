import type { Request, Response } from "express";
import { db, dealsTable, type DealRow } from "@workspace/db";
import { and, eq, ne, sql } from "drizzle-orm";
import { reviewDeal, type Progress } from "./ai";
import { nextVersion } from "./committee";
import { ModelError } from "./worker";
import { SpecError } from "./engine";

// Keep ordinary JSON for existing clients. Stream counts only, never draft figures or prose.
export async function respond(
  req: Request,
  res: Response,
  work: (signal: AbortSignal, progress: Progress) => Promise<unknown>,
) {
  const stream = req.get("accept") === "application/x-ndjson";
  const controller = new AbortController();
  const cancel = () =>
    controller.abort(new ModelError(499, "Request cancelled."));
  if (res.destroyed) return;
  res.once("close", cancel);
  let last = 0;
  try {
    const result = await work(controller.signal, (count) => {
      if (!stream || res.destroyed || (last && Date.now() - last < 200)) return;
      last = Date.now();
      if (!res.headersSent)
        res.set({
          "Content-Type": "application/x-ndjson",
          "X-Accel-Buffering": "no",
        });
      res.write(JSON.stringify({ count }) + "\n");
    });
    if (!res.destroyed) {
      if (res.headersSent) res.end(JSON.stringify({ result }) + "\n");
      else res.json(result);
    }
  } catch (e) {
    if (res.destroyed) return;
    if (!res.headersSent) throw e;
    const error =
      e instanceof ModelError || e instanceof SpecError
        ? e.message
        : "Could not finish. Refresh and try again.";
    res.end(JSON.stringify({ error }) + "\n");
  } finally {
    res.off("close", cancel);
  }
}
const jobs = new Map<
  string,
  {
    controller: AbortController;
    listeners: Set<Progress>;
    latest: () => number;
    promise: Promise<DealRow>;
  }
>();
const key = (deal: DealRow) =>
  JSON.stringify([deal.firm, deal.id, +deal.updatedAt]);
const changed = () =>
  new ModelError(
    409,
    "The deal changed. Refresh before requesting another review.",
  );
export function obsolete(deal: DealRow) {
  jobs.get(key(deal))?.controller.abort(changed());
}
export async function sharedReview(
  deal: DealRow,
  signal: AbortSignal,
  progress: Progress,
) {
  const id = key(deal);
  let job = jobs.get(id);
  if (!job || job.controller.signal.aborted) {
    const controller = new AbortController(),
      listeners = new Set<Progress>();
    let countSoFar = 0;
    const compute = async () => {
      const review = await reviewDeal(
        deal.spec,
        deal.results!,
        controller.signal,
        (count) => {
          countSoFar = count;
          listeners.forEach((fn) => fn(count));
        },
      );
      controller.signal.throwIfAborted();
      // One compare-and-set for every subscriber, including legacy sub-millisecond timestamps.
      const [row] = await db
        .update(dealsTable)
        .set({ review, updatedAt: nextVersion(deal) })
        .where(
          and(
            eq(dealsTable.firm, deal.firm),
            eq(dealsTable.id, deal.id),
            ne(dealsTable.stage, "closed"),
            sql`date_trunc('milliseconds', ${dealsTable.updatedAt}) = ${dealsTable.updatedAt.mapToDriverValue(deal.updatedAt)}`,
          ),
        )
        .returning();
      if (!row) throw changed();
      return row;
    };
    job = {
      controller,
      listeners,
      latest: () => countSoFar,
      promise: compute().finally(() => {
        if (jobs.get(id)?.controller === controller) jobs.delete(id);
      }),
    };
    jobs.set(id, job);
  }
  job.listeners.add(progress);
  if (job.latest()) progress(job.latest());
  const leave = () => {
    job.listeners.delete(progress);
    if (!job.listeners.size) job.controller.abort(signal.reason);
  };
  signal.addEventListener("abort", leave, { once: true });
  try {
    return await job.promise;
  } finally {
    signal.removeEventListener("abort", leave);
    job.listeners.delete(progress);
  }
}
