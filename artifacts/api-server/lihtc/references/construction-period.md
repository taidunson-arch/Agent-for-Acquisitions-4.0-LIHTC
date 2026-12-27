# Construction-period financing

## Why this tab is acyclic by design, not by accident

The construction loan's peak balance depends on how much of each month's draw is covered by equity and soft
funds before the loan has to fund the residual. How much equity is available depends on the total tax
credit equity, which depends on qualified basis, which — for the *real*, final eligible basis on
`05_Eligible_Basis` — includes capitalized construction-period interest. That interest is what
`08_Construction` is trying to compute. Naively, that's circular: interest → basis → credit → equity →
how much of the draw the loan has to fund → interest.

The break: `08_Construction` never reads the real, final `TOTAL_TC_EQUITY`. It reads a parallel
**pre-interest estimate chain** — `ELIGIBLE_EX_INTEREST → ... → TOTAL_EQUITY_EST → EQUITY_AT_CLOSE_EST` —
built from the *ex-interest* eligible-basis subtotal, which by construction never touches the interest
figure. The real chain (05 → 06 → 07's `ELIGIBLE_BASIS`/`QUALIFIED_BASIS`/`TOTAL_TC_EQUITY`, which correctly
*does* include interest) feeds everything downstream of construction — sources & uses, the pro forma, the
LP/GP waterfall — but nothing in that real chain feeds back into 08. That's the whole trick: two parallel
computations of "how much equity is there," one acyclic estimate that only 08 uses, one real number that
everything after 08 uses.

**The trap this doesn't fully protect against**: summing a total that *structurally includes* the interest
line, then subtracting that same line back out, still creates a circular reference in Excel/LibreOffice's
reference graph even though the algebra cancels — because the total's SUM range includes the interest cell,
and the interest cell's formula chain reads the "ex-interest" result. This shipped twice
(`TDC_EX_INTEREST`, `ELIGIBLE_EX_INTEREST`) before being fixed by summing the pre-interest row range
*directly* — never referencing the interest row at all, rather than summing-then-subtracting it. See the
formula-discipline section of `excel-conventions.md` for the general rule this is an instance of, and
`canonical-examples.md` for the incident log.

The disclosed conversion-gap check (C6 on 14) exists precisely because this is an *estimate*: the acyclic
chain and the real chain will not agree exactly, and the gap between the equity used to fund draws and the
final closing-tranche size is disclosed rather than hidden. A gap under ~2% of the closing tranche is
normal; a larger one usually means interest is an unusually large share of eligible basis (a long
construction period, a high rate, or a large loan relative to TDC) and is worth a second look, not
necessarily a bug.

## The monthly draw schedule

Cash costs (`TDC_EX_INTEREST` minus the pre-interest deferred-fee estimate, floored at the fee itself —
never negative) are drawn across `construction.construction_months` using a logistic S-curve
(`construction.s_curve_steepness`; 0 ≈ straight-line). Each month's draw is funded in a fixed order:

1. **Closing equity pool** — the closing-phase tranche of the pre-interest equity estimate, available from
   month 1.
2. **Soft/public/GP pool** — `soft_at_closing_pct × (soft loans + grants + GP equity)`, also available from
   month 1 by default (soft funds are conventionally drawn early, pari passu with or ahead of the
   construction loan).
3. **Construction loan** — funds whatever's left after (1) and (2) are exhausted for that month, only
   through `construction.term_months`.

Interest accrues monthly on the **loan's drawn balance only** (`bal_bop × rate / 12`) and is capitalized —
added to the balance, not paid current. This is the single most common real-world pro forma error this
model exists to prevent: computing interest on the *full loan commitment* from day one, rather than the
balance actually drawn each month, materially overstates both interest and eligible basis. On a mid-sized
deal the difference between the two methods is commonly six figures. `14_Compliance` tests this directly
(C1: drawn-balance interest must be below the full-commitment figure; the full-commitment comparison is
computed alongside the real schedule specifically so the two can be checked against each other) and
separately checks the construction loan's peak balance never exceeds its commitment (C2).

**Commitment sizing.** When `construction.loan_amount` is 0 (auto-size), the commitment is
`ROUNDUP(peak balance, -3)` — rounded *up* to the nearest $1,000, not to the nearest. An earlier version
used `ROUND`, which rounds to nearest and can round *down*, occasionally leaving the commitment a few
hundred dollars below the actual peak draw — a real, if small, under-sizing that C2 correctly caught. Round
up for a commitment; round-to-nearest is fine for a display figure, never for a capacity constraint.

## Reading the results

`CONSTR_SU_CHECK` (construction-period sources = uses) and `DRAW_CHECK` (the schedule fully draws the cash
costs inside the grid) are group-D integrity ties — always exactly zero, never a judgment call. If either
is non-zero, the construction module has a formula bug, not a financing problem; check
`construction_months ≤ term_months` first (a common spec mistake — draws scheduled past the loan's term to
conversion are silently unfunded) before assuming the build script itself is broken.
