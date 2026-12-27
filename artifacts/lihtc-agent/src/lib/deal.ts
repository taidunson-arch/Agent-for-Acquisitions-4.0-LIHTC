import type { BuyBox, Deal, DealSummary } from "@workspace/api-client-react";

export type Any = Record<string, any>;
export const head = (d: Deal | DealSummary): Any => ("spec" in d ? (d.results as Any | null)?.headline : d.headline) ?? {};

/** Buy box screens sit alongside the model verdict and never change it. */
export function fit(d: Deal, box?: BuyBox) {
  if (!box || !d.results) return [];
  const h = head(d);
  return [
    { label: `Minimum DCR ≥ ${box.minDcr.toFixed(2)}x`, ok: h.DCR_MIN >= box.minDcr },
    { label: `Deferred fee ≤ ${box.maxDeferredFeePct}% of fee`, ok: h.DDF_PCT_OF_FEE * 100 <= box.maxDeferredFeePct },
    { label: `TDC per unit ≤ $${box.maxTdcPerUnit.toLocaleString()}`, ok: h.TDC_PER_UNIT <= box.maxTdcPerUnit },
    { label: `LP IRR ≥ ${box.minLpIrrPct}%`, ok: h.LP_IRR * 100 >= box.minLpIrrPct },
  ];
}
