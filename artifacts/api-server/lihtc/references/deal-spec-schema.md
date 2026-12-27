# Deal-spec JSON schema (input to `scripts/build_lihtc_model.py`)

The spec is the single hand-off between the analyst (or upstream skills) and the workbook. Every key
below lands as a blue input cell on `02_Inputs`, `03_Unit_Mix`, or `04_TDC_Budget` with a named range —
nothing else is hard-coded. `assets/example_deal.json` (Cedar Crossing Apartments, 72-unit 4% bond new
construction) is a complete, self-consistent example — copy it and edit. The three files in
`assets/test_specs/` exercise 9% competitive, 4% acquisition/rehabilitation, and upstream permanent-debt
sizing respectively; between the four, every deal_type, set-aside election, and sizing mode is covered.

Omit any key you don't have — the builder fills the default listed here, and `18_Assumptions_Vintage`
shows a SOURCED/UNSOURCED status per assumption so the analyst can see what was assumed versus supplied.

## Validation (`validate_spec()` — build refuses unless `--force`)

| Rule | Why |
|---|---|
| `deal.deal_type` ∈ `9_pct_NC` / `9_pct_acq_rehab` / `4_pct_bond_NC` / `4_pct_bond_acq_rehab` | Determines applicable %, bond-test applicability, and rehab-minimum tests |
| `deal.total_units` > 0 | Revenue engine needs it |
| `unit_mix` non-empty, ≤ 20 rows, `units` sum = `deal.total_units` | Otherwise `UNIT_CHECK`/`LIHTC_UNIT_CHECK` FAIL |
| `unit_mix[].rent_basis` ∈ `lihtc` / `pbv_hap` / `market` | Selects the revenue stream (each has its own vacancy and growth) |
| `budget` non-empty, includes a `developer_fee` line | Otherwise the deferred-fee tests read `DEV_FEE = 0` |
| `construction.term_months` and `construction_months` ≤ 60 | Monthly draw-schedule grid limit |
| `construction_months` ≤ `term_months` | Draws after conversion are unfunded — `DRAW_CHECK` FAILs |
| `debt.perm.sizing_mode = upstream` → `debt.perm.loan_amount` required | Otherwise use `constrained` |
| `debt.soft_sources` ≤ 4 entries | Aggregate beyond 4; the workbook models 4 named sources |
| `credit.pay_in_tranches[].pct` sums to 1.0, ≤ 4 tranches, `phase` ∈ `closing`/`construction`/`completion`/`stabilization`/`8609` | Draw schedule and IRR timing |
| `scenarios.{downside,base,upside}.probability` sums to 1.0 | Expected-value math on 16 |
| 4% deals: `deal.obbba_status` ∈ `pre_obbba`/`post_obbba` (not `n_a`) | The bond test needs a real threshold |
| `sensitivity.*_steps` arrays: exactly 5 entries, zero at the middle index | The gold base-case cell on 15 depends on it |

## Top-level keys

### `deal`
| key | type | default | notes |
|---|---|---|---|
| deal_name, sponsor, address | str | "Deal" / "" / "" | title, filename, and 01 header |
| deal_state | str | "" | display only |
| deal_type | str | required | see validation table |
| pis_year, pis_month | int | required year / 1 | placed-in-service; drives `FIRST_YEAR_PRORATION` |
| total_units | int | required | |
| lihtc_units | int | sum of `unit_mix[].lihtc` rows | set explicitly if you want it to disagree — `LIHTC_UNIT_CHECK` will then FAIL, which is the point (a deliberate identity check) |
| setaside_election | str | "40_60" | `40_60` / `20_50` / `average_income` — irrevocable at 8609 in reality. Some states impose a stricter average-income safe harbor than the federal 60% ceiling (e.g. Arizona ADOH at 58%); the SA_* constants model the federal test, so check the state QAP separately on an average-income deal |
| obbba_status | str | "post_obbba" (4%) / "n_a" (9%) | pre/post the OBBBA bond-issuance date for the 25%/50% test |
| state_safe_harbor_floor | num | 0 | a state floor above the federal bond-test threshold, if any |
| qct_dda | bool | false | drives the default 1.30 basis boost |
| build_date | str (YYYY-MM-DD) | set by app; required for standalone builds | vintage-age clock |
| analyst | str | "" | 01 header, 18 vintage stamp |

### `assumption_vintage`
`date`, `ami_effective_date` and `ua_effective_date` must be valid calendar dates in YYYY-MM-DD format. `qap_year` and `deal.pis_year` are four-digit integers. All five are required to underwrite. When extracting, omit missing values rather than guessing; a draft may be incomplete.

