# Canonical examples

Four deal specs ship with this skill. Between them they cover every `deal_type`, all three set-aside
elections, both permanent-debt sizing modes, boosted and un-boosted basis, and both residual-receipts and
mandatory-pay soft debt. Every number below is the actual verified output of the shipped build script — each
workbook recalculates with zero formula errors (5,313 formulas, 614 named ranges), all eleven group-D
integrity checks read exactly zero, and `verify_lihtc_model.py` passes 33/33 checks including the
independent from-spec re-derivation of the §42 chain, debt sizing, the bond test with its OBBBA
new-issuance sub-condition, construction interest, and every IRR. `scripts/run_regression.py` pins all
four deals' verdicts, battery counts, and headline metrics against `assets/regression_expected.json` —
run it after any script change; a drift there is the behavior change you are shipping.

All four are illustrative composites, not real transactions.

## 1. Cedar Crossing Apartments — `assets/example_deal.json`
**4% bond new construction · 72 units (71 LIHTC) · Springfield, OR · 40/60 election · QCT/DDA boost**

The flagship example. Mixed 30%/60% AMI with project-based vouchers on 20 units and one unrestricted
manager unit.

| Metric | Value |
|---|---|
| TDC / per unit | $27,676,733 / $384,399 |
| Eligible basis · boost · applicable fraction | $24,784,733 · 1.30 · 98.36% |
| Qualified basis → annual credit | $31,690,422 → $1,267,617 |
| Credit pricing → total TC equity | $0.93 → $11,638,837 |
| Stabilized NOI · permanent loan | $275,372 · $3,398,954 (DCR-constrained at 1.15x) |
| Year-1 DCR · minimum DCR (year) | 1.034x · **0.815x (Year 15)** |
| Deferred fee / total fee | $2,188,943 / $2,300,000 = **95.2%** |
| Bond test vs. control | 49.6% vs. 25.0% — PASS |
| LP IRR · LP equity multiple | 1.82% · 1.089x |
| Exit value as % of TDC | **9.9%** |
| Battery | 2 FAIL · 9 WARN · 41 PASS → **No-Go** |

