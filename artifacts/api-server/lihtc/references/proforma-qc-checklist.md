# LIHTC Pro Forma QC Checklist

This reference distills the HousingLabs360 "22 Errors Hiding in Your Pro Forma" and "Affordable Housing
LIHTC Pro Forma Cheat Sheet" practitioner references into an organized QC payload for this skill. Use it to
catch the common pro forma errors, find the formulas worth checking first, and trace each error to where
`14_Compliance`'s 63-test battery guards against it — or, for several of these, to where the model's own
*structure* prevents the error from being possible to make in the first place, which is a stronger guarantee
than a runtime check. Practitioner reference only — not legal or financial advice.

---

## The 22 errors, in 6 groups

Severity tags: **CRITICAL** (can disqualify the deal or kill feasibility), **HIGH RISK** (materially
mis-sizes the deal), **COMMON** (frequent, distorts EGI/NOI/credits).

### Group 1 — Income & rents
| # | Error | Severity | Explanation |
|---|-------|----------|-------------|
| 1 | Vacancy applied inconsistently | COMMON | Residential vacancy, PBV/HAP, and market units need separate collection assumptions; one blanket rate distorts EGI. |
| 2 | Rental income modeled to restrictions, not rents | HIGH RISK | Restrictions are a ceiling, not a target; underwrite to real expected/collected rents. |
| 3 | Utility allowance not accurately calculated | COMMON | Net rent = gross rent − UA; an inaccurate UA flows through to NOI, perm debt sizing, and DCR. Cite source and effective date. |

### Group 2 — Development budget & costs
| # | Error | Severity | Explanation |
|---|-------|----------|-------------|
| 4 | Hard costs don't reconcile to GC budget | HIGH RISK | Contingencies/escalations carried by the GC vs. by the developer outside the contract must reconcile. |
| 5 | Construction sources and uses missing | CRITICAL | Construction-period S&U is the most dynamic, highest-risk area; it must be a primary focus. |
| 6 | Developer fee cash vs. deferred modeled wrong | HIGH RISK | Cash fee is paid through 8609; deferred fee is repaid from operating cash flow. |
| 7 | Developer fee exceeds most restrictive limit | COMMON | Check every funder's cap; the most restrictive limit controls. |

### Group 3 — Tax credits & basis
| # | Error | Severity | Explanation |
|---|-------|----------|-------------|
| 8 | Basis assumptions too aggressive or too conservative | COMMON | Don't leave basis on the table, and don't inflate it. |
| 9 | DDA/QCT basis boost missed | HIGH RISK | Make sure the credit calc picks up the boost in DDA/QCT areas — and never applies it to acquisition basis. |

### Group 4 — Construction period
| # | Error | Severity | Explanation |
|---|-------|----------|-------------|
| 10 | Construction interest on full commitment | HIGH RISK | Interest accrues on the drawn balance each month, not the full loan amount. A commitment-based calc materially overstates interest and basis. |
| 11 | Interest rate assumptions not current | COMMON | Use the right index, the right spread, and include an underwriting cushion. |
| 12 | Construction loan term too short | HIGH RISK | Term must cover construction, lease-up, stabilization, and the equity pay-in schedule. |
| 13 | Flow of funds sequencing wrong | COMMON | Draw cheaper money (soft debt) before construction debt; sequence public sources and equity-at-closing correctly. |

### Group 5 — Permanent debt & operations
| # | Error | Severity | Explanation |
|---|-------|----------|-------------|
| 14 | Operating expenses use assumptions, not actuals | COMMON | Understated OpEx is the #1 underwriter red flag; use comparable-property actuals. |
| 15 | Mandatory soft debt not reducing DS capacity | CRITICAL | Mandatory soft debt reduces debt-service capacity **before** DCR is applied; residual-receipts debt does not. Confusing them overstates the permanent loan. |
| 16 | Perm rate assumptions don't carry a cushion | COMMON | Rates move between term sheet and closing; carry a cushion. |
| 17 | Above-the-line vs. below-the-line items wrong | HIGH RISK | Reserves, land-lease payments, issuer/trustee fees (bond deals) — confirm what belongs above the line. |
| 18 | Stabilization period underwriting missing | HIGH RISK | Stabilization is a separate underwriting exercise from lease-up; missing it hides operating shortfalls and DDF repayment timing. |

### Group 6 — Deal structure & compliance
| # | Error | Severity | Explanation |
|---|-------|----------|-------------|
| 19 | Bond test not re-run as sizing changes | CRITICAL | The 25%/50% bond test must be current every time bond sizing or basis changes; one stale check can forfeit the 4% credit entirely. |
| 20 | Lease-up not aligned to TCO and credit delivery | COMMON | Align lease-up to the construction schedule, TCO timeline, and investor credit-delivery expectations. |
| 21 | Below-the-line waterfall doesn't match the LPA | HIGH RISK | LP asset-management fee, GP partnership fees, DDF priority vs. RR split — confirm against the actual executed LPA, not a template default. |
| 22 | Gap treated as a target, not derived | CRITICAL | The deferred fee is always the residual plug, never an input. Every "gap strategy" is really a strategy to grow a source or reduce a cost. |

---

## Critical formulas — check these first

