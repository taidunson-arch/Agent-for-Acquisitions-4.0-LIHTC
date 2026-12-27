# 15-year pro forma and residual-receipts waterfall

## Structure

`13_ProForma_15yr` runs Year 0 through Year 15, with a Year 16 column carrying forward NOI for the exit
valuation on 17. Revenue is modeled per stream (`GPR_LIHTC`, `GPR_HAP`, `GPR_MARKET`), each with its own
growth rate and vacancy assumption — a HAP-contract stream and a tenant-paid LIHTC stream behave differently
in practice (HUD contract rents move with OCAF or a similar mechanism; tenant-paid LIHTC rents move with
published AMI limits) and collapsing them into one blended growth rate loses that distinction. The
lease-up vacancy add-on (`operations.leaseup_vacancy_addon`) applies only in Years 1–2, on top of each
stream's stabilized vacancy — this is why Year 1 DCR is tested against a separate, lower floor (`DCR_FLOOR_Y1`)
than the 15-year minimum (`DCR_FLOOR_MIN`): a thinner Year-1 coverage from lease-up drag is expected and
different from thin coverage that persists or worsens through the hold.

NOI here (`Total operating expenses` after the management fee, minus reserves) must tie exactly to
`12_Operations`' Year-1-as-modeled figure — `PF_TIE_CHECK` is a group-D integrity check, always zero. If it
isn't, one of the two tabs has drifted from the other; check first whether a recent edit touched the
lease-up add-on or a vacancy percentage on only one of the two tabs.

## The waterfall, in priority order

```
Cash available = MAX(0, NOI − hard debt service)              (deficits are funded from the operating reserve, tracked separately)
  → LP asset management fee (due, then paid — capped at what's available)
  → GP partnership management fee (same)
  → Deferred developer fee  ⇄  residual-receipts lenders          (order set by fees.ddf_before_rr)
  → Remaining cash split LP / GP per fees.lp_cash_share
```

`fees.ddf_before_rr` (default `true`) sets whether the deferred fee is repaid ahead of residual-receipts
soft debt, or the two split available cash per `fees.rr_lender_split`. This is a real negotiated term in
the LPA and soft-funder regulatory agreements, not a modeling convenience — get it from the actual documents
rather than leaving the default in place for a live deal. Each residual-receipts soft source accrues simple
interest on its own balance and receives its pro-rata share of whatever the waterfall allocates to "RR
lenders" collectively; a mandatory-pay source is paid its scheduled debt service instead, ahead of this
waterfall entirely (it reduces available cash before the waterfall even starts, exactly like the senior
loan).

`WF_CHECK` (payouts across every priority level sum to cash available, every year) is a group-D integrity
tie. A non-zero result almost always means a priority was double-counted or a cap was applied inconsistently
between two of the waterfall's steps — check the `ddf_before_rr` branch first, since it's the one place the
formula genuinely forks.

## Deferred-fee payoff timing (B7) is usually the binding feasibility question

Across every test spec built for this skill — four deals spanning 24 to 72 units, 4% and 9%, new
construction and acquisition/rehabilitation — the single most common compliance-battery FAIL was not a
sourcing gap (the deferred fee within the total fee) but *payoff timing*: residual cash flow after debt
service, LP/GP fees, and any residual-receipts split is thin enough that a deferred balance in the
mid-to-high six or low seven figures doesn't fully amortize within 15 years, even when the deferral itself
is comfortably inside the total fee. This is a genuine, well-understood tension in deeply-restricted LIHTC
deals with modest permanent leverage — AMI-linked rent growth funds a small senior loan, and there simply
isn't much left over after debt service to retire a large deferred balance quickly. Don't read a B7 FAIL as
evidence of a broken model; read it as the finding it is, and treat it as the first thing to solve for (more
soft funding to shrink the deferred balance, or an explicit disclosure that fee recovery will be slow) before
chasing anything else in the compliance battery.
