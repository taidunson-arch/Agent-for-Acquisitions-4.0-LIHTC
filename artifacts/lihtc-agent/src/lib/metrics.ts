import { mult, num, pct, usd } from "./fmt";

export const METRICS: [string, string, (v: unknown) => string][] = [
  ["FAIL tests", "FAIL_COUNT", num],
  ["WARN tests", "WARN_COUNT", num],
  ["Total development cost", "TDC_TOTAL", usd],
  ["TDC per unit", "TDC_PER_UNIT", usd],
  ["Eligible basis", "ELIGIBLE_BASIS", usd],
  ["Applicable fraction", "APPLICABLE_FRACTION", pct],
  ["Qualified basis", "QUALIFIED_BASIS", usd],
  ["Annual federal credit", "ANNUAL_CREDIT", usd],
  ["Tax credit equity", "TOTAL_TC_EQUITY", usd],
  ["Permanent loan", "PERM_LOAN", usd],
  ["Deferred developer fee", "DEFERRED_DEV_FEE", usd],
  ["Deferred share of fee", "DDF_PCT_OF_FEE", pct],
  ["Stabilized NOI", "NOI", usd],
  ["Year-1 DCR", "DCR_Y1", mult],
  ["Minimum DCR (15 yrs)", "DCR_MIN", mult],
  ["Expense ratio", "EXP_RATIO_STAB", pct],
  ["LP IRR", "LP_IRR", pct],
  ["Bond test", "BOND_TEST_PCT", pct],
];
