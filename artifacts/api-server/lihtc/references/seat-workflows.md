# Seat-based workflows

This skill's default audience is the **developer/sponsor seat** — a LIHTC developer underwriting their own
deal, deciding whether it pencils and what lever closes the gap. Three other seats read the same workbook
for a different question; identify which seat the user occupies (they may state it, or it's inferable from
what they ask) and lead with that seat's priority outputs. A user can shift seats mid-session — a sponsor
stress-testing what their lender will see, an agency reviewer checking whether a developer's numbers are
defensible — pivot to match. All four seats share one workbook and one set of named ranges; a value already
on `02_Inputs` is never re-collected for a different seat.

For a market-rate deal with no LIHTC or regulated rents, route to `building-multifamily-excel-model`
instead. For a narrative credit memo or an LPA review rather than the underwriting model itself, route to
`drafting-lihtc-credit-memo` or `lihtc-lpa-reviewer`.

## Developer / sponsor (default) — "Does this deal pencil, and what's my gap?"

**Decision:** whether the deal is feasible as structured, how large the funding gap is, and which lever
closes it.

**Lead with:** `VERDICT`, then `DEFERRED_DEV_FEE` against `DEV_FEE` (the gap and whether it fits inside the
fee), then `DDF_PAYOFF_YEAR` (whether that deferral can actually be repaid, not just whether it's smaller
than the fee — see `proforma-and-waterfall.md` on why payoff timing is usually the real binding constraint,
not the deferral size itself), then `ANNUAL_CREDIT` and `PERM_LOAN` as the two big source levers.

**Interpretation rules:**
- The gap is *derived*, never entered — `DEFERRED_DEV_FEE = TDC − permanent loan − total TC equity −
  soft/public loans − grants − GP equity`. Every "gap strategy" is really a strategy to grow one of those
  sources or shrink TDC; state the lever explicitly rather than just reporting the number.
- Check `DEV_FEE` against `DEV_FEE_CAP` and `POGC_AMOUNT` against `POGC_CAP` before trusting the
  feasibility read at all — a fee or contractor markup already over its cap inflates both eligible basis and
  the deferred-fee plug simultaneously, in the same direction, which can mask a real problem or manufacture
  a false one.
- `BOOST_MULT` applies to new-construction/rehab basis only, never acquisition basis (`ACQ_BASIS`).

**Common follow-ups:** "What if pricing moves?" → `CREDIT_PRICING`, re-read `NET_EQUITY` and the plug.
"Can I take more fee?" → test toward `DEV_FEE_CAP`, watch basis and deferral move together. "Close the rest
of the gap" → walk soft sources up, re-derive `DEFERRED_DEV_FEE`. "What does my lender see?" → pivot to the
lender seat below.

## Agency / allocator reviewer — "Is this developer's self-reported number defensible?"

**Decision:** whether the compliance chain holds up as submitted, and where a reviewer would push back
before allocating credits or approving a draw.

