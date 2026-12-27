import { demos, demoSpec } from "./demos";
import { hasExpenses } from "./validation";
import { readFileSync } from "node:fs";
import path from "node:path";
import { LIHTC_DIR } from "./engine";

type Obj = Record<string, any>;

const TEMPLATES = [
  ["cedar-4pct-nc", "assets/example_deal.json"],
  ["millrace-9pct-nc", "assets/test_specs/millrace_commons_9pct.json"],
  ["riverside-4pct-rehab", "assets/test_specs/riverside_gardens_acqrehab.json"],
  ["alder-upstream-debt", "assets/test_specs/alder_grove_upstream.json"],
] as const;

export function templateSpec(id: string): Obj | undefined {
  const demo = demos.find(d => d.id === id);
  const found = TEMPLATES.find((t) => t[0] === (demo?.base ?? id));
  if (!found) return undefined;
  const spec = JSON.parse(readFileSync(path.join(LIHTC_DIR, found[1]), "utf8"));
  return demo ? demoSpec(demo, spec) : spec;
}

export function templates() {
  return [...demos.map(d => d.id), ...TEMPLATES.map(([id]) => id)].map((id) => {
    const { deal } = templateSpec(id)!;
    return { id, name: deal.deal_name, dealType: deal.deal_type, units: deal.total_units };
  });
}

export function blankSpec(name: string): Obj {
  return {
    deal: { deal_name: name, sponsor: "", address: "", deal_state: "", deal_type: "4_pct_bond_NC", total_units: 0, setaside_election: "40_60", obbba_status: "post_obbba", qct_dda: false },
    unit_mix: [],
    budget: [],
    credit: {},
    bond: {},
    construction: {},
    operations: { opex: {} },
    debt: { perm: { sizing_mode: "constrained", amort_years: 35, dcr_required: 1.15 }, soft_sources: [] },
    notes: [],
  };
}

/** Inputs the skill says must come from the user; the model is not run without them. */
export function missingInputs(spec: Obj): string[] {
  const missing: string[] = [];
  const need = (ok: unknown, label: string) => {
    if (!ok) missing.push(label);
  };
  const positive = (v: unknown) => typeof v === "number" && Number.isFinite(v) && v > 0;
  const mix: Obj[] = Array.isArray(spec.unit_mix) ? spec.unit_mix : [];
  const budget: Obj[] = Array.isArray(spec.budget) ? spec.budget : [];
  need(spec.deal?.deal_type, "Deal type");
  need(spec.deal?.pis_year, "Placed-in-service year");
  need(spec.assumption_vintage?.qap_year, "QAP year");
  need(spec.assumption_vintage?.date, "Assumptions date");
  need(spec.assumption_vintage?.ami_effective_date, "Rent limits effective date");
  need(spec.assumption_vintage?.ua_effective_date, "Utility allowance effective date");
  budget.forEach((row,i) => need(row?.amount != null, `budget[${i}].amount`));
  if (Array.isArray(spec.debt?.soft_sources)) spec.debt.soft_sources.forEach((row: Obj,i: number) => need(row?.amount != null, `debt.soft_sources[${i}].amount`));
  need(positive(spec.deal?.total_units), "Total units");
  need(mix.length && mix.every((u) => positive(u?.units) && positive(u?.sf) && positive(u?.gross_rent)), "Unit mix with units, square feet and rent on every row");
  need(mix.length <= 20, "Unit mix of 20 rows or fewer");
  need(budget.some((b) => positive(b?.amount)), "Development budget");
  need(budget.some((b) => b?.category === "developer_fee"), "A developer fee line in the budget");
  need(positive(spec.debt?.perm?.rate), "Permanent loan rate");
  need(positive(spec.debt?.perm?.term_years), "Permanent loan term");
  need(spec.debt?.perm?.sizing_mode !== "upstream" || positive(spec.debt?.perm?.loan_amount), "Permanent loan amount");
  need((spec.debt?.soft_sources?.length ?? 0) <= 4, "Four or fewer soft sources");
  need(positive(spec.credit?.credit_pricing), "Credit pricing");
  need(hasExpenses(spec), "Operating expenses");
  need(positive(spec.operations?.replacement_reserve_per_unit), "Replacement reserve per unit");
  if (String(spec.deal?.deal_type).startsWith("4_")) need(positive(spec.bond?.proceeds ?? spec.debt?.bond_proceeds), "Tax-exempt bond proceeds");
  return missing;
}
