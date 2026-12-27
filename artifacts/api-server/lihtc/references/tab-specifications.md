# Tab specifications

Display order (left to right in the workbook) and build order (the sequence `build()` actually runs in,
which respects dependencies and differs from display order) are both shown — see `excel-conventions.md`
for why they diverge and what that means for Mode B.

| # | Tab | Build order position | What's on it | Key named ranges |
|---|---|---|---|---|
| 01 | `01_Summary` | last (19th) | Verdict badge, the full §42/debt/construction/partner-economics dashboard in six paired sections, navigation links | `VERDICT`, `MODEL_VERDICT`, `FUNDED_POSITION` |
| 02 | `02_Inputs` | 1st | Every assumption as a named blue input — ~225 named ranges, including the §42(g) statutory constants, the OBBBA effective-year and new-issuance-minimum inputs, and the upstream skill echoes, so no formula elsewhere carries a magic number | `PIS_YEAR`, `SETASIDE_ELECT`, `OBBBA_STATUS`, `CREDIT_PRICING`, all `SOFT{1-4}_*`, all `SA_*` set-aside constants |
| 03 | `03_Unit_Mix` | 2nd | Rent roll, one row per unit type; hidden helper columns compute per-row LIHTC-only AMI/SF/rent-check flags and the closed-form ceiling-breach year that feed the applicable-fraction, set-aside, and A18 tests | `GPR_LIHTC`, `GPR_HAP`, `GPR_MARKET`, `ROLL_TOTAL_SF`, `ROLL_LIHTC_SF`, `MAX_AMI_LIHTC`, `AVG_AMI_LIHTC`, `RENT_BREACH_YEAR` |
| 04 | `04_TDC_Budget` | 3rd | Classified development budget; the construction-interest line is a **link into 08**, not an input — see `construction-period.md` for why its subtotal formulas are written the way they are | `TDC_TOTAL`, `TDC_EX_INTEREST`, `ELIGIBLE_FROM_BUDGET`, `HARD_COSTS`, `POGC_AMOUNT`, `AGG_BASIS` |
| 05 | `05_Eligible_Basis` | 4th | §42(d) reductions, acquisition basis, threshold basis limit headroom, the QCT/DDA boost, and the tax-exempt bond test with the OBBBA new-issuance sub-condition (the effective threshold snaps to 50% when <5% of aggregate basis is post-2025 issuance) | `ELIGIBLE_BASIS`, `ACQ_BASIS`, `BOOST_MULT`, `BOOSTED_ELIGIBLE`, `BOND_TEST_PCT`, `BOND_NEW_ISSUE_PCT`, `BOND_FED_EFFECTIVE`, `BOND_CONTROL` |
| 06 | `06_Qualified_Basis` | 5th | Applicable fraction (lesser of unit/floor-space), qualified basis, and the minimum set-aside test against the elected AMI ceiling | `APPLICABLE_FRACTION`, `QUALIFIED_BASIS`, `SA_UNIT_PCT`, `SA_MAX_AMI`, `SETASIDE_STATUS` |
| 07 | `07_Credit_Calc` | 6th | Annual/ten-year federal credit, state credit (optional), gross/net equity, the equity pay-in schedule, and the acyclic pre-interest equity **estimate** block that feeds 08 | `ANNUAL_CREDIT`, `TEN_YEAR_CREDIT`, `NET_EQUITY`, `TOTAL_TC_EQUITY`, `TOTAL_EQUITY_EST`, `EQUITY_AT_CLOSE_EST` |
| 08 | `08_Construction` | 9th (after 12, 09, 10) | Monthly S-curve draw schedule; funding order closing-equity → soft/public → loan; interest capitalized on the drawn balance | `CONSTR_LOAN`, `CONSTR_INTEREST`, `PEAK_CONSTR_BALANCE`, `CASH_COSTS`, `CONSTR_SU_CHECK`, `DRAW_CHECK` |
| 09 | `09_Debt_Sizing` | 7th | Permanent-loan sizing chain (constrained or upstream mode), DCR/LTV/loan-cap constraint diagnostics | `PERM_LOAN`, `MAX_LOAN`, `AVAILABLE_NOI`, `DCR_SIZING`, `BINDING_CONSTRAINT` |
| 10 | `10_Amortization` | 8th | Annual roll-up of the monthly closed-form amortization schedule, IO-aware | `LOAN_BALANCE_Y15`, `AM_CHECK` |
| 11 | `11_Sources_Uses` | 10th | Permanent sources and uses; the deferred developer fee is the **derived plug**, never an input | `SU_CHECK`, `DEFERRED_DEV_FEE`, `DDF_PCT_OF_FEE` |
| 12 | `12_Operations` | 7th (before debt sizing) | Two-column operating statement — Year-1-as-modeled (with lease-up vacancy add-on) and stabilized — feeding both debt sizing and the pro forma's Year-1 tie check | `NOI`, `NOI_Y1_MODELED`, `EXP_RATIO_STAB`, `OPEX_PER_UNIT` |
| 13 | `13_ProForma_15yr` | 11th | 15-year pro forma by revenue stream and expense category, DCR, and the full residual-receipts waterfall with per-source soft-loan balances | `DCR_MIN`, `DCR_MIN_YEAR`, `DDF_PAYOFF_YEAR`, `PF_TIE_CHECK`, `WF_CHECK`, `NOI_Y16` |
| 14 | `14_Compliance` | 16th | The 66-test battery across six groups (A §42/program 18, B feasibility 16, C construction 6, D integrity 12, E upstream reconciliation 9, F sourcing 5) → Go/Conditional/No-Go, plus a disclosed-scope-boundaries block naming what the battery tests once, approximates, or does not model | `FAIL_COUNT`, `WARN_COUNT`, `VERDICT`, and every individual test's status cell |
| 15 | `15_Sensitivity` | 13th | Three grids (deferred fee: pricing × rate; minimum DCR: OpEx × vacancy; LP IRR: pricing × exit cap) plus algebraic breakevens | `BE_PRICING_NO_DEFERRAL`, `BE_OPEX_PCT`, `BE_VACANCY_PP`, `LOAN_AT_FLOOR` |
| 16 | `16_Scenarios` | 14th | Probability-weighted downside/base/upside, each a full re-run of cost → basis → credit → equity → debt → DDF → LP IRR | `SC_EXP_DDF`, `SC_EXP_DCR_MIN`, `SC_EXP_LP_IRR`, `SCEN_BASE_CHECK`, `P_SUM` |
| 17 | `17_LP_GP_Economics` | 12th | Year-15 exit, LP cash flow (credits at face value), developer/GP cash flow | `LP_IRR`, `LP_EM`, `DEV_IRR`, `NET_EXIT_PROCEEDS` |
| 18 | `18_Assumptions_Vintage` | 17th | Vintage stamp, the full sourcing register (every keyed input with its source string and SOURCED/UNSOURCED status), analyst notes, and the modeling-conventions block | `VINTAGE_AGE_DAYS`, `UNSOURCED_CRITICAL` |
| 19 | `19_8609_Notes` | 18th | Form 8609 preparation checklist — links to the model values the cost certification will rest on, not the form itself | (display only; no downstream consumers) |