**Lead with:** the `14_Compliance` group-A tests (§42/program) in order, then group-D integrity (these must
all read zero regardless of anything else — a non-zero integrity check means don't trust *any* number in
the submission until it's fixed), then the group-E upstream-reconciliation tests if the developer supplied
`upstream` figures from an earlier analysis to compare against.

**Interpretation rules:**
- `APPLICABLE_FRACTION` should equal `MIN(UNIT_FRACTION, FLOOR_FRACTION)` — if a submission shows the unit
  fraction alone, or shows a fraction that doesn't match either one, the basis is likely overstated; see
  `section42-chain.md` for the mixed-unit-size case this specifically catches.
- `SETASIDE_STATUS` — verify the election, the *actual* per-unit AMI designations against the correct
  roof-wide ceiling (60% for 20/50 and 40/60, 80% only for average income — see `section42-chain.md` for the
  distinction that's easy to get backwards), and the minimum-share test against the elected threshold, not
  against "any LIHTC unit at all."
- `BOND_TEST_PCT` vs `BOND_CONTROL` (4% deals) — confirm `OBBBA_STATUS` actually matches the bond issuance
  date being represented, and check `BOND_NEW_ISSUE_OK` (A17): the 25% threshold applies only when ≥5% of
  aggregate basis is post-2025 NEW issuance, so a submission claiming 25% on recycled pre-2026 volume cap
  is being held to the wrong threshold — the model snaps the control to 50% automatically, and the
  submission's own sizing likely didn't.
- A `verdict_override` from the developer is visible and disclosed on `01_Summary`/`14_Compliance`, never
  silently substituted for the model's own verdict — if one is present, read the stated reason before
  accepting or rejecting it, and note that it can never override a group-D integrity FAIL.

**Common follow-ups:** "Re-run the bond test at the developer's new bond size" → update `bond.proceeds` in
the spec, re-read `BOND_TEST_PCT`. "Is the rehab real or cosmetic?" → `A11`/`A12` (the per-unit and
percentage-of-acquisition-basis minimums; the acq/rehab test spec in `canonical-examples.md` shows how thin
a rehab can be while still clearing both). "What's this deal's actual risk, not just its compliance status?"
→ the group-B feasibility tests and the sensitivity/scenario tabs.

## Syndicator / investor — "Is the basis and credit real, and does the deal support my pricing?"

**Decision:** whether to invest, and at what price.

**Lead with:** `ELIGIBLE_BASIS` and `BOOSTED_ELIGIBLE` (is the boost genuinely earned — `A5`/`A6`), then
`QUALIFIED_BASIS` and `ANNUAL_CREDIT` (is the credit capped by basis, by a requested amount, or by a project
cap — the binding constraint is disclosed, not just the resulting number), then `LP_IRR` and `LP_EM` against
`LP_IRR_HURDLE`/`LP_EM_HURDLE`, then `CREDIT_COVERAGE` as an independent cross-check (see
`partner-economics.md` — a coverage ratio near 1.0x is a pricing problem worth investigating directly).

**Interpretation rules:**
- `LP_IRR` excludes tax-loss/depreciation benefits — it will read below what an actual after-tax syndicator
  yield would show. That's intentional (see `partner-economics.md`); don't mistake it for the full picture,
  but don't discount the number either — it's the right one for comparing deals on a consistent basis.
- Any post-closing basis or credit adjuster (a cost-certification haircut, an audit finding) flows through
  `QUALIFIED_BASIS → ANNUAL_CREDIT → NET_EQUITY` — model it as a basis or credit reduction and re-read
  equity from there, not as a direct equity adjustment.

**Common follow-ups:** "What's the credit if basis gets cut X% at cost cert?" → reduce eligible basis,
follow the chain to `TEN_YEAR_CREDIT`. "What does the lender's loan look like?" → pivot to the lender seat.

## Lender — "What can this deal support, and is the sizing defensible?"

**Decision:** how much permanent debt the deal supports, and whether the developer's requested amount (if
in `upstream` mode) is within that capacity.

**Lead with:** `MAX_LOAN` and `BINDING_CONSTRAINT` (which test is actually limiting the loan — DCR, LTV, or
a hard cap), then `DCR_SIZING` against `DCR_REQUIRED`, then — critically, if `PERM_SIZING_MODE = upstream`
— `LOAN_HEADROOM` (`B4`), which is the one test that only fires meaningfully in upstream mode: it flags when
a developer-supplied loan amount exceeds what the model's own constrained-mode sizing would independently
support.

**Interpretation rules:**
- Mandatory-pay soft debt reduces `AVAILABLE_NOI` *before* the senior loan is sized — a deal with a seller
  carryback or other mandatory-pay junior debt will support a meaningfully smaller senior loan than the same
  NOI would suggest on its own; confirm which soft sources in the spec are actually mandatory before
  accepting a sizing conclusion.
- `LOAN_BALANCE_Y15` and whether `PERM_TERM` matures inside the 15-year compliance period (`B16`) both
  matter for exit modeling on 17 — a loan that balloons before Year 15 needs a refinance the model doesn't
  independently size.

**Common follow-ups:** "What if the requested loan is above what DCR supports?" → read `LOAN_HEADROOM`
directly; a negative value is the gap between requested and supportable. "How does the construction loan
compare?" → `CONSTR_LOAN` and `PEAK_CONSTR_BALANCE` on 08, distinct from the permanent loan entirely.
