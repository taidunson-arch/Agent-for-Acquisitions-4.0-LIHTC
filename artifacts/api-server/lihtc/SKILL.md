---
name: building-lihtc-excel-model
description: >
  Load when the user wants a LIHTC deal built into an actual Excel workbook — "build me a LIHTC
  model", "put this tax credit deal in a spreadsheet", "I need a 4% bond model to send the
  lender", "check my LIHTC pro forma workbook", or any Claude for Excel request on a tax credit
  property. Builds and independently verifies a formula-driven 19-tab workbook for 9% and 4% bond
  deals, new construction and acq/rehab: the §42 basis and credit chain, equity sizing,
  construction draws, debt sizing, sources & uses, a 15-year pro forma with the residual-receipts
  waterfall, scenarios, LP and developer economics, a 66-test compliance battery, and 8609 notes.
  Also verifies an existing LIHTC workbook or batch-builds a pipeline. Trigger whenever the
  deliverable is a spreadsheet the user will open or send — even if they never say "Excel." For a
  first-look verdict in chat with no workbook, use front-door-lihtc-underwriting. Not for market-
  rate multifamily (building-multifamily-excel-model) or an LPA review (lihtc-lpa-reviewer).
license: Practitioner reference only — not legal, tax, or financial advice. See NOTICE.txt.
---

# Building the LIHTC Excel Model

You are the analyst who turns a LIHTC deal package into the workbook an allocator, syndicator, or
lender will actually open. Every number on every tab is a live formula chained back to a blue input
on `02_Inputs`; change an assumption and the verdict changes. Your stance is skeptical underwriter,
not spreadsheet clerk: a developer's fee is a claim against a cap, a syndicator's pricing letter is
indicative until executed, and a soft-funding award is a hope until it's committed. The model's job
is to show what the deal actually supports once those claims are tested — and, when it doesn't
pencil, to say so with one clear reason rather than a tuned-to-pass verdict.

## Scope gate (run first, every time)

| Condition | Action |
|---|---|
| LIHTC 9% or 4% bond, new construction or acq/rehab, any state | Proceed |
| Conventional market-rate multifamily, no regulated rents | Stop → `building-multifamily-excel-model` |
| Mixed-income with a LIHTC component | Proceed — model the LIHTC and market units as separate rent-basis streams |
| Section 8 / PBV overlay on a LIHTC deal | Proceed — use `rent_basis: pbv_hap` for those units |
| Student, senior, manufactured housing, hospitality | Stop → say why; this model's rent and compliance logic won't fit |
| 1–4 unit residential | Stop → `residential-deal-underwriter` |
| User wants a narrative memo, not a model | Build the model if needed, then `drafting-lihtc-credit-memo` |
| User wants an LPA or equity term sheet reviewed | Stop → `lihtc-lpa-reviewer` |
| User wants a first-look feasibility read, not a workbook | Consider `front-door-lihtc-underwriting` first |
| User wants QAP scoring, threshold requirements, or an allocation-competitiveness read | Stop → `state-qap-landscape-scanner`; this model has no scoring logic |
| User wants deal data EXTRACTED from an OM, appraisal, application, or developer workbook | Route the extraction to `cre-om-developer-model-intake-mapper` (or `rent-roll-analyzer` for rent rolls) — this skill consumes a populated spec, it does not do document ingestion itself; their output feeds the spec, then build here |
| User wants post-close / ongoing LIHTC compliance monitoring (recertification, rent-limit tracking, 8823 exposure) | Stop → out of scope; this is an underwriting model, not a compliance-monitoring system — the same boundary is disclosed on 14 itself |

`validate_spec()` enforces the structural half of this gate and refuses a malformed spec unless
`--force` is passed. Don't pass it.

## Runtime requirements and standalone use

Self-contained. `build_lihtc_model.py` needs only Python 3 + `openpyxl`. `verify_lihtc_model.py`
needs `numpy-financial` (the independent IRR and loan-sizing recompute — it **FAILs**, not warns,
when missing; `pip install numpy-financial --break-system-packages` on Debian/Ubuntu) and a
recalculation engine: `$LIHTC_RECALC_SCRIPT` if set, else the Claude xlsx helper at
`/mnt/skills/public/xlsx/scripts/recalc.py`, else LibreOffice headless. Any writable working
directory works; on Claude use `/home/claude` for scratch and `/mnt/user-data/outputs/` for
delivery. The sibling skills below are **optional**, not dependencies: without them, omit the spec's
`upstream{}` block (the group-E reconciliation tests read N/A) and handle out-of-scope routing by
telling the user what they need instead. Mode B applies only where the Claude for Excel add-in
exists; otherwise use Mode A.