`label`, `date`, `ami_effective_date`, `ua_effective_date`, `qap_year`, and `sources{}` — free-text source
strings keyed by assumption category (`applicable_pct, boost, tbl, credit_pricing, state_credit, perm_rate,
perm_loan, construction_loan, vacancy, other_income, opex, reserves, rent_growth, opex_growth, qap_caps,
bond_proceeds, exit_cap, soft_sources, partnership, pay_in, hurdles`). They print on 18 next to each
assumption with a SOURCED/UNSOURCED status; the **critical** keys (`applicable_pct, boost, credit_pricing,
perm_rate, construction_loan, vacancy, opex, rent_growth, qap_caps, bond_proceeds, soft_sources, pay_in`)
raise a WARN on 14 (F4) if left unsourced.

### `credit`
| key | default | notes |
|---|---|---|
| tbl | 0 | threshold basis limit; 0 = not tested (A7 reads N/A) |
| applicable_pct | 0.04 (4% deals) / 0.09 (9%) | NC/rehab rate |
| applicable_pct_acq | 0.04 | acquisition-basis rate (always the fixed 4% floor in practice) |
| boost_multiplier | 1.30 if `deal.qct_dda` else 1.00 | applies to NC/rehab basis only, never acquisition |
| federal_grant_reduction, htc_basis_reduction, nqnr_reduction | 0 | §42(d) basis reductions |
| credit_requested | 0 (size to the qualified-basis ceiling) | set below the ceiling to model a competitive award capped by the state's per-project limit |
| credit_cap_project | 0 | a second, independent cap if one applies |
| credit_pricing | 0.90 | $ per $1 of ten-year credit |
| investor_adjustments | 0 | $ subtracted from gross equity |
| first_year_proration_pct | derived from `pis_month` | override only if the election differs from the statutory default |
| state_credit.enabled | false | most states have no parallel program — leave off rather than guess |
| state_credit.annual_amount, ratio_to_federal, years, pricing | 0 | only read when `enabled: true` |
| pay_in_tranches[] | — | `{trigger, phase, year, pct}` × up to 4; `pct` must sum to 1.0 |

### `fees`
| key | default | notes |
|---|---|---|
| dev_fee_cap_pct | 0.15 | |
| dev_fee_cap_basis | "eligible_basis_ex_fee" | or `eligible_basis` / `tdc_ex_fee_land` |
| pogc_cap_pct | 0.14 | profit + overhead + general conditions, as % of the hard-cost base (hard costs excluding P+O+GC itself) |
| min_rehab_per_unit, min_rehab_pct | 0 / 0.10 | §42(e) acq/rehab minimums; N/A on NC deals |
| dev_fee_cash_at_closing_pct, dev_fee_cash_at_completion_pct, dev_fee_final_year | 0.15 / 0.35 / 2 | remainder is deferred |
| ddf_rate | 0.0 | deferred-fee accrual rate — most LPAs are non-interest-bearing |
| ddf_warn_pct | 0.50 | WARN threshold for deferral as % of total fee |
| ddf_target_payoff_years, ddf_max_payoff_years | 10 / 15 | B7's PASS/WARN/FAIL bands |
| ddf_before_rr | true | priority order: deferred fee ahead of residual-receipts lenders, or split |
| lp_am_fee_y1, lp_am_fee_growth, gp_fee_y1, gp_fee_growth | 0 | |
| rr_lender_split | 0.50 | share of post-fee cash going to RR lenders vs. the DDF/partners |
| lp_cash_share, lp_exit_share | 0.10 | LP's share of residual cash flow and net exit proceeds |

### `bond` (4% deals)
`pre_obbba_threshold` (0.50), `post_obbba_threshold` (0.25), `proceeds` (required for a real bond test),
`proceeds_post_2025` (dollar amount of the proceeds from bonds issued after 12/31/2025 — the OBBBA
sub-condition numerator; defaults to the FULL proceeds on a post-OBBBA deal, i.e. all-new issuance, so
set it explicitly whenever any pre-2026 volume-cap allocation is being recycled), `new_issue_min` (0.05 —
the P.L. 119-21 statutory floor: the 25% threshold applies only when at least this share of aggregate
basis is financed by post-2025 issuance; below it the controlling threshold snaps back to 50%
automatically and A17 flags it), `cushion_warn_pp` (3.0 — WARN if the cushion above the control threshold
is under this many percentage points), `obbba_bond_year` (2026 — first year the post-OBBBA threshold
applies).

