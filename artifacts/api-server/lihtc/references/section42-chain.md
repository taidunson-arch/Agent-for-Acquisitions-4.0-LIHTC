# The §42 chain — eligible basis → qualified basis → credit → equity

## The chain, in order

```
ELIGIBLE_FROM_BUDGET   = sum of budget lines flagged eligible=1 (incl. construction interest, once known)
ELIGIBLE_BASIS         = ELIGIBLE_FROM_BUDGET − federal_grant_reduction − htc_basis_reduction − nqnr_reduction
ACQ_BASIS              = ACQ_BUILDING budget total, if deal_type is an acq/rehab type, else 0
BOOSTED_ELIGIBLE        = ELIGIBLE_BASIS × BOOST_MULT        (boost is NEVER applied to ACQ_BASIS — §42(d)(5)(B))
APPLICABLE_FRACTION     = MIN(unit fraction, floor-space fraction)     (never default to unit fraction alone)
QB_NCREHAB              = BOOSTED_ELIGIBLE × APPLICABLE_FRACTION
QB_ACQ                  = ACQ_BASIS × APPLICABLE_FRACTION
QUALIFIED_BASIS         = QB_NCREHAB + QB_ACQ
CREDIT_QB_NCREHAB        = QB_NCREHAB × APPLICABLE_PCT              (4% floor, or the floating 9% rate)
CREDIT_QB_ACQ            = QB_ACQ × APPLICABLE_PCT_ACQ               (the acquisition rate — 4% floor in practice)
CREDIT_QB_TOTAL          = CREDIT_QB_NCREHAB + CREDIT_QB_ACQ
ANNUAL_CREDIT            = MIN(CREDIT_QB_TOTAL, credit_requested if set, credit_cap_project if set)
TEN_YEAR_CREDIT          = ANNUAL_CREDIT × 10
GROSS_EQUITY             = TEN_YEAR_CREDIT × CREDIT_PRICING
NET_EQUITY               = GROSS_EQUITY − investor_adjustments
TOTAL_TC_EQUITY          = NET_EQUITY + STATE_EQUITY   (0 unless credit.state_credit.enabled)
```

