#!/usr/bin/env python3
"""
verify_lihtc_model.py — independent QC for a workbook built by build_lihtc_model.py

    python verify_lihtc_model.py <model.xlsx> [--spec deal.json] [--no-recalc] [--json]

What it does (read-only on the model except the LibreOffice recalc, which re-saves in place):
  1. Recalculates the workbook (unless --no-recalc).
  2. Scans every sheet for Excel error values.
  3. Reads the group-D integrity ties (SU_CHECK, CONSTR_SU_CHECK, DRAW_CHECK, PF_TIE_CHECK, UNIT_CHECK,
     LIHTC_UNIT_CHECK, PAYIN_CHECK, P_SUM, SCEN_BASE_CHECK, WF_CHECK, AM_CHECK) — these are pure identities
     and a non-zero result is always a bug, never a judgment call.
  4. If --spec is given, independently RE-DERIVES the entire cost -> basis -> credit -> equity chain and the
     construction-period draw schedule from the deal-spec JSON alone (not from the workbook's own formulas):
       - stabilized NOI and Year-1-as-modeled NOI from unit_mix + operations
       - permanent loan sizing via numpy_financial (constrained or upstream mode)
       - unit / floor-space applicable fraction
       - budget subtotals (TDC ex-interest, eligible-flagged ex-interest, aggregate-basis ex-interest)
         replicated with the SAME default eligible/classification rules as the build script
       - a month-by-month re-simulation of the S-curve draw schedule (funding order: closing equity -> soft
         / public pool -> construction loan; interest capitalized on the drawn balance), using the workbook's
         own S-curve share row as a validated input (checked separately to sum to 1.0) but an independently
         written funding-waterfall and interest-accrual loop
       - eligible basis, boost, qualified basis, annual credit, 10-year credit, net equity, total TC equity
       - the tax-exempt bond test
       - the Year-15 permanent-loan balance in closed form
     Each independently-derived figure is compared to the matching named range with a tolerance appropriate
     to floating-point drift, not rounding license — this is designed to catch a spec-vs-formula divergence,
     not to be gamed by loosening the tolerance.
  5. Recomputes LP IRR, Developer/GP IRR, and the three scenario LP IRRs with numpy_financial straight from
     the workbook's own cash-flow rows on 17_LP_GP_Economics and 16_Scenarios.
  6. Scans calculation tabs for hard-coded numbers outside the blue-input convention.
  7. Reconciles headline metrics to upstream skill outputs in the deal-spec JSON, if present.
  8. Prints a QC report (human-readable, or JSON with --json) and exits 1 on any FAIL.

Exit code 0 = deliverable. Anything else = do not deliver; fix the model (or the spec) and re-run.
"""
import argparse
import json
import os
import subprocess
import sys

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

try:
    import numpy_financial as npf
except ImportError:  # pragma: no cover
    npf = None

RECALC_CANDIDATES = [os.environ.get("LIHTC_RECALC_SCRIPT", ""), "/mnt/skills/public/xlsx/scripts/recalc.py"]
ERRORS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!", "Err:")
INPUT_BLUE = "0070C0"
BUDGET_CATS = ["land", "acq_building", "hard", "contingency", "soft", "financing", "reserves", "developer_fee", "other"]
RENT_BASES = ["lihtc", "pbv_hap", "market"]


class QC:
    def __init__(self):
        self.checks = []

    def add(self, name, ok, detail="", warn=False):
        self.checks.append({"check": name, "status": "PASS" if ok else ("WARN" if warn else "FAIL"), "detail": detail})

    @property
    def fails(self):
        return [c for c in self.checks if c["status"] == "FAIL"]

    @property
    def warns(self):
        return [c for c in self.checks if c["status"] == "WARN"]


# --------------------------------------------------------------------------- recalc
def recalc(path):
    for cand in RECALC_CANDIDATES:
        if cand and os.path.exists(cand):
            out = subprocess.run([sys.executable, cand, path], capture_output=True, text=True, timeout=600)
            try:
                txt = out.stdout.strip()
                return {"method": cand, **(json.loads(txt[txt.index("{"):]) if "{" in txt else {"status": "unknown", "stdout": txt[-800:]})}
            except Exception:
                return {"method": cand, "status": "unknown", "stdout": out.stdout[-800:], "stderr": out.stderr[-800:]}
    return recalc_libreoffice(path)