**Set the thresholds to your allocating state's effective floor, not the federal one.** Several state
HFAs run effective bond-test thresholds above the 25% federal floor through their own private-activity-
bond allocation policy — e.g. Connecticut CHFA at 28%, Georgia DCA at 30%, Iowa IFA at 35% (or a dollar
cap) as of 2026. `deal.state_safe_harbor_floor` exists for exactly this: the controlling threshold is
MAX(effective federal, state floor), so a deal that clears 25% can still be short of what the allocating
agency will recognize. Leaving the state floor at 0 on a deal in one of those states understates the real
test.

### `construction`
| key | default | notes |
|---|---|---|
| loan_amount | 0 (auto-size to the peak drawn balance, rounded up to the nearest $1,000) | set explicitly for a known commitment |
| rate | 0.075 | all-in construction rate |
| term_months | 24 | loan term to conversion — must cover `construction_months` plus lease-up plus cushion |
| construction_months | 18 | months of active draws |
| leaseup_months | 6 | display only; does not extend the draw grid |
| s_curve_steepness | 6.0 | logistic curve steepness; 0 ≈ straight-line draws |
| soft_at_closing_pct | 1.0 | share of soft/grant/GP capital assumed available at closing to fund draws |
| draw_factor | 0.55 | legacy comparison figure only (average-balance method vs. the real monthly schedule) |

### `operations`
| key | default | notes |
|---|---|---|
| vacancy_pct, vacancy_pct_hap, vacancy_pct_market | 0.05 (others default to this) | per revenue stream |
| leaseup_vacancy_addon | [0, 0] | `[Year 1 add-on, Year 2 add-on]`, applied on top of stabilized vacancy |
| other_income_y1, other_income_collection_pct | 0 / 1.0 | |
| mgmt_fee_pct | 0.05 | % of EGI |
| replacement_reserve_per_unit, replacement_reserve_min_per_unit | required / 0 | the min feeds the B10 test |
| operating_reserve_months | 6 | feeds the B11 capitalized-reserve-coverage test |
| opex.{taxes,insurance,utilities,repairs_maintenance,payroll,admin,marketing,other} | 0 each | Year-1 dollars |
| growth.{rent_lihtc,rent_hap,rent_market,other_income,reserves,cpi} | 0.02–0.03 range | annual escalators |
| growth.rent_limit | defaults to `rent_lihtc` | growth assumed for the PUBLISHED max-rent limits themselves — feeds the closed-form ceiling-breach projection (03 column W, test A18). Equal to rent growth = no breach by construction; set it BELOW rent growth to stress whether modeled rents outrun the limits |
| growth.opex.{same 8 categories} | falls back to `opex_blended` (0.03) if a category is omitted | escalate insurance separately and higher if that's the live market signal — see `canonical-examples.md` for why a flat 7%/yr for 15 years is usually too aggressive even in an elevated-cost environment |

### `benchmarks`
`expense_ratio: [lo, hi]` and `opex_per_unit: [lo, hi]` — the B8/B9 WARN bands. **Recalibrate these for the
AMI mix**: a deeply-restricted 30–60% AMI property commonly runs a 55–70%+ expense ratio because EGI is
capped by restricted rents while costs track the market; a market-rate-adjacent 60–80% AMI deal may sit in
the 40–55% range typical of conventional multifamily. Using conventional bands on a deeply-restricted deal
manufactures a WARN that isn't a real finding.

### `debt`
| key | default | notes |
|---|---|---|
| perm.sizing_mode | "constrained" | or `upstream` |
| perm.loan_amount | 0 | required if `sizing_mode = upstream`; ignored (informational) otherwise |
| perm.rate, amort_years, term_years, io_months | required / 30 / required / 0 | |
| perm.dcr_required | 1.15 | binding constraint in constrained mode. **1.15x is a typical-agency default, not a universal one** — Ohio OHFA and Michigan MSHDA require 1.20x minimums (2026), and other HFAs vary; set it to the allocating agency's actual QAP requirement for the deal's state |
| perm.dcr_floor_y1, dcr_floor_min | 1.10 / 1.10 | B1/B2 PASS thresholds (below 1.00x is always FAIL regardless of the floor) |
| perm.ltv_max, value_cap_rate, loan_cap | 0 (not tested) | optional additional constraints in constrained mode |
| soft_sources[] | [] | `{name, amount, mandatory, rate, term_years, annual_payment}` × up to 4; `mandatory: true` sources reduce available NOI for senior sizing, `annual_payment` must be supplied for those (it is not derived) |
| grants, gp_equity | 0 | non-repayable / nominal sponsor capital |

### `exit`
`scenario` ("fmv" or "rofr_min" — §42(i)(7) minimum ROFR price), `exit_cap_rate`, `selling_costs_pct`
(FMV sales only), `exit_tax_liability` (0 unless modeling a specific number).