Every step is on `05_Eligible_Basis`, `06_Qualified_Basis`, or `07_Credit_Calc` — see
`tab-specifications.md` for exact named ranges. `verify_lihtc_model.py` independently re-derives this
entire chain from the spec JSON alone (not from the workbook's own formulas) and checks every intermediate
value to the penny; if you're debugging a credit or equity number that looks wrong, run it first.

## Applicable fraction: never default to the unit fraction

`APPLICABLE_FRACTION = MIN(LIHTC_units / total_units, LIHTC_SF / total_SF)`. Defaulting to the unit fraction
alone overstates qualified basis whenever the LIHTC-designated units are smaller, on average, than the
excluded units — a market or manager unit that's larger than the LIHTC units (common when the sole
non-restricted unit is a 2BR manager's unit in an otherwise small-unit building) will push the floor-space
fraction below the unit fraction, and the floor-space fraction controls. Cedar Crossing's canonical example
is a deliberate demonstration of this: unit fraction 98.6%, floor-space fraction 98.4% — small, but the
floor-space fraction is the one that governs, and a model that skips computing it silently overstates the
credit by a small but real amount on every deal with a mixed-size excluded unit.

## Minimum set-aside: the ceiling is not the same as the threshold

This is a genuine bug that shipped and was caught during test-spec development, worth understanding so it
isn't reintroduced. §42(g)(1) offers three elections:

| Election | Minimum share of units required | AMI ceiling on the **required** share | AMI ceiling on **any** LIHTC unit |
|---|---|---|---|
| 20/50 | 20% | 50% | **60%** — not 50% |
| 40/60 | 40% | 60% | 60% |
| Average income | 40% | — (average test instead) | 80% per unit, average ≤ 60% |

The failure mode: a first draft of `SETASIDE_STATUS` reused the *same* constant (`SA_2050_AMI = 0.50`) both
as (a) the ceiling the required 20% of units must clear, which is correct, and (b) the ceiling for *every*
LIHTC unit on the roll, which is wrong — it caused the model to reject a textbook-valid 20/50 structure (25%
of units at ≤50% AMI, the rest at 60% AMI, both entirely permitted) with a false FAIL. The two concepts
share a number only by coincidence for the 40/60 election, which is exactly why the bug didn't surface until
a 20/50 test spec was written.

The fix, and the correct model: `SA_MAX_AMI` (the roof-wide ceiling) is **60% for both 20/50 and 40/60**,
and only 80% for average income — it does not vary between 20/50 and 40/60. Separately, `SA_UNIT_PCT` (the
share being tested against the required minimum) is computed as the share of units whose *individual* AMI
designation is at or below the election's specific lower threshold (50% for 20/50, 60% for 40/60) — not the
share of units that are LIHTC-designated *at all*, which is a different and usually much larger number that
would make the minimum-share test pass almost trivially. Average income keeps the simpler "any
LIHTC-designated unit counts" interpretation for its 40% share test, since that election's real discipline
is the *average* AMI test, computed separately.

If you ever need to re-derive this by hand: count units at or below the threshold AMI, divide by total
units, compare to the required share; separately, take the single highest individual AMI designation among
LIHTC units and compare to the roof-wide ceiling. Two independent checks, not one.

## Acquisition/rehabilitation minimums (§42(e))

For `9_pct_acq_rehab` / `4_pct_bond_acq_rehab` deal types only (`IS_ACQ_REHAB = 1`): rehabilitation
expenditures must clear the **greater of** a per-unit floor (`ELIGIBLE_PER_UNIT ≥ MIN_REHAB_PU`, tests A11)
and a percentage-of-acquisition-basis floor (`REHAB_PCT_OF_ACQ ≥ MIN_REHAB_PCT`, tests A12). Both read N/A
on a new-construction deal type. The Riverside Gardens test spec deliberately sets rehab spend well above
both floors (~91% of acquisition basis against a 10% minimum) — a genuinely thin rehab that just clears the
percentage floor but not the per-unit floor (or vice versa) is exactly the case these two independent tests
exist to catch, since either one alone can pass a rehab that shouldn't qualify.

## Applicable percentage and OBBBA

`APPLICABLE_PCT` defaults to 0.04 for any 4% deal type (the fixed-rate floor under the Consolidated
Appropriations Act, 2021, for bond-financed and qualifying acquisition/rehab basis) and 0.09 for 9%
deal types (the floating rate, which moves monthly — set it explicitly from the current IRS rate notice
rather than relying on the default for a live deal). `OBBBA_STATUS` and `OBBBA_BOND_YEAR` together select
which bond-issuance threshold nominally applies (50% pre-OBBBA, 25% post).

**The 25% threshold has a second, independent condition — and it's the 2026–27 transition trap.**
Under P.L. 119-21, a post-2025 placed-in-service date alone does not earn the 25% test: **at least 5% of
aggregate basis must be financed by bonds newly issued after 12/31/2025.** Drawing down recycled pre-2026
volume-cap allocation does not count. The model implements this as `BOND_NEW_ISSUE_PCT`
(`BOND_PROCEEDS_POST2025 ÷ the same denominator as the main test`) and snaps the effective federal
threshold (`BOND_FED_EFFECTIVE`) back to 50% whenever the sub-condition fails, so `BOND_CONTROL` and the
headline bond test (A10) are always judged against the threshold the deal has actually earned; A17
separately flags the unearned case. The two tests are genuinely independent — a deal can clear 30% of
aggregate basis in bond proceeds and still fail the federal test if none of that financing was newly
issued, and conversely can fail A17 while comfortably clearing the 50% test it's been snapped back to
(the Alder Grove canonical example demonstrates exactly this). The spec default assumes all-new issuance
on a post-OBBBA deal (`bond.proceeds_post_2025` defaults to the full proceeds), which is right for a
typical new deal; **set it explicitly the moment any recycled allocation enters the structure.**

Several state HFAs also run effective thresholds above the federal floor (Connecticut 28%, Georgia 30%,
Iowa 35% as of 2026) — `deal.state_safe_harbor_floor` feeds `BOND_CONTROL` as MAX(effective federal,
state), so set it from the allocating state's policy, not the statute. See `construction-period.md` for
the bond test itself, which lives structurally on 05 but depends on the aggregate-basis figure assembled
on 04.

## Known scope boundaries — what the model tests once and then stops testing

Three §42-adjacent constraints are evaluated against Year-1 inputs and then held or escalated without
their constraint re-applied. None is a formula bug; all three are deliberate scope limits, and all three
matter when reading a 15-year projection.

**Rent ceilings: Year-1 exact, Years 2–15 projected.** `RENT_OVER_COUNT` (test A9) compares each row's
input gross rent to its `max_lihtc_rent` — exact, against the published limit. Beyond Year 1, test A18
projects both sides forward: modeled rents at `RENT_GROWTH`, the limits at `G_RENT_LIMIT`, with a
closed-form first-breach year per unit type (03 column W: `t = 2 + INT(ln(max/gross) ÷
ln((1+g_rent)/(1+g_limit)))`; equal rent at Year 1 is compliant, equal growth rates never breach). On
Cedar Crossing, a limit-growth assumption just 50bps under rent growth puts the 1BR ceiling breach at
Year 14 — inside the compliance period — against a 6.9% Year-1 headroom on the 2BR and 37.5% total rent
compounding. **The projection is a trend assumption, not the published limits**: MTSP limits are
republished annually and can move differently in any given year, so A18 answers "do these growth
assumptions ever collide," not "will 2031's actual limit permit 2031's actual rent." The default sets
limit growth equal to rent growth (no breach by construction) — deliberately conservative in neither
direction; set `G_RENT_LIMIT` below rent growth when the market view is that rents will press the limits.

**The applicable fraction is a single scalar.** It is computed once on 06 and consumed by the credit
chain; no test detects the AF decline over the compliance period that would trigger recapture under
§42(j). Recapture modeling is out of scope — but "out of scope" is different from "tested and clean," and
a reviewer relying on this workbook should know which one applies.

**Tenant utility allowances do not escalate.** Column G on `03_Unit_Mix` is a static input, and net rent
grows only because gross rent does — which implicitly assumes the UA rises at exactly the same rate as the
gross rent limit. In practice UA frequently rises faster than AMI-linked limits, compressing net rent and
NOI in a way this model won't show. (The escalated `OPEX_UTILITIES` line is owner-paid utilities, a
different item entirely — don't mistake one for the other.)