## Column layout worth memorizing

- **08_Construction**: month columns run **D through AM** (36 columns max), with `A` = row label, `B` =
  total/sum-check, `C` = intentionally blank spacer. Row 14 holds the literal month index (1, 2, 3…) — the
  one place on a calculation tab where a hard-coded integer is correct and expected.
- **03_Unit_Mix**: `A`–`M` are the spec-supplied and directly-derived columns (type, units, SF, AMI%, rent
  basis, gross rent, UA, net rent, annual/unit, annual/type, total SF, LIHTC flag, max LIHTC rent). `N`–`S`
  are LIHTC-masked helper columns (rent check, AMI×units, LIHTC-only AMI, 10%-increment flag, LIHTC units,
  LIHTC SF) that exist specifically so the applicable-fraction and set-aside math never accidentally counts
  a non-LIHTC row. `T`–`V` split GPR by revenue stream. `W` is the closed-form first ceiling-breach year
  per row (99 = none within horizon; PBV rows with `max_lihtc_rent = 0` are skipped by convention) —
  `MIN(W)` is `RENT_BREACH_YEAR`, tested at A18.
- **10_Amortization**: column `B` holds the literal year index (1, 2, 3…) — same exception as 08's month
  row.
- **13_ProForma_15yr** and **16_Scenarios**: year columns run **C (Year 0) through R (Year 15)**, with an
  extra **S (Year 16)** on 13 specifically for the forward NOI the exit valuation needs.
- **17_LP_GP_Economics**: LP and developer cash-flow rows also run C (Year 0) through R (Year 15) — this is
  the exact range `verify_lihtc_model.py` reads for the independent IRR recompute.