**Why it's a No-Go on two tests, and why it ships that way.** B2 (minimum DCR 0.815x in Year 15) and
B7 (the deferred fee doesn't fully repay within the hold) are both real, and both trace to the same root
cause: **LIHTC rent growth of 2.0% against operating-expense growth of 3.0–3.5% by category.** That spread
is the characteristic long-run squeeze in this asset class — AMI-linked rents trail market-driven costs,
coverage erodes across the compliance period, and thin residual cash flow can't retire a large deferred
balance. Year-1 coverage looks adequate at 1.034x; Year 15 is where the deal actually breaks.

An earlier draft of this example narrowed that spread — rent growth raised to 2.3%, taxes/payroll/R&M/
reserves each trimmed 20–30bps — which moved the minimum-DCR year from 15 to 1 and cut the battery to a
single FAIL. Every individual change was defensible in isolation. Together they removed the single most
characteristic risk in LIHTC underwriting from the skill's flagship example, in the flattering direction.
That is exactly the optimism bias this model exists to catch in *other people's* pro formas, and it was
reverted for that reason. **A canonical example that shows the squeeze is worth more than one that passes.**

Note also `EXIT_VALUE_PCT_TDC` at 9.9% — gross exit value of ~$2.7M against $27.7M of cost. That is
arithmetically correct for a deeply-subsidized, rent-restricted asset and is not a defect, but it is easy to
misread; quote it alongside `LP_EXIT` rather than letting a reader infer a conventional back end.

## 2. Millrace Commons — `assets/test_specs/millrace_commons_9pct.json`
**9% competitive new construction · 40 units (all LIHTC) · Eugene, OR · 20/50 election · no boost**

Exercises the competitive-award path: `credit_requested` is set to $950,000, *below* the qualified-basis
ceiling, modeling a state award capped by a per-project limit rather than by basis. Also the only spec with
no QCT/DDA boost (multiplier 1.00) and a 100% LIHTC roll (applicable fraction exactly 1.0).

| Metric | Value |
|---|---|
| TDC / per unit | $15,217,123 / $380,428 |
| Eligible basis · boost · applicable fraction | $13,760,123 · 1.00 · 100% |
| Annual credit (binding: **requested**, not basis) | $950,000 |
| Credit pricing → total TC equity | $0.88 → $8,260,000 |
| Permanent loan · Year-1 DCR · min DCR | $2,204,783 · 1.016x · 1.016x (Year 1) |
| Deferred fee / total fee | $977,340 / $1,100,000 = 88.8% |
| LP IRR · LP equity multiple | 2.89% · 1.150x |
| Battery | 1 FAIL · 7 WARN · 42 PASS → **No-Go** (B7 again) |

**This spec caught a real bug.** Its 20/50 election is what surfaced the set-aside ceiling error described
in `section42-chain.md` — the model was reading the 50% threshold as a roof-wide cap on *every* LIHTC unit
and rejecting a valid structure (25% of units at ≤50% AMI, the balance at 60%) with a false FAIL. The bug
was invisible in the 40/60 and average-income specs because the two constants coincide for 40/60. Worth
remembering when adding future test coverage: the value of a test spec is the code path it exercises that
nothing else does.

## 3. Riverside Gardens Preservation — `assets/test_specs/riverside_gardens_acqrehab.json`
**4% bond acquisition/rehabilitation · 60 units · Salem, OR · average-income election · QCT/DDA boost**

The only acq/rehab spec, and the only one with a mandatory-pay soft source. Acquisition basis of $7.65M
sits in qualified basis *un-boosted* while the rehab basis is boosted — the §42(d)(5)(B) split.
Unit AMI designations of 40/50/60/70% average to ~54%.

| Metric | Value |
|---|---|
| TDC / per unit | $16,897,264 / $281,621 |
| Eligible basis (rehab, boosted 1.30) · acquisition basis (un-boosted) | $7,337,764 · $7,650,000 |
| Qualified basis → annual credit | $17,189,093 → $687,564 |
| Permanent loan · Year-1 DCR · min DCR (year) | $1,663,546 · 1.022x · 0.848x (Year 15) |
| Deferred fee / total fee | $701,888 / $1,350,000 = 52.0% |
| Bond test vs. control | 55.0% vs. 25.0% — PASS |
| Battery | 2 FAIL · 11 WARN · 41 PASS → **No-Go** (B2 minimum DCR, B7 payoff) |

The $400,000 seller carryback note is `mandatory: true` with a $36,000 annual payment — it reduces
`AVAILABLE_NOI` before the senior loan is sized, unlike the three residual-receipts sources beside it. This
is the CRITICAL error #15 case from `proforma-qc-checklist.md`, modeled correctly and worth pointing at
when explaining why mandatory and residual-receipts soft debt are not interchangeable.

## 4. Alder Grove Apartments — `assets/test_specs/alder_grove_upstream.json`
**4% bond new construction · 24 units · Corvallis, OR · upstream debt-sizing mode**

Deliberately constructed to fail. `debt.perm.sizing_mode = "upstream"` with a $1,250,000 loan carried
forward from a prior sizing run — set intentionally above what the model's own constrained-mode DCR test
would support, to exercise the `LOAN_HEADROOM` WARN (B4) that only fires in upstream mode.

| Metric | Value |
|---|---|
| TDC / per unit | $9,158,594 / $381,608 |
| Annual credit · total TC equity | $426,753 · $3,851,130 |
| Permanent loan (upstream, **not** resized) | $1,250,000 |
| Sizing DCR at that loan vs. required | **0.914x** vs. 1.15x — FAIL (B3) |
| Loan headroom | **−$256,162** — the loan exceeds supportable capacity |
| Year-1 DCR · minimum DCR | 0.812x · 0.795x |
| Post-2025 new-issuance share | **3.4%** vs. the 5% floor — 25% test NOT earned (A17 WARN) |
| Effective control threshold · bond test | snapped to **50.0%** · 73.7% — still PASS |
| Battery | 4 FAIL · 11 WARN · 37 PASS → **No-Go** |

This is what an over-levered deal looks like end to end, and it's the reference for reading B3/B4 together:
B3 says the selected loan fails the coverage test; B4 quantifies by how much. In constrained mode the model
would simply have sized the loan down to ~$994K and both would pass — upstream mode is what makes an
inherited, too-large loan visible instead of silently correcting it.

It is also the **OBBBA transition-rule demonstration**: only $300,000 of the $6.5M bond proceeds is modeled
as post-12/31/2025 issuance — 3.4% of aggregate basis, below the 5% statutory floor under P.L. 119-21 — so
the 25% threshold is not earned, `BOND_FED_EFFECTIVE` snaps the controlling threshold to 50%, and A17
flags it. The headline bond test still passes at 73.7% against 50%, which is exactly the point: the
sub-condition and the aggregate threshold are independent tests, and a deal recycling pre-2026 volume cap
can clear one while failing the other. A deal at, say, 30% bond financing in the same position would show
`BOND_STATUS = FAIL` outright — the trap a single-scalar 25% comparison cannot catch.

---

## Build-incident log

Five bugs were found and fixed by actually building and recalculating these specs rather than by reading
the code. Recorded because each represents a class of error, not a one-off.

| # | Symptom | Root cause | Guard now in place |
|---|---|---|---|
| 1 | `KeyError` at build time, 7 rows | Rollforward "beginning balance" formulas looked up their own row in the helper's dict *before* the helper had written it | Capture the row number in a local before the helper call — see `excel-conventions.md` |
| 2 | 2,010 of 5,278 formulas `#VALUE!` after recalc | `TDC_EX_INTEREST = TDC_TOTAL − interest_line` and the same shape for eligible basis: algebraically fine, but a genuine cycle in the *reference* graph | Sum the pre-interest row range directly, never reference the interest row — `construction-period.md` |
| 3 | One `#N/A` on 11 | A plain-text note string starting with `=` and a unicode minus was written by `put()` and parsed as a formula | Note strings never start with `=`; `label()` guards this but `put()` does not |
| 4 | NOI deeply negative, cascading into negative loan sizing and a $13.7M deferral | `Net rental income` summed GPR-through-vacancy then subtracted GPR *again*, erasing all revenue | Fixed formula; `PF_TIE_CHECK` would now catch a recurrence |
| 5 | C2 FAIL with a ~$400 residual on two specs | Construction-loan auto-sizing used `ROUND` (rounds to nearest, can round down) leaving the commitment below the peak draw | `ROUNDUP` — round up for a capacity constraint, always |

Bug 2 is the one worth internalizing: it produced a 38%-of-the-workbook error cascade from two formulas that
were *mathematically correct*, and no amount of re-reading the algebra would have found it. It was found by
tracing the error cascade back to its single earliest cell. When a recalc shows hundreds of errors, find the
first one in dependency order rather than triaging the list.