### `hurdles`
`lp_irr_hurdle` (0.055), `lp_em_hurdle` (1.15), `tie_tol` (1.0 — dollar tolerance for the integrity checks),
`tol_upstream_rel`, `tol_upstream_dcr`, `tol_upstream_irr` (0.02/0.05/0.02 — group-E reconciliation
tolerances), `conversion_gap_tol` (0.01), `vintage_max_days`/`ami_max_age_days`/`ua_max_age_days`
(90/400/400 — group-F freshness tests).

### `unit_mix[]` (≤ 20 rows)
`type`, `units`, `sf`, `ami_pct`, `rent_basis` (`lihtc`/`pbv_hap`/`market`), `gross_rent` (monthly, before
utility allowance), `utility_allowance`, `lihtc` (0/1), `max_lihtc_rent` (0 = skip the rent-ceiling test for
this row — appropriate for PBV/HAP units, whose collected rent is HUD-contract-determined rather than
capped the same way as a tenant-paid LIHTC unit).

### `budget[]`
`name`, `amount`, `category` (`land`/`acq_building`/`hard`/`contingency`/`soft`/`financing`/`reserves`/
`developer_fee`/`other`), `classification` (default depends on category — see `excel-conventions.md`'s
formula-discipline note and `section42-chain.md` for what feeds eligible basis vs. the bond-test aggregate
basis), `eligible` (0/1; defaults to 1 for `hard`/`contingency`/`soft`/`developer_fee`, 0 otherwise),
`pogc` (bool, hard-cost lines only — flags profit/overhead/general-conditions for the 14% cap test), `note`.
Never write a `note` string starting with `=` — see the formula-discipline warning in
`excel-conventions.md`.

### `scenarios` (optional — omit to use the built-in downside/base/upside defaults)
`{downside,base,upside}.{probability, tdc_overrun_pct, pricing_delta, perm_rate_delta_bps, rent_growth_delta,
opex_growth_delta, vacancy_delta, exit_cap_delta_bps, narrative}`. Base deltas must be zero (the built-in
defaults already are) — `SCEN_BASE_CHECK` verifies the base-case scenario engine reproduces 11 and 13
exactly.

### `sensitivity` (optional — omit to use the built-in 5-step grids)
`{pricing_steps, perm_rate_steps_bps, opex_delta_steps, vacancy_delta_steps, exit_cap_steps_bps}`, each
exactly 5 values with zero at index 2 (pricing/exit-cap grids) or the appropriate middle index.

### `upstream` (optional)
Values from prior skill runs, for the group-E reconciliation tests on 14: `front_door.{tdc,verdict}`,
`credit_calc.annual_credit`, `equity_sizing.net_equity`, `debt_sizing.sized_loan`,
`cashflow.{year1_noi,minimum_dscr}`, `returns.lp_15yr_irr_headline`, and
`dda_report.{verdict,tdc_estimate}` — the hand-off from `developer-deal-advantage-report` when that
readiness diagnostic screened the deal first (its GO/HOLD-spectrum verdict and TDC estimate seed this
spec; E9 reconciles the model's TDC back to it and the verdict prints beside this model's own). Omit
entirely for a standalone run — the E-group tests read N/A rather than WARN when there's nothing to
reconcile against.

### `parties` (optional — consumed by the portfolio rollup, not the workbook)
`{syndicator, construction_lender, perm_lender}` — counterparty names for cross-deal concentration
analysis. `portfolio_rollup.py` aggregates these (with state, credit vintage, and deal type) into a
Concentration sheet showing each bucket's share of portfolio TDC, flagging any single counterparty at or
above the warn share (default 40%, `--concentration-warn`). These fields do not land on 02 — they are
portfolio-level metadata, the one deliberate exception to the every-key-becomes-a-blue-input rule.

### `verdict_override`, `verdict_override_reason` (optional)
An analyst override of the model's computed Go/Conditional/No-Go — applies only when no group-D integrity
check has FAILed (an override can waive an economic judgment call, never a broken formula). Both flow
through to 01 and 14 with the override visibly flagged, never silently substituted.

### `notes[]` (optional)
Free-text array — aggressive positions, known gaps, and analyst disclosures. Prints verbatim on
`18_Assumptions_Vintage`. Keep each note factual and dated; this is the workbook's audit trail, not a
place for marketing language.

### `form_8609` (optional)
Free-text fields printed on `19_8609_Notes`: `bin`, `pis_note`, `eligible_basis_note`, `acq_basis_note`,
`applicable_pct_note`, `first_year_note`, `carryover_note`, `euc_note`, `cost_cert_note`,
`state_credit_note`.
