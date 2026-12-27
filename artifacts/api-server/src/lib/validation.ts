import { cleanSpec, SpecError } from "./engine";

type Shape = string | [Shape, number, number?] | { [key: string]: Shape };
const fields = (keys: string, type = "number"): Record<string, string> =>
  Object.fromEntries(keys.split(" ").map((k) => [k, type]));
const text = (keys: string) => fields(keys, "text");
const ints = (keys: string) => fields(keys, "integer");
const opex = fields(
  "taxes insurance utilities repairs_maintenance payroll admin marketing other",
);
const scenario = {
  ...fields(
    "probability tdc_overrun_pct pricing_delta perm_rate_delta_bps rent_growth_delta opex_growth_delta vacancy_delta exit_cap_delta_bps",
  ),
  narrative: "text",
};
const steps: Shape = ["number", 5, 5];
const band: Shape = ["number", 2, 2];

// Optional inputs and table capacities mirror the workbook, not just the examples.
const shape: Shape = {
  deal: {
    ...text("deal_name sponsor address deal_state analyst"),
    ...ints("total_units lihtc_units"),
    pis_month: "month",
    pis_year: "year",
    build_date: "date",
    qct_dda: "flag",
    state_safe_harbor_floor: "number",
    deal_type: "9_pct_NC|9_pct_acq_rehab|4_pct_bond_NC|4_pct_bond_acq_rehab",
    setaside_election: "40_60|20_50|average_income",
    obbba_status: "pre_obbba|post_obbba|n_a",
  },
  parties: text("syndicator construction_lender perm_lender"),
  assumption_vintage: {
    label: "text",
    date: "date",
    ami_effective_date: "date",
    ua_effective_date: "date",
    qap_year: "year",
    sources: text(
      "applicable_pct boost tbl credit_pricing state_credit perm_rate perm_loan construction_loan vacancy other_income opex reserves rent_growth opex_growth qap_caps bond_proceeds exit_cap soft_sources partnership pay_in hurdles",
    ),
  },
  budget: [
    {
      name: "text",
      amount: "number",
      note: "text",
      eligible: "flag",
      pogc: "flag",
      category:
        "land|acq_building|hard|contingency|soft|financing|reserves|developer_fee|other",
      classification:
        "Non-depreciable|Residential (TC)|Commercial|Amortized|Expensed",
    },
    500,
  ],
  unit_mix: [
    {
      type: "text",
      units: "integer",
      lihtc: "flag",
      rent_basis: "lihtc|pbv_hap|market",
      ...fields("sf ami_pct gross_rent utility_allowance max_lihtc_rent"),
    },
    20,
  ],
  credit: {
    ...fields(
      "applicable_pct applicable_pct_acq boost_multiplier credit_cap_project credit_pricing credit_requested federal_grant_reduction first_year_proration_pct htc_basis_reduction investor_adjustments nqnr_reduction tbl tbl_headroom_cap",
    ),
    state_credit: {
      enabled: "flag",
      years: "integer",
      ...fields("annual_amount pricing ratio_to_federal"),
    },
    pay_in_tranches: [
      {
        trigger: "text",
        year: "integer",
        pct: "number",
        phase: "closing|construction|completion|stabilization|8609",
      },
      4,
    ],
  },
  bond: {
    ...fields(
      "pre_obbba_threshold post_obbba_threshold proceeds proceeds_post_2025 new_issue_min cushion_warn_pp",
    ),
    obbba_bond_year: "year",
  },
  fees: {
    ...fields(
      "ddf_rate ddf_warn_pct dev_fee_cap_pct dev_fee_cash_at_closing_pct dev_fee_cash_at_completion_pct gp_fee_growth gp_fee_y1 lp_am_fee_growth lp_am_fee_y1 lp_cash_share lp_exit_share min_rehab_pct min_rehab_per_unit pogc_cap_pct rr_lender_split",
    ),
    ...ints("ddf_target_payoff_years ddf_max_payoff_years dev_fee_final_year"),
    ddf_before_rr: "flag",
    dev_fee_cap_basis: "eligible_basis_ex_fee|eligible_basis|tdc_ex_fee_land",
  },
  construction: {
    ...ints("construction_months leaseup_months term_months"),
    ...fields(
      "draw_factor loan_amount rate s_curve_steepness soft_at_closing_pct",
    ),
  },
  debt: {
    ...fields("bond_proceeds grants gp_equity"),
    perm: {
      ...ints("amort_years io_months term_years"),
      ...fields(
        "dcr_floor_min dcr_floor_y1 dcr_required loan_amount loan_cap ltv_max rate value_cap_rate",
      ),
      lender_type: "text",
      sizing_mode: "upstream|constrained",
    },
    soft_sources: [
      {
        name: "text",
        mandatory: "flag",
        term_years: "integer",
        ...fields("amount annual_payment rate"),
      },
      4,
    ],
  },
  operations: {
    ...fields(
      "mgmt_fee_pct operating_reserve_months opex_y1_total other_income_collection_pct other_income_y1 replacement_reserve_min_per_unit replacement_reserve_per_unit vacancy_pct vacancy_pct_hap vacancy_pct_market",
    ),
    leaseup_vacancy_addon: ["number", 2],
    opex,
    growth: {
      ...fields(
        "cpi opex_blended other_income rent_hap rent_lihtc rent_limit rent_market reserves",
      ),
      opex,
    },
  },
  benchmarks: { expense_ratio: band, opex_per_unit: band },
  exit: {
    scenario: "fmv|rofr_min",
    ...fields("exit_cap_rate exit_tax_liability selling_costs_pct"),
  },
  hurdles: {
    ...ints("ami_max_age_days ua_max_age_days vintage_max_days"),
    ...fields(
      "conversion_gap_tol lp_em_hurdle lp_irr_hurdle tie_tol tol_upstream_dcr tol_upstream_irr tol_upstream_rel",
    ),
  },
  scenarios: { downside: scenario, base: scenario, upside: scenario },
  sensitivity: {
    pricing_steps: steps,
    perm_rate_steps_bps: steps,
    opex_delta_steps: steps,
    vacancy_delta_steps: steps,
    exit_cap_steps_bps: steps,
  },
  upstream: {
    front_door: {
      verdict: "text",
      ...fields(
        "tdc annual_credit tax_credit_equity loan_amount dscr_minimum_hold",
      ),
    },
    credit_calc: fields("annual_credit"),
    equity_sizing: fields("net_equity"),
    debt_sizing: fields("sized_loan"),
    cashflow: fields("year1_noi minimum_dscr"),
    returns: fields("lp_15yr_irr_headline"),
    dda_report: { verdict: "text", tdc_estimate: "number" },
  },
  form_8609: text(
    "acq_basis_note applicable_pct_note bin carryover_note cost_cert_note eligible_basis_note euc_note first_year_note pis_note state_credit_note",
  ),
  notes: ["text", 500],
  verdict_override: "Go|Conditional|No-Go|",
  verdict_override_reason: "text",
};