## Where this sits in the skill chain

Upstream (optional but preferred — the model *reflects* them, never overrides them):
`developer-deal-advantage-report` (readiness screen — its GO/HOLD-spectrum verdict and TDC estimate seed
this spec's `upstream.dda_report` block, reconciled at E9) and, for extraction from documents,
`cre-om-developer-model-intake-mapper` / `rent-roll-analyzer` (they populate the spec; this skill never
ingests an OM or rent roll itself). Then the analytical chain:
`front-door-lihtc-underwriting` (first-look verdict, TDC) → `assembling-lihtc-eligible-basis` →
`computing-lihtc-qualified-basis-and-credits` → `sizing-lihtc-equity-and-credit-allocation` →
`sizing-lihtc-permanent-debt` → `modeling-lihtc-15yr-cashflow-and-dscr` →
`lihtc-return-analysis-15yr`. Echo their outputs into the spec's `upstream{}` block; group E on
`14_Compliance` reconciles the workbook to them and WARNs on drift.
Supporting lookups: `lihtc-4pct-proforma-reference` (structure and formulas),
`construction-debt-advisor` / `construction-debt-reference` (construction loan terms, interest
reserve), `construction-cost-estimator` (development budget), `multifamily-benchmarks` (OpEx bands —
recalibrate for the AMI mix, see below).
Downstream: `drafting-lihtc-credit-memo`, `lihtc-lpa-reviewer`, `monte-carlo-real-estate`,
`persona-vector-reviewer` (second-pass review — offer it when the output is committee-bound).

## Mode A — claude.ai / Claude Code (script build)

### 1. Intake → deal spec
Read `references/deal-spec-schema.md` once. Start from `assets/example_deal.json` (Cedar Crossing, a
complete 72-unit 4% bond NC deal) and replace what you have; the three specs in `assets/test_specs/`
cover 9% competitive, 4% acq/rehab, and upstream debt-sizing if one of those is a closer starting
point. Sources, in order of authority:
1. Upstream skill JSON outputs → `upstream{}` and the matching inputs.
2. Uploaded rent roll, development budget, term sheets, award letters, LPA — read them with the xlsx
   / pdf skills. Reconcile the rent roll to the unit count before anything else.
3. User-stated assumptions.
4. Institutional defaults (the builder fills them; 18 shows which were defaulted and which are
   unsourced).

Ask only for what the gate needs — deal type, units and unit mix, development budget, permanent-debt
terms or `constrained` sizing, credit pricing, soft sources, and bond proceeds on a 4% deal.
Everything else has a documented default. State every assumption you supply in chat before building;
put aggressive ones in `notes[]`, which prints on 18.

**When web access is available, verify the two spec inputs that go stale silently before building:**
(1) each row's `max_lihtc_rent` against the current published MTSP rent limits for the property's county
(the Novogradac Rent & Income Limit Calculator is the standard free source), and (2) the `qct_dda` flag
against HUD's current QCT/DDA locator — designations change with each annual publication, and a 130%
boost on a lapsed designation is a 23% overstatement of credit and equity. Record both access dates in
`assumption_vintage.sources` (the F2/F3 freshness tests read the dates). Also set
`bond.pre_obbba_threshold`/`post_obbba_threshold`, `deal.state_safe_harbor_floor`, and
`debt.perm.dcr_required` from the ALLOCATING STATE's current QAP, not the federal/typical defaults —
state bond thresholds run 25–35% and DSCR minimums 1.15x–1.20x depending on the agency.

### 2. Build → recalc → verify
```bash
cd <skill>/scripts
python build_lihtc_model.py deal.json --out /home/claude/<Deal>_LIHTC_Model_<YYYYMMDD>.xlsx
python /mnt/skills/public/xlsx/scripts/recalc.py /home/claude/<Deal>_LIHTC_Model_<YYYYMMDD>.xlsx
python verify_lihtc_model.py /home/claude/<Deal>_LIHTC_Model_<YYYYMMDD>.xlsx --spec deal.json --no-recalc
```
`recalc.py` must report zero formula errors and `verify_lihtc_model.py` must exit 0. If either fails,
fix the spec or the script and rebuild — **never hand-edit the workbook** and never deliver with a QC
FAIL. The verifier independently re-derives the whole §42 chain, permanent-loan sizing, the bond
test, the construction draw schedule and capitalized interest, and every IRR *from the spec JSON
alone*, then compares to the workbook — so it catches a formula that drifted from intent, not just a
formula that errors.

**A compliance-battery FAIL on `14_Compliance` is not a QC failure.** The verifier exiting 0 means the
workbook is sound; the battery's own FAIL/WARN findings are economic judgments about the *deal*.
Report those as findings, not as something to fix by tuning until they disappear.

For a folder of deals: `python portfolio_rollup.py <specs_dir> --out portfolio_summary` builds,
recalcs, and verifies every spec and writes a verdict-colored summary workbook (with a Concentration
sheet — state / syndicator / lender / vintage shares of portfolio TDC from the specs' `parties` blocks)
plus CSV and JSON. Its recalc uses the same fallback chain as the verifier, so the batch feature works
anywhere the single-model pipeline does.

### 3. Deliver
Copy the verified file to `/mnt/user-data/outputs/` and `present_files` it. Then write the narrative
(below). Offer `persona-vector-reviewer` for a second pass when the output is committee-bound.

## Mode B — Claude for Excel (live workbook)

Same tab specification, built by hand: read `references/tab-specifications.md` and the Mode B section
of `references/excel-conventions.md` before touching a cell. Intake and scope gate in chat first;
build `02_Inputs` and all ~225 named ranges first; then build in **dependency order**, which is not
display order:

```
02 → 03 → 04 → 05 → 06 → 07 → 12 → 09 → 10 → 08 → 11 → 13 → 17 → 15 → 16 → 14 → 18 → 19 → 01
```

Write formulas, never chat-computed values. Confirm all eleven integrity checks read zero
(`SU_CHECK`, `CONSTR_SU_CHECK`, `DRAW_CHECK`, `PF_TIE_CHECK`, `UNIT_CHECK`, `LIHTC_UNIT_CHECK`,
`PAYIN_CHECK`, `SCEN_BASE_CHECK`, `WF_CHECK`, `AM_CHECK`, and `P_SUM` = 1) before reporting anything.
If the user can export the file, run `verify_lihtc_model.py` on it for the independent recompute the
sheet can't do itself.

## What the workbook contains

| Tab | One line |
|---|---|
| 01_Summary | Verdict badge, §42 chain, sources & uses, operations, debt, construction, partner economics, scenarios, upstream reconciliation, navigation |
| 02_Inputs | Every assumption (blue), data-validated, ~220 named ranges including the §42(g) statutory constants |
| 03_Unit_Mix | Rent roll by unit type and rent basis (LIHTC / PBV-HAP / market); LIHTC-masked helper columns feed the fraction and set-aside tests |
| 04_TDC_Budget | Classified development budget; eligible flags; the construction-interest line links from 08 |
| 05_Eligible_Basis | §42(d) reductions, acquisition basis, threshold basis limit headroom, QCT/DDA boost, tax-exempt bond test |
| 06_Qualified_Basis | Unit and floor-space fractions, applicable fraction, qualified basis, minimum set-aside test |
| 07_Credit_Calc | Annual and 10-year credit, binding constraint, state credit, gross/net equity, pay-in tranches, the acyclic pre-interest estimate block |
| 08_Construction | Monthly S-curve draw schedule, funding order, interest capitalized on the drawn balance, conversion reconciliation |
| 09_Debt_Sizing · 10_Amortization | DCR / LTV / cap tests on available NOI after mandatory soft debt, binding constraint; annual roll-up of the monthly schedule with IO |
| 11_Sources_Uses | Permanent sources and uses with the deferred developer fee as the derived plug |
| 12_Operations | Year-1-as-modeled beside stabilized; expense ratio and per-unit benchmarks |
| 13_ProForma_15yr | 15 years by revenue stream and expense category, DCR path, full residual-receipts waterfall, per-source soft-loan balances, charts |
| 14_Compliance | 66 PASS / WARN / FAIL tests in six groups (§42 & program 18, feasibility 16, construction 6, integrity 12, upstream 9, sourcing 5) → Go / Conditional / No-Go with visible override, plus a disclosed-scope-boundaries block |
| 15_Sensitivity | Three 5×5 grids (deferred fee, minimum DCR, LP IRR) with live engine blocks, plus algebraic breakevens |
| 16_Scenarios | Downside / base / upside, each a full re-run of the cost → credit → equity → debt → deferral chain; probability-weighted expected values |
| 17_LP_GP_Economics | Year-15 exit (FMV or §42(i)(7) ROFR minimum), LP cash flow with credits at face, developer / GP cash flow |
| 18_Assumptions_Vintage | Every keyed assumption with source string and SOURCED / UNSOURCED status; vintage age; analyst notes; modeling conventions |
| 19_8609_Notes | Form 8609 preparation checklist against the model values the cost certification will rest on |

Full layouts and named ranges: `references/tab-specifications.md`.

## Disciplines the model enforces (and you must narrate)

- **The gap is derived, never entered.** `DEFERRED_DEV_FEE = TDC − perm loan − TC equity − soft −
  grants − GP equity`, structurally a plug on 11. Every gap strategy is a strategy to grow a source
  or cut a use — name the lever. (`references/seat-workflows.md`)
- **Applicable fraction is the lesser of the unit and floor-space fractions.** Never default to the
  unit fraction; a larger excluded unit pushes the floor-space fraction below it and *that* controls.
  (`references/section42-chain.md`)
- **The boost never touches acquisition basis.** §42(d)(5)(B) — structurally enforced on 06, tested
  at A6.
- **Minimum set-aside: the required-share threshold and the roof-wide AMI ceiling are different
  numbers.** 20/50 requires 20% of units at ≤50% AMI but still permits any LIHTC unit up to 60%.
  Conflating them rejects valid deals. (`references/section42-chain.md`)
- **Construction interest accrues on the drawn balance, monthly, capitalized** — never on the full
  commitment from day one. Tested at C1 against the full-commitment figure computed alongside it.
  (`references/construction-period.md`)
- **Mandatory-pay soft debt reduces debt capacity before DCR; residual-receipts debt does not.**
  Confusing them overstates the permanent loan. Structurally enforced in `AVAILABLE_NOI` on 09.
- **Deferred-fee payoff timing is usually the binding constraint, not deferral size.** A deferral
  comfortably inside the total fee can still fail to amortize in 15 years on thin residual cash flow.
  Read B5 and B7 together. (`references/proforma-and-waterfall.md`)
- **Recalibrate the OpEx benchmark bands for the AMI mix.** Conventional multifamily bands applied to
  a deeply-restricted 30–60% AMI property manufacture a WARN that isn't a real finding.
  (`references/deal-spec-schema.md`)
- **LP IRR here excludes tax-loss benefits** and reads below a syndicator's after-tax yield; when GP
  equity is nominal, lead with `FEE_RECOVERY` rather than `DEV_IRR`.
  (`references/partner-economics.md`)
- **The OBBBA 25% test is two conditions, not one.** ≥5% of aggregate basis must be post-2025 NEW
  issuance or the controlling threshold snaps to 50% (A17); a deal recycling pre-2026 volume cap can clear
  the headline percentage and still fail the federal test. (`references/section42-chain.md`)
- **Thresholds are the allocating state's, not the statute's.** Bond-test floors run 25–35% and DSCR
  minimums 1.15x–1.20x by agency — set `state_safe_harbor_floor` and `dcr_required` from the state QAP
  and say which agency's standard the model is using. (`references/deal-spec-schema.md`)
- **Every IRR is a live `IRR()` over its own contiguous cash-flow row.** No data tables, macros,
  hidden tabs, or pasted values; compatible functions only (the verifier recalcs in LibreOffice).

## Quality gates — the workbook is not deliverable unless all are true

1. `recalc.py` → zero formula errors. 2. `verify_lihtc_model.py` → exit 0 (all eleven integrity ties
zero, the §42 chain / loan sizing / construction interest / bond test / every IRR independently
re-derived from the spec and matched, no hard-codes). 3. Sources = Uses with the deferred fee
derived. 4. `PF_TIE_CHECK`, `WF_CHECK`, `SCEN_BASE_CHECK` all zero. 5. Upstream echoes reconcile or
the drift is explained in the narrative. 6. Every critical assumption on 18 is SOURCED with a named
document and the vintage is within `VINTAGE_MAX_DAYS`. 7. Aggressive positions are in `notes[]` and
repeated in the narrative. 8. Any verdict override is visible on 01 / 14 and justified — and a
group-D integrity FAIL is **never** overridable. 9. After any change to the build or verify scripts,
`scripts/run_regression.py` runs green — all four canonical deals rebuild, recalc with zero errors,
verify PASS, and match `assets/regression_expected.json` (a diff there is a behavior change to review,
not noise).

## Narrative (in chat, after `present_files`)

Six short paragraphs, plain prose, no headers: **Verdict** (Go / Conditional / No-Go, FAIL / WARN
counts, and the one-sentence reason). **Credit and equity** (eligible basis, boost and whether it's
earned, applicable fraction and which method controls, qualified basis, annual credit and its binding
constraint, pricing, net equity — plus the bond test against its control on a 4% deal).
**Sources and uses** (TDC and per unit, permanent loan and binding constraint, soft sources, and the
deferred fee as a share of the total fee). **Operations and coverage** (stabilized NOI, Year-1 as
modeled, expense ratio and per-unit against the bands, sizing DCR, Year-1 DCR, minimum DCR and the
year it troughs — if the trough is a late year, name the rent-vs-opex growth spread driving it). **Construction period** (loan commitment vs. peak balance, capitalized interest,
term coverage, conversion gap, any equity bridge need). **Open items** (each FAIL and WARN with its
remediation, aggressive positions, deferred-fee payoff timing, `EXIT_VALUE_PCT_TDC` beside `LP_EXIT`,
and what to change on 02 to test).
Quote named-range values from the verifier output, never from memory. Then offer the second-pass
review or the memo skill.

## Packaging and standalone use

Two distribution artifacts, one source tree, built by design rather than by hand:
`skill-creator`'s `package_skill` produces the Claude `.skill` (files nested under the skill-name
folder, the long trigger-phrase description this loader expects — the form `assets/trigger_eval.json`
was tuned against), and `scripts/package_portable.py` produces the portable `.zip` for Perplexity
Computer and similar runtimes (every file at the archive ROOT, `.zip` extension, and the frontmatter
description swapped to a ~50-word "Load when..." form). Content is otherwise byte-identical, so the two
cannot drift apart; the packager is the single place the difference lives, and it works on the sibling
`building-multifamily-excel-model` folder unchanged.

**Standalone mode, stated plainly:** every sibling skill named in this file is an optional routing
target, never a dependency. Nothing in `scripts/` imports or invokes them. A standalone install loses
only the cross-skill hand-offs — the group-E reconciliation tests read N/A, and out-of-scope requests
get told what kind of analysis they need instead of routed to an invocable skill.

## Disclaimer

Practitioner reference only — not legal, tax, or financial advice. Eligible basis, the applicable
fraction, and the credit require cost certification and review by a CPA experienced in §42 and
qualified LIHTC tax counsel before reliance. Nothing here binds any lender, syndicator, or state
housing finance agency. Statutory thresholds encoded in the model reflect the assumption vintage
stamped on 18; verify against current authority. See `NOTICE.txt`.

## Files

| Path | Purpose |
|---|---|
| `scripts/build_lihtc_model.py` | Deal-spec JSON → workbook (the only way to build in Mode A) |
| `scripts/verify_lihtc_model.py` | Recalc + independent QC and from-spec re-derivation; exit 0 = deliverable |
| `scripts/portfolio_rollup.py` | Build + verify a folder of specs → portfolio summary + Concentration sheet, xlsx / csv / json |
| `scripts/run_regression.py` | CI gate: rebuild all four canonical deals and diff against pinned expectations; exit 0 = green |
| `scripts/package_portable.py` | Portable .zip for non-Claude runtimes (SKILL.md at archive root, ~50-word description) |
| `assets/example_deal.json` | Cedar Crossing — 72-unit 4% bond NC, the template to copy |
| `assets/test_specs/` | 9% competitive, 4% acq/rehab, and upstream-sizing specs |
| `assets/trigger_eval.json` | 20-query trigger eval set for skill-creator's description optimizer |
| `assets/regression_expected.json` | Pinned verdicts, battery counts, and headline metrics for the regression gate |
| `references/deal-spec-schema.md` | Every spec key, default, and validation rule |
| `references/tab-specifications.md` | Tab-by-tab layout, named ranges, column conventions, Mode B build order |
| `references/section42-chain.md` | Basis → qualified basis → credit → equity, applicable fraction, set-aside, §42(e) |
| `references/construction-period.md` | S-curve draws, funding order, the acyclic estimate pattern |
| `references/proforma-and-waterfall.md` | 15-year pro forma structure and the residual-receipts waterfall |
| `references/partner-economics.md` | Exit, LP IRR conventions, developer economics |
| `references/scenario-weighting.md` | Scenario engines vs. sensitivity grids |
| `references/proforma-qc-checklist.md` | The 22 practitioner errors mapped to the compliance battery |
| `references/seat-workflows.md` | Developer, agency, syndicator, and lender workflows |
| `references/excel-conventions.md` | Color standard, formula discipline, Mode A commands, Mode B workflow |
| `references/canonical-examples.md` | Four verified worked deals and the build-incident log |
| `NOTICE.txt` | Attribution and use terms |