```text
DEBT SIZING CHAIN
  Available NOI = NOI − mandatory soft-debt payments
  Max DS        = Available NOI ÷ required DCR
  Max Loan      = Max DS ÷ (annual debt service per $1 of loan, from PMT)

DEFERRED FEE (always derived — never an input)
  Deferred fee = TDC − permanent loan − total TC equity − soft/public loans − grants − GP equity

EGI / NOI
  EGI = Σ(net rent × units × 12 × (1 − vacancy)) per stream + other income
  NOI = EGI − OpEx (incl. management fee) − replacement reserves

TAX CREDIT
  Eligible basis      = eligible-flagged budget − §42(d) reductions  (boost applies to NC/rehab only)
  Applicable fraction  = lesser of (unit fraction, floor-space fraction)
  Qualified basis      = boosted eligible × AF  +  acquisition basis × AF  (acquisition never boosted)
  Annual credit         = MIN(qualified-basis ceiling, requested cap, project cap)
  Gross equity          = ten-year credit × pricing

BOND TEST (4% deals)
  Tax-exempt bond proceeds ÷ (aggregate basis + land) ≥ 25% post-OBBBA / 50% pre-OBBBA
  a state safe-harbor floor may control if higher
```

### Key ranges / thresholds worth citing in a memo

| Metric | Typical range |
|--------|----------------|
| DCR | 1.10x lender stress floor / 1.15x typical requirement / 1.20x+ preferred |
| Replacement reserves | ≥ $300–500/unit/yr new construction, escalate annually |
| Operating reserve | 3–6 months of OpEx + debt service |
| LIHTC rent growth | 2.0–2.5%/yr (AMI-linked) |
| OpEx escalation | 2.5–3.5%/yr blended; insurance separately and higher in the current environment — but avoid a flat 6–7%/yr for a full 15-year hold, which manufactures artificial long-term DCR erosion (see `canonical-examples.md`) |
| Developer fee cap | typically 15% of eligible basis, but the most-restrictive funder cap controls |

---

## Mapping table — error → workbook guardrail

The compliance battery lives on **`14_Compliance`**, organized into six groups: A (§42/program, 18 tests),
B (feasibility, 16 tests), C (construction, 6 tests), D (integrity, 12 tests — never overridable), E
(upstream reconciliation, 9 tests), F (sourcing, 5 tests) — 66 in all. Where a row below says "by design" rather than a
test ID, the model's structure makes the error impossible to make rather than merely flagging it after the
fact — a stronger guarantee, and worth knowing which category a given error falls into.

| # | Error | Guardrail |
|---|-------|-----------|
| 1 | Vacancy applied inconsistently | **By design** — `vacancy_pct`/`vacancy_pct_hap`/`vacancy_pct_market` are separate inputs; each revenue stream escalates and de-rates independently |
| 2 | Rental income modeled to restrictions, not rents | **A9** (Year-1 gross rent ≤ max rent limit) + **A18** (closed-form projection of rent vs limit growth through Year 15) — underwriting to the actual charged rent is an input discipline this can't fully enforce by formula |
| 3 | Utility allowance not accurately calculated | **By design** (net rent = gross − UA structurally on 03) + **F3** (UA source currency) |
| 4 | Hard costs don't reconcile to GC budget | Manual — input accuracy on 04 |
| 5 | Construction sources and uses missing | **D2** (`CONSTR_SU_CHECK`) |
| 6 | Developer fee cash vs. deferred modeled wrong | **By design** (`DEFERRED_DEV_FEE` is always the 11 residual plug) + **B5/B6/B7** |
| 7 | Developer fee exceeds most restrictive limit | **A1** |
| 8 | Basis assumptions too aggressive or too conservative | **F1** (vintage currency) touches staleness; the figure itself is a judgment call |
| 9 | DDA/QCT basis boost missed | **A5** (boost claimed only with documented designation) + **A6** (boost structurally never applied to acquisition basis) |
| 10 | Construction interest on full commitment | **C1** |
| 11 | Interest rate assumptions not current | **F1** touches staleness generally; the rate itself is a judgment call |
| 12 | Construction loan term too short | **C3** |
| 13 | Flow of funds sequencing wrong | **By design** (funding order is hard-sequenced: closing equity → soft/public → loan) + **D2/D3** |
| 14 | Operating expenses use assumptions, not actuals | **B8/B9** (benchmark bands — recalibrate for the AMI mix, see `deal-spec-schema.md`) |
| 15 | Mandatory soft debt not reducing DS capacity | **By design** (`AVAILABLE_NOI` on 09 structurally subtracts mandatory-pay soft debt service before sizing) |
| 16 | Perm rate assumptions don't carry a cushion | Manual — judgment call on the rate input |
| 17 | Above-the-line vs. below-the-line items wrong | Manual — budget/reserve categorization on 04 |
| 18 | Stabilization period underwriting missing | **By design** (12_Operations carries both Year-1-as-modeled and stabilized columns) + **B1** vs. **B2** distinguish lease-up-year from long-hold coverage |
| 19 | Bond test not re-run as sizing changes | **A10** (live formula, current by construction on every recalc) + **A17** (the OBBBA ≥5% post-2025 new-issuance sub-condition — below it the controlling threshold snaps to 50% automatically) |
| 20 | Lease-up not aligned to TCO and credit delivery | **C3** (term coverage) partially; precise alignment to the pay-in schedule is a judgment call |
| 21 | Below-the-line waterfall doesn't match the LPA | **`fees.ddf_before_rr`/`rr_lender_split` must match the actual executed LPA** (manual) + **D10** (`WF_CHECK`) for internal consistency once set |
| 22 | Gap treated as a target, not derived | **By design** (11's `DEFERRED_DEV_FEE = TDC − all other sources`, structurally a plug) + **D1/A15** |

### Errors with no dedicated guardrail — apply judgment

Errors 4, 8, 11, 16, 17, and the precise-alignment half of 20 have no cell that can catch them, because
they depend on information outside the spec (the actual GC contract, the current rate environment, the
actual LPA terms) that the model can't independently verify. These need a human check against source
documents before relying on the number.

---

AI = first draft · You = final judgment · Not legal advice.
