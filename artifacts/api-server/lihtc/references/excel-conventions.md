# Excel conventions — styling, formulas, and the two ways to build this model

## Institutional color standard
| Role | Font | Fill | Where |
|---|---|---|---|
| Input | blue `0070C0`, Arial 10 | light blue `DEEAF6` | 02 (all), unit-mix and budget rows on 03/04, source strings on 18 |
| Formula | black | none | everything else |
| Cross-sheet link | green `008000` | none | any cell whose formula is only a reference to another tab / named range |
| Headline output | bold | light green `E2EFDA` | verdict, annual credit, net equity, DCR, DDF %, LP IRR |
| Flag | bold red `C00000` | red `FCE4D6` (conditional) | FAIL statuses, integrity-check non-zero, override banner |
| Section header | white bold | navy `1F3864` | section bands |
| Sub-section | bold | grey `D9E1F2` | sub-bands, year headers |
| Base-case cell (15) | — | gold | the zero-step cell in each sensitivity grid |

Number formats: `$#,##0` currency · `0.00%` rates and coverage-adjacent percentages · `0.0%` growth/vacancy ·
`0.00"x"` DCR and equity multiple · `0.0000` credit pricing and applicable percentage (4dp — a $0.01 pricing
error on a $12M ten-year credit stream is a $120K equity swing) · integer for units and months. Freeze panes
at the first data row and the label column on every tab. No hidden rows/columns/tabs, no merged cells inside
tables, column widths wide enough that nothing shows `####`.

## Formula discipline
- Every assumption lives on 02 as a named range in `UPPER_SNAKE_CASE`. Formulas reference names, never
  `'02_Inputs'!$C$17`. Names must not look like cell references (`ANNUAL_DS`, not `DS10`).
- No hard-coded numbers on calculation tabs except structural constants (12 months, the month/year index
  columns) — `verify_lihtc_model.py`'s hardcode scan flags anything else.
- Compatible functions only: `SUM`, `SUMIF`, `SUMPRODUCT`, `INDEX`/`MATCH`, `IF`/`IFERROR`/`AND`/`OR`,
  `MIN`/`MAX`, `PMT`, `IRR`, `COUNTIF`, `TEXT`, `TRIM`, `ROUNDUP`/`ROUND`. **Never** `XLOOKUP`, `FILTER`,
  `LET`, `LAMBDA`, dynamic arrays, data tables, macros, external links, or volatile `INDIRECT`/`OFFSET`.
- `INDEX(range, 1, n)` with the explicit row argument — LibreOffice's recalc (used for verification) is
  strict about it. Quote every sheet name in a cross-tab reference (`'13_ProForma_15yr'!D30`) — every tab
  name here starts with a digit, so an unquoted reference is a parse error, not a warning.
- Guard every division (`IF(x>0,a/x,0)`) and every IRR (`IFERROR(IRR(rng,0.05),"n/a")`).
- Text labels never start with `=`, `+`, `-`, or `@` — including in cell **comments/notes**, not just cell
  values. A plain-text note that happens to start with a unicode minus sign or an "=" gets silently written
  as a formula by openpyxl and breaks on recalc; the `label()` helper guards this with a zero-width-space
  prefix, but `put()`-based note/comment text does not — write note strings accordingly (see the incident
  log in `canonical-examples.md`).
- **Never build a "total minus its own component" formula where the component is itself derived from the
  total.** `TDC_EX_INTEREST = SUM(pre-interest rows only)`, never `TDC_TOTAL − interest_line` — even though
  the two are algebraically identical, the second form makes `TDC_TOTAL` (which structurally sums the
  interest row) and the interest calculation (which reads `TDC_EX_INTEREST`) mutually referential in the
  spreadsheet's *reference graph*, which Excel/LibreOffice flags as a circular reference regardless of the
  algebra. This bit twice in the same build (`TDC_EX_INTEREST`, `ELIGIBLE_EX_INTEREST`) before being fixed
  by summing the pre-interest range directly. See `construction-period.md` for the full acyclic-estimate
  pattern this protects.
- **Rollforward "beginning balance" rows are a common self-reference trap when built through a shared
  row-writing helper** (the `row()`/`series()`/`srow()` closures used throughout this script). The helper
  sets `R[key] = row_number` only *after* writing every column of that row — so a formula inside the same
  row's own lambda that tries to look up `R[key]` (to find its own ending-balance row two or three rows
  below) throws `KeyError`, because the entry doesn't exist yet at that point in the call. Capture the row
  number in a local variable *before* calling the helper (`eq_bop_row = r`) and reference that instead of
  the not-yet-populated dict entry.

