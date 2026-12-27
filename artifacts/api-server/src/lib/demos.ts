/** Fictional scenarios built from fresh copies of the workbook's reference inputs.
 * Dates describe the simulation only. Saved cases do not update with the templates. */
export const demos = [
  {
    id: "demo-juniper",
    base: "millrace-9pct-nc",
    name: "Juniper Court",
    city: "Tucson",
    state: "AZ",
    sponsor: "Sunpath Homes",
    equity: "Verde Equity Fund",
    bank: "Mesa Street Bank",
    lender: "Canyon Loan Fund",
    story:
      "A 40-home infill development with a capped permanent loan. The grant and sponsor equity fund at conversion, alongside the last 75% of investor equity. Try delaying that payment and check the bridge need.",
  },
  {
    id: "demo-harbor",
    base: "riverside-4pct-rehab",
    name: "Harbor Mill Flats",
    city: "Tacoma",
    state: "WA",
    sponsor: "Tideworks Preservation",
    equity: "Sound Housing Equity",
    bank: "Pierline Bank",
    lender: "Cascadia Community Debt",
    story:
      "Preserve 60 occupied homes under income averaging. Review acquisition and rehabilitation basis separately, then check the reserve shortfall and conversion funding before recommending the deal.",
  },
  {
    id: "demo-orchard",
    base: "cedar-4pct-nc",
    name: "Orchard Bend",
    city: "Fresno",
    state: "CA",
    sponsor: "Citrus Row Housing",
    equity: "Verde Equity Fund",
    bank: "Mesa Street Bank",
    lender: "Canyon Loan Fund",
    story:
      "A 72-unit bond development includes one manager unit. Compare first-year debt coverage with the 15-year minimum. Test whether a deeper subsidy could reduce deferred fees and support less debt.",
  },
  {
    id: "demo-pine",
    base: "alder-upstream-debt",
    name: "Pine Ridge Cottages",
    city: "Bend",
    state: "OR",
    sponsor: "High Timber Community Homes",
    equity: "North Fork Equity",
    bank: "Pierline Bank",
    lender: "Timberline Housing Finance",
    story:
      "A small 24-home project carries a proposed $1.35 million permanent loan. Compare the fixed commitment with constrained sizing, then review headroom and the bond issuance test.",
  },
] as const;

export function demoSpec(demo: (typeof demos)[number], spec: Record<string, any>) {
  const day = new Date().toISOString().slice(0, 10);
  const year = Number(day.slice(0, 4));
  Object.assign(spec.deal, {
    deal_name: `Demo · ${demo.name}`,
    deal_state: demo.state,
    sponsor: demo.sponsor,
    address: `Fictional site, ${demo.city}, ${demo.state}`,
    analyst: "Demo underwriting team",
    build_date: day,
    pis_year: year + 2,
  });
  spec.parties = { syndicator: demo.equity, construction_lender: demo.bank, perm_lender: demo.lender };
  spec.assumption_vintage = {
    label: `Simulation only · ${demo.name}`,
    date: day,
    ami_effective_date: day,
    ua_effective_date: day,
    qap_year: year,
    sources: Object.fromEntries(
      Object.keys(spec.assumption_vintage.sources).map((key) => [
        key,
        `Fictional ${demo.name} scenario: ${key.replaceAll("_", " ")}`,
      ]),
    ),
  };
  spec.form_8609 = {
    bin: "",
    pis_note: "Illustrative schedule",
    cost_cert_note: "Not certified",
    state_credit_note: "No state credit assumed in this simulation",
  };
  spec.notes = [
    "Fictional demo only. All financing, rent limits, sources and dates are simulated, not verified market or state program data.",
    demo.story,
  ];
  const funds =
    demo.id === "demo-harbor"
      ? ["Seller carryback", "Housing preservation fund", "Local housing trust", "Rehab gap loan"]
      : ["Community housing loan", "Regional gap funding", "City housing trust", "Affordable housing subsidy"];
  spec.debt.soft_sources.forEach((row: { name: string }, i: number) => {
    row.name = `${demo.city} · ${funds[i]} (demo)`;
  });
  if (spec.bond.proceeds) spec.bond.obbba_bond_year = year;
  switch (demo.id) {
    case "demo-juniper": {
      spec.debt.perm.loan_cap = 1800000;
      spec.debt.grants = 1800000;
      spec.debt.gp_equity = 246514;
      spec.construction.soft_at_closing_pct = 0;
      Object.assign(spec.credit, {
        credit_requested: 1100000,
        credit_pricing: 0.74,
        pay_in_tranches: [
          { trigger: "Closing", phase: "closing", year: 0, pct: 0.25 },
          { trigger: "Completion and conversion", phase: "completion", year: 1, pct: 0.75 },
        ],
      });
      break;
    }
    case "demo-harbor":
      spec.debt.perm.loan_cap = 1150000;
      spec.debt.grants = 1430000;
      spec.credit.credit_pricing = 0.85;
      break;
    case "demo-orchard":
      spec.operations.vacancy_pct = 0.065;
      spec.credit.credit_pricing = 0.92;
      break;
    case "demo-pine":
      spec.debt.perm.loan_amount = 1350000;
      spec.debt.perm.rate = 0.065;
      break;
  }
  return spec;
}