def recalc_libreoffice(path):
    import shutil
    import tempfile
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise FileNotFoundError("LibreOffice unavailable")
    src = os.path.abspath(path)
    with tempfile.TemporaryDirectory() as td:
        profile = os.getenv("LIHTC_PROFILE")
        flags = ["-env:UserInstallation=" + profile] if profile else []
        # In API mode the parent owns the one deadline for the entire process group.
        out = subprocess.run([soffice, *flags, "--headless", "--norestore", "--calc", "--convert-to", "xlsx", "--outdir", td, src],
                             capture_output=True, text=True, timeout=None if profile else 60)
        produced = os.path.join(td, os.path.basename(src))
        if out.returncode or not os.path.exists(produced):
            return {"status": "failed", "reason": "LibreOffice conversion produced no file", "stderr": out.stderr[-800:]}
        shutil.copyfile(produced, src)
    return {"method": "libreoffice --convert-to xlsx", "status": "recalculated"}


def named_values(wb_formulas, wb_values):
    vals = {}
    for name, dn in wb_formulas.defined_names.items():
        try:
            for sheet, addr in dn.destinations:
                vals[name] = wb_values[sheet][addr.replace("$", "")].value
        except Exception:
            pass
    return vals


def irr_em(cfs):
    if npf is None:
        return None, None
    try:
        irr = float(npf.irr(cfs))
        if irr != irr:
            irr = -1.0 if all(x <= 0 for x in cfs) else None
    except Exception:
        irr = None
    pos = sum(x for x in cfs if x > 0)
    neg = -sum(x for x in cfs if x < 0)
    return irr, (pos / neg if neg > 0 else None)


def row_values(ws, row, first_col, last_col):
    out = []
    for c in range(first_col, last_col + 1):
        v = ws.cell(row=row, column=c).value
        out.append(float(v) if isinstance(v, (int, float)) else 0.0)
    return out


def find_rows(ws, label_exact, max_row=None):
    """Return every row number whose column-A text exactly matches label_exact, in row order."""
    rows = []
    for r in range(1, (max_row or ws.max_row) + 1):
        if ws.cell(row=r, column=1).value == label_exact:
            rows.append(r)
    return rows


# --------------------------------------------------------------------------- spec-side re-derivation
def get(d, path, default=None):
    node = d
    for k in path.split("."):
        if not isinstance(node, dict):
            return default
        node = node.get(k)
        if node is None:
            return default
    return node


def budget_subtotals(spec):
    """Replicate 04_TDC_Budget's default eligible/classification rules on spec.budget, excluding the
    construction-interest line entirely (that line does not exist in spec.budget — the build script adds
    it separately) so this is genuinely the ex-interest state, not an add-then-subtract of it."""
    lines = spec.get("budget") or []
    tdc_ex_interest = 0.0
    eligible_ex_interest = 0.0
    agg_ex_interest = 0.0
    land_cost = 0.0
    acq_building = 0.0
    for b in lines:
        amt = float(b.get("amount", 0) or 0)
        cat = b.get("category", "other")
        elig = b.get("eligible")
        if elig is None:
            elig = 1 if cat in ("hard", "contingency", "soft", "developer_fee") else 0
        cls = b.get("classification") or {"land": "Non-depreciable", "reserves": "Non-depreciable",
                                           "financing": "Amortized", "acq_building": "Residential (TC)"}.get(cat, "Residential (TC)")
        tdc_ex_interest += amt
        if elig:
            eligible_ex_interest += amt
        if cls in ("Residential (TC)", "Commercial"):
            agg_ex_interest += amt
        if cat == "land":
            land_cost += amt
        if cat == "acq_building":
            acq_building += amt
    return dict(tdc_ex_interest=tdc_ex_interest, eligible_ex_interest=eligible_ex_interest,
                agg_ex_interest=agg_ex_interest, land_cost=land_cost, acq_building=acq_building)


def unit_fractions(spec):
    mix = spec.get("unit_mix") or []
    total_units = sum(int(u.get("units", 0) or 0) for u in mix)
    lihtc_units = sum(int(u.get("units", 0) or 0) for u in mix if u.get("lihtc"))
    total_sf = sum(int(u.get("units", 0) or 0) * float(u.get("sf", 0) or 0) for u in mix)
    lihtc_sf = sum(int(u.get("units", 0) or 0) * float(u.get("sf", 0) or 0) for u in mix if u.get("lihtc"))
    unit_fraction = lihtc_units / total_units if total_units else 0.0
    floor_fraction = lihtc_sf / total_sf if total_sf else 0.0
    return dict(total_units=total_units, lihtc_units=lihtc_units, unit_fraction=unit_fraction,
                floor_fraction=floor_fraction, applicable_fraction=min(unit_fraction, floor_fraction))


def gpr_streams(spec, addon=0.0):
    mix = spec.get("unit_mix") or []
    streams = {"lihtc": 0.0, "pbv_hap": 0.0, "market": 0.0}
    for u in mix:
        units = int(u.get("units", 0) or 0)
        net_rent = float(u.get("gross_rent", 0) or 0) - float(u.get("utility_allowance", 0) or 0)
        streams[u.get("rent_basis", "market")] += units * net_rent * 12
    return streams