function valid(v: unknown, kind: string) {
  switch (kind) {
    case "number":
      return Number.isFinite(v);
    case "integer":
      return Number.isSafeInteger(v);
    case "year":
      return (
        typeof v === "number" && Number.isInteger(v) && v >= 1900 && v <= 9999
      );
    case "month":
      return typeof v === "number" && Number.isInteger(v) && v >= 1 && v <= 12;
    case "flag":
      return typeof v === "boolean" || v === 0 || v === 1;
    case "text":
      return typeof v === "string";
    case "date":
      return (
        typeof v === "string" &&
        /^\d{4}-\d\d-\d\d$/.test(v) &&
        v >= "1900-01-01" &&
        Number.isFinite(Date.parse(v)) &&
        new Date(v).toISOString().startsWith(v)
      );
    default:
      return typeof v === "string" && kind.split("|").includes(v);
  }
}

/** Recover individual fields from untrusted extraction without losing valid siblings.
 * Never filter rows: an incomplete budget line must still block underwriting. */
export function intakeInputs(raw: Record<string, unknown>) {
  const { verdict_override, verdict_override_reason, ...rest } = raw;
  const warnings: string[] = [];
  if(verdict_override!==undefined||verdict_override_reason!==undefined) warnings.push("Verdict override fields ignored. Only an analyst may enter an exception.");
  function recover(value: unknown, rule: Shape, path: string): unknown {
    if (typeof rule === "string") {
      if (valid(value, rule)) return value;
    } else if (Array.isArray(rule)) {
      if (Array.isArray(value)) {
        if (value.length > rule[1])
          throw new SpecError([`${path}: maximum list length is ${rule[1]}.`]);
        const rows = value.map((row, i) =>
          recover(row, rule[0], `${path}[${i}]`),
        );
        if (typeof rule[0] === "object") return rows.map((row) => row ?? {});
        if (!rows.includes(undefined) && rows.length >= (rule[2] ?? 0))
          return rows;
      }
    } else if (value && typeof value === "object" && !Array.isArray(value)) {
      const result: Record<string, unknown> = {};
      for (const [key, child] of Object.entries(value)) {
        const field = path ? `${path}.${key}` : key;
        if (!Object.hasOwn(rule, key)) {
          warnings.push(
            `${field}: unused field, omitted ${JSON.stringify(child)}.`,
          );
          continue;
        }
        const recovered = recover(child, rule[key], field);
        if (recovered !== undefined) result[key] = recovered;
      }
      return result;
    }
    warnings.push(
      `${path}: invalid value ${JSON.stringify(value)} omitted. Check the original document.`,
    );
    return undefined;
  }
  const inputs = recover(cleanSpec(rest), shape, "") as Record<string, unknown>;
  return { inputs, warnings };
}

