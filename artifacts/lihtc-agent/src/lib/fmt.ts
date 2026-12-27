const ok = (n: unknown): n is number => typeof n === "number" && Number.isFinite(n);
export const usd = (n: unknown, compact = false) => {
  if (!ok(n)) return "—";
  if (compact && Math.abs(n) >= 1e6) return `$${(n / 1e6).toFixed(2)}M`;
  return n.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
};
/** The workbook stores percentages as fractions. */
export const pct = (n: unknown, d = 1) => (ok(n) ? `${(n * 100).toFixed(d)}%` : "—");
export const mult = (n: unknown) => (ok(n) ? `${n.toFixed(2)}x` : "—");
export const num = (n: unknown, d = 0) => (ok(n) ? n.toLocaleString("en-US", { maximumFractionDigits: d }) : "—");
export const STAGES = ["intake", "screening", "underwriting", "loi", "due_diligence", "ic_approved", "closed", "passed"] as const;
export const STAGE_LABEL: Record<string, string> = {
  intake: "Intake", screening: "Screening", underwriting: "Underwriting", loi: "LOI",
  due_diligence: "Due Diligence", ic_approved: "IC Approved", closed: "Closed", passed: "Passed",
};
export const TYPE_LABEL: Record<string, string> = {
  "9_pct_NC": "9% New construction", "9_pct_acq_rehab": "9% Acq / rehab",
  "4_pct_bond_NC": "4% Bond new construction", "4_pct_bond_acq_rehab": "4% Bond acq / rehab",
};
export const OPTION_LABEL: Record<string, string> = {
  ...TYPE_LABEL,
  "40_60": "40 at 60", "20_50": "20 at 50", average_income: "Average income",
  post_obbba: "Post-OBBBA", pre_obbba: "Pre-OBBBA", n_a: "Not applicable",
  lihtc: "LIHTC", pbv_hap: "PBV / HAP", market: "Market",
};
export const verdictTone = (v: string) => (v === "Go" || v === "PASS" ? "gain" : v === "Conditional" || v === "WARN" ? "warn" : "signal");
export const errorText = (e: unknown) =>
  (e as { data?: { error?: string } })?.data?.error ?? "Something went wrong. Nothing was changed.";