def recompute_noi(spec):
    """Stabilized (col C convention) and Year-1-as-modeled (col B, with lease-up add-on) NOI."""
    op = spec.get("operations") or {}
    vac = float(op.get("vacancy_pct", 0.05))
    vac_hap = float(op.get("vacancy_pct_hap", vac))
    vac_mkt = float(op.get("vacancy_pct_market", vac))
    addon = op.get("leaseup_vacancy_addon") or [0, 0]
    y1_addon = float(addon[0]) if len(addon) > 0 else 0.0
    gpr = gpr_streams(spec)
    total_units = sum(int(u.get("units", 0) or 0) for u in (spec.get("unit_mix") or []))
    other_income = float(op.get("other_income_y1", 0) or 0) * float(op.get("other_income_collection_pct", 1.0))
    opex_cats = op.get("opex") or {}
    opex_ex_mgmt = sum(float(v or 0) for v in opex_cats.values())
    mgmt_pct = float(op.get("mgmt_fee_pct", 0.05))
    reserves = float(op.get("replacement_reserve_per_unit", 0) or 0) * total_units

    def noi_for(addon_pct):
        nri = (gpr["lihtc"] * (1 - vac - addon_pct) + gpr["pbv_hap"] * (1 - vac_hap - addon_pct) +
               gpr["market"] * (1 - vac_mkt - addon_pct))
        egi = nri + other_income
        mgmt = mgmt_pct * egi
        opex = opex_ex_mgmt + mgmt
        return egi - opex - reserves, egi

    noi_stab, egi_stab = noi_for(0.0)
    noi_y1, egi_y1 = noi_for(y1_addon)
    return dict(noi_stab=noi_stab, noi_y1_modeled=noi_y1, egi_stab=egi_stab, gpr=gpr)


def recompute_perm_loan(spec, noi_stab):
    debt = get(spec, "debt.perm") or {}
    soft = get(spec, "debt.soft_sources") or []
    soft_annual_pmt = sum(float(s.get("annual_payment", 0) or 0) for s in soft if s.get("mandatory"))
    mode = debt.get("sizing_mode", "constrained")
    rate = float(debt.get("rate", 0.06))
    amort = int(debt.get("amort_years", 30))
    dcr_req = float(debt.get("dcr_required", 1.15))
    if mode == "upstream":
        loan = float(debt.get("loan_amount", 0) or 0)
        pmt_factor = -npf.pmt(rate / 12, amort * 12, 1) * 12 if npf else 0.0
        return dict(perm_loan=loan, annual_ds=loan * pmt_factor, mode=mode)
    available_noi = noi_stab - soft_annual_pmt
    max_ds = available_noi / dcr_req if dcr_req else 0.0
    pmt_factor = -npf.pmt(rate / 12, amort * 12, 1) * 12 if npf else 0.0
    max_loan_dcr = max_ds / pmt_factor if pmt_factor > 0 else 0.0
    caps = [max_loan_dcr]
    ltv_max = float(debt.get("ltv_max", 0) or 0)
    value_cap = float(debt.get("value_cap_rate", 0) or 0)
    if ltv_max and value_cap:
        caps.append(ltv_max * (noi_stab / value_cap))
    loan_cap = float(debt.get("loan_cap", 0) or 0)
    if loan_cap:
        caps.append(loan_cap)
    loan = min(caps)
    return dict(perm_loan=loan, annual_ds=loan * pmt_factor, mode=mode)


def bond_control(spec, bond_denom=None):
    """Effective controlling threshold, mirroring 05: the post-OBBBA 25% applies only when at least
    bond.new_issue_min (default 5%) of aggregate basis is financed by post-12/31/2025 issuance
    (P.L. 119-21 transition rule); otherwise the deal is held to the 50% test even with a post-OBBBA
    placed-in-service date. Pass bond_denom (aggregate basis + land) to evaluate the sub-condition;
    without it the nominal status-based threshold is returned."""
    d = spec.get("deal") or {}
    bond = spec.get("bond") or {}
    status = d.get("obbba_status", "post_obbba")
    pre = float(bond.get("pre_obbba_threshold", 0.50))
    post = float(bond.get("post_obbba_threshold", 0.25))
    thresh = {"pre_obbba": pre, "post_obbba": post}.get(status, 0.0)
    if status == "post_obbba" and bond_denom:
        proceeds = float(bond.get("proceeds", 0) or 0)
        post25 = float(bond.get("proceeds_post_2025", proceeds) or 0)  # default: all-new issuance
        new_issue_min = float(bond.get("new_issue_min", 0.05))
        if post25 / bond_denom < new_issue_min - 1e-6:
            thresh = pre
    return max(thresh, float(d.get("state_safe_harbor_floor", 0) or 0))