/** For older saved files, null object fields mean absent; never remove array entries. */
export function omitNullFields(spec: Record<string, unknown>) {
  return JSON.parse(
    JSON.stringify(spec, function (_key, value) {
      return value === null && !Array.isArray(this) ? undefined : value;
    }),
  ) as Record<string, unknown>;
}

/** Read old deals without throwing. On new writes reject invalid values before any model work. */
export function justified(reason: unknown) {
  if (typeof reason !== "string") return false;
  const words = reason.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
  return new Set(words).size >= 4 && words.join("").length >= 20;
}

export function inspectInputs(spec: Record<string, any>, strict = false, historicalExport = false) {
  const errors: string[] = [],
    warnings: string[] = [];
  function check(value: unknown, rule: Shape, path: string): void {
    if (typeof rule === "string") {
      if (!valid(value, rule))
        errors.push(
          `${path}: expected ${rule === "date" ? "a valid YYYY-MM-DD date from 1900 onward" : rule === "year" ? "a year from 1900 to 9999" : rule === "flag" ? "true, false, 0 or 1" : rule.replaceAll("|", " or ")}.`,
        );
    } else if (Array.isArray(rule)) {
      if (!Array.isArray(value)) errors.push(`${path}: expected a list.`);
      else if (value.length > rule[1] || value.length < (rule[2] ?? 0))
        errors.push(
          `${path}: expected ${rule[2] ? "exactly" : "at most"} ${rule[1]} items, got ${value.length}.`,
        );
      else value.forEach((row, i) => check(row, rule[0], `${path}[${i}]`));
    } else if (!value || typeof value !== "object" || Array.isArray(value))
      errors.push(`${path || "spec"}: expected an object.`);
    else
      for (const [k, v] of Object.entries(value)) {
        if (v === null) continue;
        const name = path ? `${path}.${k}` : k;
        if (!Object.hasOwn(rule, k))
          warnings.push(`${name}: unrecognized field, not used by the model.`);
        else check(v, rule[k], name);
      }
  }
  check(spec, shape, "");
  if (!historicalExport && spec.verdict_override && !justified(spec.verdict_override_reason))
    errors.push("verdict_override_reason: explain the exception with at least four distinct words and 20 letters or digits.");
  if (errors.length && strict) throw new SpecError([...errors, ...warnings]);
  if (
    spec.operations?.opex_y1_total != null &&
    Object.keys(spec.operations.opex ?? {}).length
  )
    warnings.push(
      "operations.opex_y1_total: not used when operating expense categories are supplied.",
    );
  if (spec.debt?.bond_proceeds != null && spec.bond?.proceeds != null)
    warnings.push(
      "debt.bond_proceeds: not used when bond.proceeds is supplied.",
    );

  return [...errors, ...warnings];
}
export const hasExpenses = (spec: Record<string, any>) => {
  const items = spec.operations?.opex ?? {};
  return Object.keys(items).length
    ? Object.keys(opex).some((k) => items[k] > 0)
    : spec.operations?.opex_y1_total > 0;
};
