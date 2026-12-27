# Partner economics — exit, LP and developer/GP returns

## Exit (Year 15)

`exit.scenario` selects between an FMV sale (`gross exit value = forward Year-16 NOI ÷ exit cap rate`, less
selling costs) and the §42(i)(7) minimum ROFR price (permanent loan balance + soft-loan balances + unpaid
deferred fee + any modeled exit tax liability — the statutory floor a nonprofit right-of-first-refusal
purchaser can pay). Net exit proceeds after retiring the permanent loan, soft-loan balances, and any unpaid
deferred fee are split LP/GP per `fees.lp_exit_share`.

**The exit cap must be a restricted-asset cap.** The extended use agreement runs a minimum of 30 years,
so a Year-15 buyer acquires a still-rent-restricted property — not an asset that can be repositioned to
market. The model applies whatever `exit.exit_cap_rate` you give it and does *not* adjust for the
encumbrance, so supplying a conventional market cap rate silently values the property as if unrestricted
and overstates `NET_EXIT_PROCEEDS`, `LP_EXIT`, and `LP_IRR` together. Source the cap from restricted-rent
comparable sales, and for a deal with a nonprofit general partner consider `exit.scenario = "rofr_min"`
instead, which prices the exit at the §42(i)(7) statutory floor rather than at a cap rate at all. Watch
`EXIT_VALUE_PCT_TDC` as the sanity check — on a deeply-subsidized deal it commonly lands in the 10–25%
range, and a figure near or above conventional levels usually means an unrestricted cap rate slipped in.

## LP cash flow and LP IRR

LP cash flow is pay-in tranches (outflows, per `credit.pay_in_tranches`) against federal credits **at face
value**, state credits (if any), LP cash distributions from the waterfall, and the LP's exit share — all in
one IRR-ready row on `17_LP_GP_Economics`. **Credits at face value, not the syndicator's after-tax
treatment**: this model excludes depreciation and other tax-loss benefits entirely, so `LP_IRR` reads
meaningfully *below* what an actual syndicator would report as their yield to their own investors. Don't
present `LP_IRR` as "the deal's LP return" without that caveat attached — it's a real, useful, and
comparable-across-deals metric, but it isn't the number a syndicator's own underwriting would show.

## Developer/GP cash flow and why `DEV_IRR` can look strange

Developer/GP cash flow is nominal GP equity contributed (often a token few hundred to few thousand dollars
per unit, or even less) against the cash developer fee, deferred-fee repayments, GP partnership fees, GP
cash distributions, and the GP's exit share. When GP equity is nominal — the normal case in LIHTC, where the
GP's economic stake is overwhelmingly fee income rather than capital at risk — `DEV_IRR` can compute to
triple digits or more. That isn't a bug; it's IRR doing exactly what IRR does with a tiny denominator and
a large, fee-driven numerator. It also isn't a meaningful comparison point between deals with different GP
equity conventions. For interpreting the developer's actual economics, `FEE_RECOVERY` (cash fee plus
deferred-fee repayments received over 15 years, as a share of the total fee) is the more legible number —
it answers "how much of what I was promised did I actually collect," which is the question a developer
sponsor is usually actually asking, without the denominator distortion. Report both, but lead with
`FEE_RECOVERY` when GP equity is nominal (`GP_EQUITY` under a few thousand dollars per unit is the practical
threshold).

## Credit coverage

`CREDIT_COVERAGE` (total credits delivered over ten years ÷ total LP contributions) is a useful cross-check
independent of the IRR mechanics — it should run comfortably above 1.0x; a number close to or below 1.0x
means the LP is paying close to face value for the credit stream alone, before any cash distributions or
exit proceeds, which is a pricing or basis problem worth investigating directly rather than through IRR.