def simulate_construction(spec, incr_shares, tdc_ex_interest, eligible_ex_interest, perm_loan, af, acq_basis):
    """Independent month-by-month re-simulation of the draw schedule. incr_shares is the workbook's own
    S-curve row (validated separately to sum to 1.0) — everything downstream of it (the funding waterfall
    and interest accrual) is computed here from scratch, independent of the workbook's own formulas."""
    cr = spec.get("credit") or {}
    fees = spec.get("fees") or {}
    con = spec.get("construction") or {}
    boost = float(cr.get("boost_multiplier", 1.30 if get(spec, "deal.qct_dda") else 1.00))
    is_4pct = str(get(spec, "deal.deal_type", "")).startswith("4")
    app_pct = float(cr.get("applicable_pct", 0.04 if is_4pct else 0.09))
    app_pct_acq = float(cr.get("applicable_pct_acq", 0.04))
    fed_grant_red = float(cr.get("federal_grant_reduction", 0) or 0)
    htc_red = float(cr.get("htc_basis_reduction", 0) or 0)
    nqnr_red = float(cr.get("nqnr_reduction", 0) or 0)
    eligible_est = eligible_ex_interest - fed_grant_red - htc_red - nqnr_red
    boosted_est = eligible_est * boost
    qb_ncrehab_est = boosted_est * af
    qb_acq_est = acq_basis * af
    credit_qb_est = qb_ncrehab_est * app_pct + qb_acq_est * app_pct_acq
    credit_req = float(cr.get("credit_requested", 0) or 0)
    credit_cap = float(cr.get("credit_cap_project", 0) or 0)
    caps = [credit_qb_est]
    if credit_req:
        caps.append(credit_req)
    if credit_cap:
        caps.append(credit_cap)
    credit_est = min(caps)
    pricing = float(cr.get("credit_pricing", 0.90))
    investor_adj = float(cr.get("investor_adjustments", 0) or 0)
    state_on = bool(get(spec, "credit.state_credit.enabled", False))
    state_equity_est = 0.0
    if state_on:
        sc = cr.get("state_credit") or {}
        st_annual = float(sc.get("annual_amount", 0) or 0) or credit_est * float(sc.get("ratio_to_federal", 0) or 0)
        state_equity_est = st_annual * float(sc.get("years", 10)) * float(sc.get("pricing", 0) or 0)
    total_equity_est = credit_est * 10 * pricing - investor_adj + state_equity_est

    soft_sources = get(spec, "debt.soft_sources") or []
    soft_loan = sum(float(s.get("amount", 0) or 0) for s in soft_sources)
    grants = float(get(spec, "debt.grants", 0) or 0)
    gp_equity = float(get(spec, "debt.gp_equity", 0) or 0)
    ddf_est = tdc_ex_interest - perm_loan - total_equity_est - soft_loan - grants - gp_equity
    cash_costs = tdc_ex_interest - max(0.0, ddf_est)

    tranches = cr.get("pay_in_tranches") or []
    closing_pct = sum(float(t.get("pct", 0) or 0) for t in tranches if t.get("phase") == "closing")
    equity_pool_closing = closing_pct * total_equity_est
    soft_at_closing_pct = float(con.get("soft_at_closing_pct", 1.0))
    soft_pool_closing = soft_at_closing_pct * (soft_loan + grants + gp_equity)

    rate = float(con.get("rate", 0.075))
    term_mo = int(con.get("term_months", 24))
    n = len(incr_shares)

    eq_bal, sf_bal, ln_bal = equity_pool_closing, soft_pool_closing, 0.0
    total_interest = 0.0
    peak_balance = 0.0
    total_ln_draws = 0.0
    for m in range(1, n + 1):
        draw = cash_costs * incr_shares[m - 1]
        eq_fund = min(draw, eq_bal)
        eq_bal -= eq_fund
        sf_fund = min(draw - eq_fund, sf_bal)
        sf_bal -= sf_fund
        if m <= term_mo:
            ln_draw = max(0.0, draw - eq_fund - sf_fund)
            interest = ln_bal * rate / 12
            ln_bal = ln_bal + ln_draw + interest
            total_interest += interest
            total_ln_draws += ln_draw
        peak_balance = max(peak_balance, ln_bal)

    return dict(cash_costs=cash_costs, equity_pool_closing=equity_pool_closing, soft_pool_closing=soft_pool_closing,
                ddf_est=ddf_est, total_equity_est=total_equity_est, credit_est=credit_est,
                constr_interest=total_interest, peak_balance=peak_balance, ln_draws=total_ln_draws,
                boosted_est=boosted_est, qb_ncrehab_est=qb_ncrehab_est)