## Mode A — script (any runtime with Python 3, openpyxl, numpy-financial, and LibreOffice)
```
python scripts/build_lihtc_model.py deal.json --out <workdir>/<Deal>_LIHTC_Model.xlsx
python scripts/verify_lihtc_model.py <workdir>/<Deal>_LIHTC_Model.xlsx --spec deal.json   # recalcs, then checks; exit 0 = deliverable
```
`verify_lihtc_model.py` recalculates first — with `$LIHTC_RECALC_SCRIPT` if set, else the Claude xlsx helper
(`/mnt/skills/public/xlsx/scripts/recalc.py`) if present, else LibreOffice headless — and re-saves the file
with cached values so Excel opens it fully populated. Pass `--no-recalc` only if the file was just
recalculated. It **exits non-zero** on any group-D integrity FAIL or formula error, and separately reports
the compliance battery's own FAIL/WARN findings (which are economic judgments, not QC failures — a FAIL
there does not mean the workbook is broken; see `proforma-qc-checklist.md`). It also **FAILs** if
`numpy-financial` is missing (`pip install numpy-financial --break-system-packages` on Debian/Ubuntu)
because the independent IRR and permanent-loan-sizing recompute is the point of running it at all. On
Claude, work in `/home/claude`, copy the final file to `/mnt/user-data/outputs/`, and `present_files` it;
elsewhere deliver from the platform's output folder.

For a folder of deals, `scripts/portfolio_rollup.py <specs_dir>` builds, recalcs, and verifies every
`*.json` spec in the folder and produces `portfolio_summary.xlsx/.csv/.json` — one row per deal, sorted by
deferred-fee severity, verdict-colored, plus a Concentration sheet (state / syndicator / lender / vintage /
deal-type shares of portfolio TDC, flagged at ≥40% by default). Recalculation shares the verifier's exact
resolution chain — `$LIHTC_RECALC_SCRIPT`, then the Claude helper, then LibreOffice headless — so the batch
feature works on any runtime the single-model verifier works on. A spec that fails to build still gets a
row (status `ERROR`) rather than silently vanishing from the rollup.

**After ANY change to the build or verify scripts, run the regression gate before trusting anything:**
```
python scripts/run_regression.py            # exit 0 = all four canonical deals rebuild, recalc clean,
                                            # verify PASS, and match assets/regression_expected.json
python scripts/run_regression.py --update   # re-pin expectations — the diff IS the behavior change
```
The build-incident log exists because formula-level regressions are caught only by an actual
build→recalc→verify cycle; this makes that cycle one command.

## Mode B — Claude for Excel (live workbook)
The user is in the sidebar with a workbook open. The same tab specification applies; build tabs in
**dependency order**, not display order — the two differ, and building out of dependency order means
writing formulas that reference names which don't exist yet:

```
02 → 03 → 04 → 05 → 06 → 07 → 12 → 09 → 10 → 08 → 11 → 13 → 17 → 15 → 16 → 14 → 18 → 19 → 01
```

Operations (12) is built *before* debt sizing (09) and construction (08) — permanent debt sizing needs
stabilized NOI, and the construction module's acyclic pre-interest estimate needs the permanent loan amount.
Construction (08) is built *after* amortization (10) and *before* sources & uses (11) — S&U needs the
construction-interest figure to compute `TDC_TOTAL`. Compliance (14) is built last among the analytical
tabs because it reads named ranges from all eighteen others.

1. **Intake in chat first.** Collect the deal-spec fields (or read them from a tab the user already has
   open) and echo the assumptions back before writing a single cell. Apply the same scope gate as Mode A —
   route a pure market-rate deal to `building-multifamily-excel-model` and a memo/LPA request to
   `drafting-lihtc-credit-memo`/`lihtc-lpa-reviewer` instead of building here.
2. **Build 02 first, one section at a time**, and create every named range as you go (the add-in's naming
   operation). All ~220 named ranges on 02 must exist before any downstream tab can reference them.
3. Write **formulas**, never values computed in chat. If the add-in returns a formula error, fix the
   formula — never paste in the number you calculated by hand instead.
4. Apply the color standard with cell-formatting operations after each tab; add DCR/status/verdict
   conditional formats on 13, 14, 01. Charts are optional in Mode B.
5. **Verify in the sheet** before reporting anything: `SU_CHECK`, `CONSTR_SU_CHECK`, `DRAW_CHECK`,
   `PF_TIE_CHECK`, `UNIT_CHECK`, `LIHTC_UNIT_CHECK`, `PAYIN_CHECK`, `P_SUM`, `SCEN_BASE_CHECK`, `WF_CHECK`,
   and `AM_CHECK` must all read exactly zero (`P_SUM` = 1). These are pure identities — any non-zero result
   is a formula bug, not an economic judgment call, and the deal-level verdict is not trustworthy until
   they're clean. If the user can export the file, run `verify_lihtc_model.py` on it afterward for the
   independent §42-chain and IRR recompute, which the sheet itself can't do.
6. Report the same narrative Mode A would (verdict, drivers, open flags, where to look on the sheet). Never
   claim a number the workbook doesn't actually show.

## Naming and delivery
File name `<DealName>_LIHTC_Model_<YYYYMMDD>.xlsx`. Title row on every tab: `NN · Name — one-line purpose`
plus an italic sub-line explaining conventions specific to that tab. The 01 header shows deal, sponsor,
state, deal type, unit count, placed-in-service date, assumption vintage, and analyst, so a printed page is
self-identifying without the rest of the workbook.