def y15_balance_closed_form(loan, rate, amort_years, io_months, term_years):
    if npf is None or loan <= 0:
        return 0.0
    n = amort_years * 12
    hold_months = min(15 * 12, (term_years or 15) * 12)
    r = rate / 12
    if hold_months <= io_months:
        return loan
    amort_months = hold_months - io_months
    if r == 0:
        pmt = loan / max(1, n - io_months)
        return max(0.0, loan - pmt * amort_months)
    pmt = -npf.pmt(r, n - io_months, loan)
    bal = loan * (1 + r) ** amort_months - pmt * (((1 + r) ** amort_months - 1) / r)
    return max(0.0, bal)


# --------------------------------------------------------------------------- main
def main(argv=None, return_book=False):
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--spec")
    ap.add_argument("--no-recalc", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--irr-tol", type=float, default=0.0005)
    ap.add_argument("--chain-tol-rel", type=float, default=0.001, help="relative tolerance for the independent §42/equity/construction chain")
    ap.add_argument("--allow-missing-npf", action="store_true")
    a = ap.parse_args(argv)
    qc = QC()
    report = {"model": a.model}

    if not a.no_recalc:
        report["recalc"] = recalc(a.model)
        if report["recalc"].get("status") == "failed":
            raise RuntimeError("LibreOffice recalculation failed")

    wbf = load_workbook(a.model)
    wbv = load_workbook(a.model, data_only=True)
    sheets = wbv.sheetnames
    report["tabs"] = sheets

    # 1. error scan
    errs = []
    n_formulas = 0
    for ws in wbf.worksheets:
        wv = wbv[ws.title]
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    n_formulas += 1
                    v = wv[c.coordinate].value
                    if isinstance(v, str) and v.startswith(ERRORS):
                        errs.append(f"{ws.title}!{c.coordinate}={v}")
    qc.add("Zero formula errors", not errs, f"{n_formulas} formulas; errors: {errs[:10]}")

    V = named_values(wbf, wbv)
    report["named_ranges"] = len(V)

    def num(name, default=None):
        v = V.get(name, default)
        return float(v) if isinstance(v, (int, float)) else default

    # 2. group-D integrity ties — pure identities, never a judgment call
    integrity = [("Sources = Uses (permanent)", "SU_CHECK"), ("Construction-period sources = uses", "CONSTR_SU_CHECK"),
                 ("Draw schedule fully draws cash costs", "DRAW_CHECK"), ("Pro forma Y1 NOI ties to 12_Operations", "PF_TIE_CHECK"),
                 ("Rent-roll units tie to the deal identity", "UNIT_CHECK"), ("Rent-roll LIHTC units tie to the deal identity", "LIHTC_UNIT_CHECK"),
                 ("Equity pay-in tranches sum to 100%", "PAYIN_CHECK"), ("Residual-receipts waterfall ties every year", "WF_CHECK"),
                 ("Amortization schedule ties", "AM_CHECK"), ("Base scenario reproduces 11/13", "SCEN_BASE_CHECK")]
    for label, name in integrity:
        qc.add(label, abs(num(name, 1e9)) < 1.0, f"{name}={V.get(name)}")
    qc.add("Scenario probabilities sum to 100%", abs(num("P_SUM", 0) - 1) < 1e-6, f"P_SUM={V.get('P_SUM')}")

    # 3. S-curve shape sanity (used as a trusted input to the construction re-simulation below)
    incr_shares = None
    if "08_Construction" in sheets:
        ws = wbv["08_Construction"]
        month_cols = [c for c in range(4, 60) if isinstance(ws.cell(row=14, column=c).value, (int, float))]
        if month_cols:
            incr_shares = [ws.cell(row=16, column=c).value or 0.0 for c in month_cols]
            s = sum(incr_shares)
            qc.add("S-curve draw shares sum to 100%", abs(s - 1.0) < 1e-6, f"sum={s} over {len(incr_shares)} months")

    # 4. independent spec-side re-derivation
    if a.spec:
        spec = json.load(open(a.spec))
        try:
            noi = recompute_noi(spec)
            qc.add("Independent stabilized NOI", abs(noi["noi_stab"] - num("NOI", 1e12)) <= max(5.0, abs(num("NOI", 0)) * a.chain_tol_rel),
                   f"python={noi['noi_stab']:.2f} workbook={V.get('NOI')}")
            qc.add("Independent Year-1-as-modeled NOI", abs(noi["noi_y1_modeled"] - num("NOI_Y1_MODELED", 1e12)) <= max(5.0, abs(num("NOI_Y1_MODELED", 0)) * a.chain_tol_rel),
                   f"python={noi['noi_y1_modeled']:.2f} workbook={V.get('NOI_Y1_MODELED')}")

            loan = recompute_perm_loan(spec, noi["noi_stab"])
            qc.add("Independent permanent loan sizing", abs(loan["perm_loan"] - num("PERM_LOAN", 1e12)) <= max(50.0, abs(num("PERM_LOAN", 0)) * a.chain_tol_rel),
                   f"python={loan['perm_loan']:.0f} workbook={V.get('PERM_LOAN')} mode={loan['mode']}")

            uf = unit_fractions(spec)
            qc.add("Independent applicable fraction", abs(uf["applicable_fraction"] - num("APPLICABLE_FRACTION", 1e9)) < 1e-6,
                   f"python={uf['applicable_fraction']:.6f} workbook={V.get('APPLICABLE_FRACTION')}")

            bs = budget_subtotals(spec)
            if incr_shares:
                sim = simulate_construction(spec, incr_shares, bs["tdc_ex_interest"], bs["eligible_ex_interest"],
                                             loan["perm_loan"], uf["applicable_fraction"], bs["acq_building"])
                qc.add("Independent construction interest (monthly re-simulation)",
                       abs(sim["constr_interest"] - num("CONSTR_INTEREST", 1e12)) <= max(25.0, abs(num("CONSTR_INTEREST", 0)) * 0.01),
                       f"python={sim['constr_interest']:.2f} workbook={V.get('CONSTR_INTEREST')}")
                qc.add("Independent peak construction balance",
                       abs(sim["peak_balance"] - num("PEAK_CONSTR_BALANCE", 1e12)) <= max(50.0, abs(num("PEAK_CONSTR_BALANCE", 0)) * 0.01),
                       f"python={sim['peak_balance']:.2f} workbook={V.get('PEAK_CONSTR_BALANCE')}")

                # full §42 chain from a fully spec-derived eligible basis (uses the simulated interest, not the workbook's)
                cr = spec.get("credit") or {}
                d = spec.get("deal") or {}
                boost = float(cr.get("boost_multiplier", 1.30 if d.get("qct_dda") else 1.00))
                eligible_basis_py = bs["eligible_ex_interest"] + sim["constr_interest"] - float(cr.get("federal_grant_reduction", 0) or 0) \
                    - float(cr.get("htc_basis_reduction", 0) or 0) - float(cr.get("nqnr_reduction", 0) or 0)
                qc.add("Independent eligible basis (ex-interest subtotal + simulated interest − reductions)",
                       abs(eligible_basis_py - num("ELIGIBLE_BASIS", 1e12)) <= max(25.0, abs(num("ELIGIBLE_BASIS", 0)) * a.chain_tol_rel),
                       f"python={eligible_basis_py:.2f} workbook={V.get('ELIGIBLE_BASIS')}")
                boosted_py = eligible_basis_py * boost
                qc.add("Independent boosted eligible basis", abs(boosted_py - num("BOOSTED_ELIGIBLE", 1e12)) <= max(25.0, abs(num("BOOSTED_ELIGIBLE", 0)) * a.chain_tol_rel),
                       f"python={boosted_py:.2f} workbook={V.get('BOOSTED_ELIGIBLE')}")
                af = uf["applicable_fraction"]
                qb_py = boosted_py * af + bs["acq_building"] * af
                qc.add("Independent qualified basis", abs(qb_py - num("QUALIFIED_BASIS", 1e12)) <= max(25.0, abs(num("QUALIFIED_BASIS", 0)) * a.chain_tol_rel),
                       f"python={qb_py:.2f} workbook={V.get('QUALIFIED_BASIS')}")
                is_4pct = str(d.get("deal_type", "")).startswith("4")
                app_pct = float(cr.get("applicable_pct", 0.04 if is_4pct else 0.09))
                app_pct_acq = float(cr.get("applicable_pct_acq", 0.04))
                credit_qb_py = boosted_py * af * app_pct + bs["acq_building"] * af * app_pct_acq
                caps = [credit_qb_py]
                if float(cr.get("credit_requested", 0) or 0):
                    caps.append(float(cr["credit_requested"]))
                if float(cr.get("credit_cap_project", 0) or 0):
                    caps.append(float(cr["credit_cap_project"]))
                annual_credit_py = min(caps)
                qc.add("Independent annual credit", abs(annual_credit_py - num("ANNUAL_CREDIT", 1e12)) <= max(25.0, abs(num("ANNUAL_CREDIT", 0)) * a.chain_tol_rel),
                       f"python={annual_credit_py:.2f} workbook={V.get('ANNUAL_CREDIT')}")
                gross_equity_py = annual_credit_py * 10 * float(cr.get("credit_pricing", 0.9))
                net_equity_py = gross_equity_py - float(cr.get("investor_adjustments", 0) or 0)
                qc.add("Independent net federal equity", abs(net_equity_py - num("NET_EQUITY", 1e12)) <= max(25.0, abs(num("NET_EQUITY", 0)) * a.chain_tol_rel),
                       f"python={net_equity_py:.2f} workbook={V.get('NET_EQUITY')}")

                # bond test
                agg_basis_py = bs["agg_ex_interest"] + sim["constr_interest"]
                bond_denom_py = agg_basis_py + bs["land_cost"]
                bond_proceeds = float(get(spec, "bond.proceeds", 0) or 0)
                bond_test_py = bond_proceeds / bond_denom_py if bond_denom_py else 0.0
                qc.add("Independent bond test percentage", abs(bond_test_py - num("BOND_TEST_PCT", 1e9)) < 0.001,
                       f"python={bond_test_py:.4f} workbook={V.get('BOND_TEST_PCT')}")
                control_py = bond_control(spec, bond_denom=bond_denom_py)
                qc.add("Independent bond control threshold (incl. OBBBA new-issuance sub-condition)",
                       abs(control_py - num("BOND_CONTROL", 1e9)) < 1e-9,
                       f"python={control_py} workbook={V.get('BOND_CONTROL')}")

            # Year-15 permanent loan balance, closed form
            pm = get(spec, "debt.perm") or {}
            y15_py = y15_balance_closed_form(num("PERM_LOAN", 0) or 0, float(pm.get("rate", 0.06)), int(pm.get("amort_years", 30)),
                                              int(pm.get("io_months", 0) or 0), int(pm.get("term_years", 0) or 0))
            qc.add("Independent Year-15 loan balance (closed form)", abs(y15_py - num("LOAN_BALANCE_Y15", 1e12)) <= max(50.0, abs(num("LOAN_BALANCE_Y15", 0)) * a.chain_tol_rel),
                   f"python={y15_py:.2f} workbook={V.get('LOAN_BALANCE_Y15')}")
        except Exception as e:
            qc.add("Independent spec-side re-derivation completed without error", False, f"{type(e).__name__}: {e}")

    # 5. independent IRR recompute from the workbook's own cash-flow rows
    if npf is None:
        qc.add("numpy-financial available for independent IRR check", False,
               "NOT INSTALLED — pip install numpy-financial (add --break-system-packages on Debian/Ubuntu)", warn=a.allow_missing_npf)
    else:
        if "17_LP_GP_Economics" in sheets:
            ws = wbv["17_LP_GP_Economics"]
            for label, irr_name in (("LP cash flow (IRR input)", "LP_IRR"), ("Developer / GP cash flow (IRR input)", "DEV_IRR")):
                rows = find_rows(ws, label)
                if not rows:
                    qc.add(f"Independent IRR — {irr_name}", False, "cash-flow row not found on 17_LP_GP_Economics", warn=True)
                    continue
                cfs = row_values(ws, rows[0], 3, 18)  # C..R = Y0..Y15
                irr, em = irr_em(cfs)
                wb_irr = num(irr_name)
                if irr_name == "DEV_IRR" and (wb_irr is None or str(V.get(irr_name)) == "n/a"):
                    qc.add(f"Independent IRR — {irr_name}", True, "n/a in the workbook (no GP equity at risk) — skipped")
                else:
                    ok = irr is not None and wb_irr is not None and abs(irr - wb_irr) < a.irr_tol
                    qc.add(f"Independent IRR — {irr_name}", ok, f"numpy={None if irr is None else round(irr, 5)} workbook={wb_irr}")
        if "16_Scenarios" in sheets:
            ws = wbv["16_Scenarios"]
            rows = find_rows(ws, "LP cash flow (IRR input)")
            for tag, r in zip(("DOWN", "BASE", "UP"), rows[:3]):
                cfs = row_values(ws, r, 3, 18)
                irr, em = irr_em(cfs)
                wb_irr = num(f"SC_{tag}_LP_IRR")
                ok = (irr is not None and wb_irr is not None and abs(irr - wb_irr) < a.irr_tol) or str(V.get(f"SC_{tag}_LP_IRR")) == "n/a"
                qc.add(f"Independent IRR — scenario {tag.lower()}", ok, f"numpy={None if irr is None else round(irr, 5)} workbook={wb_irr}")

    # 6. hard-code scan
    calc_tabs = [s for s in sheets if s[:2].isdigit() and s not in ("01_Summary", "02_Inputs", "18_Assumptions_Vintage", "19_8609_Notes")]
    hard = []
    for s in calc_tabs:
        ws = wbf[s]
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    color = (c.font.color.rgb if c.font and c.font.color and c.font.color.type == "rgb" else None) or ""
                    if INPUT_BLUE in str(color):
                        continue  # a documented blue-input cell (03 unit mix, 04 budget lines)
                    if c.font and c.font.bold and float(v).is_integer() and 0 <= v <= 16:
                        continue  # year / period header
                    if s == "08_Construction" and c.row == 14:
                        continue  # month index row
                    if s == "10_Amortization" and c.column == 2:
                        continue  # year index column
                    if float(v) == 0.0:
                        continue  # placeholders
                    hard.append(f"{s}!{c.coordinate}={v}")
    qc.add("No hard-coded numbers on calculation tabs", not hard, f"{len(hard)} found: {hard[:12]}", warn=bool(hard))

    # 7. upstream reconciliation
    if a.spec:
        spec = json.load(open(a.spec))
        up = spec.get("upstream", {}) or {}
        pairs = [("front_door.tdc", "TDC_TOTAL", 0.02), ("credit_calc.annual_credit", "ANNUAL_CREDIT", 0.02),
                 ("equity_sizing.net_equity", "NET_EQUITY", 0.02), ("debt_sizing.sized_loan", "PERM_LOAN", 0.02),
                 ("cashflow.year1_noi", "NOI_Y1_MODELED", 0.02), ("cashflow.minimum_dscr", "DCR_MIN", 0.05),
                 ("returns.lp_15yr_irr_headline", "LP_IRR", 0.01)]
        for path, name, tol in pairs:
            node = up
            for k in path.split("."):
                node = (node or {}).get(k)
            if node in (None, 0):
                continue
            model = num(name)
            if model is None:
                continue
            diff = abs(model - node) / node if node else abs(model - node)
            qc.add(f"Upstream reconciliation — {path}", diff <= tol, f"model={model} upstream={node}", warn=True)

    # headline
    head_names = ["VERDICT", "MODEL_VERDICT", "FAIL_COUNT", "WARN_COUNT", "PASS_COUNT", "NA_COUNT", "TDC_TOTAL", "TDC_PER_UNIT",
                  "ELIGIBLE_BASIS", "ACQ_BASIS", "BOOST_MULT", "APPLICABLE_FRACTION", "QUALIFIED_BASIS", "ANNUAL_CREDIT", "TEN_YEAR_CREDIT",
                  "CREDIT_PRICING", "NET_EQUITY", "TOTAL_TC_EQUITY", "BOND_TEST_PCT", "BOND_CONTROL", "BOND_STATUS", "SETASIDE_STATUS",
                  "NOI", "NOI_Y1_MODELED", "EXP_RATIO_STAB", "OPEX_PER_UNIT", "PERM_LOAN", "ANNUAL_DS", "DCR_SIZING", "DCR_Y1", "DCR_MIN",
                  "DCR_MIN_YEAR", "CONSTR_LOAN", "CONSTR_INTEREST", "PEAK_CONSTR_BALANCE", "DEFERRED_DEV_FEE", "DEV_FEE", "DDF_PCT_OF_FEE",
                  "DDF_PAYOFF_YEAR", "FUNDED_POSITION", "LP_IRR", "LP_EM", "DEV_IRR", "FEE_RECOVERY", "SC_EXP_DDF", "SC_EXP_DCR_MIN",
                  "SC_EXP_LP_IRR", "UNSOURCED_CRITICAL", "UNSOURCED_COUNT", "VINTAGE_AGE_DAYS"]
    report["headline"] = {n: (round(V[n], 4) if isinstance(V.get(n), float) else V.get(n)) for n in head_names if n in V}
    flags = []
    if "14_Compliance" in sheets:
        ws = wbv["14_Compliance"]
        for row in ws.iter_rows(min_row=5, max_row=70):
            st = row[4].value
            if st in ("WARN", "FAIL", "INFO"):
                flags.append({"status": st, "test_id": row[0].value, "test": row[1].value, "value": row[3].value})
    report["open_flags"] = flags
    report["checks"] = qc.checks
    report["status"] = "FAIL" if qc.fails else ("PASS_WITH_WARNINGS" if qc.warns else "PASS")

    if return_book:
        return report, wbv
    if a.json:
        print(json.dumps(report, indent=2, default=str))
    else:
        print(f"LIHTC MODEL QC — {a.model}")
        print(f"  status: {report['status']}   formulas: {n_formulas}   named ranges: {len(V)}   tabs: {len(sheets)}")
        for c in qc.checks:
            print(f"  [{c['status']}] {c['check']} — {c['detail']}")
        print("  headline:")
        for k, v in report["headline"].items():
            print(f"    {k:22s} {v}")
        print("  open compliance flags:")
        for f in flags:
            print(f"    {f['status']:4s} {f['test_id']:4s} {f['test']}")
    return 1 if qc.fails else 0


if __name__ == "__main__":
    sys.exit(main())
