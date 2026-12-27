#!/usr/bin/env python3
"""
portfolio_rollup.py — build, recalc, and verify every deal-spec JSON in a folder and roll the
headline metrics up into one portfolio summary.

    python portfolio_rollup.py <specs_dir> [--out portfolio_summary] [--workbooks-dir out_models]
                                [--no-verify] [--json]

For each *.json file in <specs_dir>:
  1. Runs build_lihtc_model.py (subprocess, so one bad spec can't take down the batch).
  2. Recalculates the produced workbook.
  3. Runs verify_lihtc_model.py against it (unless --no-verify) and records PASS/FAIL/WARN.
  4. Pulls the headline named ranges into one portfolio row.

Produces three outputs next to <out> (default "portfolio_summary" in the current directory):
  <out>.xlsx — formatted summary workbook: one row per deal, verdict-colored, sorted by DDF% of fee,
               plus a Concentration sheet (state / syndicator / lender / vintage / type shares of portfolio TDC)
  <out>.csv  — the same rows, plain CSV
  <out>.json — the same rows plus each deal's full verify report, for programmatic use

A deal that fails to build or recalc still gets a row (status=ERROR) rather than being dropped, so a
broken spec is visible in the rollup instead of silently missing from it.
"""
import argparse
import glob
import json
import os
import subprocess
import sys

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.formatting.rule import CellIsRule
from openpyxl.utils import get_column_letter

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD_SCRIPT = os.path.join(HERE, "build_lihtc_model.py")
VERIFY_SCRIPT = os.path.join(HERE, "verify_lihtc_model.py")

# Recalculation reuses verify_lihtc_model.recalc(), so the rollup has exactly the same
# resolution chain as the single-model verifier: $LIHTC_RECALC_SCRIPT if set, else the Claude
# xlsx helper if present, else LibreOffice headless on PATH. Earlier versions hard-coded the
# Claude helper path with no fallback, which broke the whole batch feature on any runtime
# without /mnt/skills (found by an external review; fixed by sharing the verifier's chain).
sys.path.insert(0, HERE)
from verify_lihtc_model import recalc as _shared_recalc  # noqa: E402

COLUMNS = [
    ("deal_name", "Deal", "usd0"), ("sponsor", "Sponsor", "text"), ("state", "State", "text"),
    ("deal_type", "Type", "text"), ("syndicator", "Syndicator", "text"),
    ("construction_lender", "Constr Lender", "text"), ("perm_lender", "Perm Lender", "text"), ("total_units", "Units", "int"), ("lihtc_units", "LIHTC Units", "int"),
    ("pis_year", "PIS Year", "int"), ("tdc_total", "TDC", "usd"), ("tdc_per_unit", "TDC / Unit", "usd"),
    ("eligible_basis", "Eligible Basis", "usd"), ("annual_credit", "Annual Credit", "usd"),
    ("total_tc_equity", "TC Equity", "usd"), ("perm_loan", "Perm Loan", "usd"),
    ("ddf_pct_of_fee", "DDF % of Fee", "pct"), ("dcr_min", "Min DCR", "x"), ("dcr_min_year", "Min DCR Yr", "int"),
    ("bond_test_pct", "Bond Test %", "pct"), ("bond_control", "Bond Control", "pct"),
    ("bond_cushion_pp", "Bond Cushion (pp)", "num1"), ("lp_irr", "LP IRR", "pct"),
    ("fail_count", "Fails", "int"), ("warn_count", "Warns", "int"), ("verdict", "Verdict", "text"),
    ("build_status", "Build", "text"), ("verify_status", "Verify", "text"),
]
FMT = {"usd": '$#,##0', "usd0": "General", "pct": "0.0%", "x": '0.00"x"', "num1": "0.0", "int": "0", "text": "General"}


def run_build(spec_path, out_dir):
    out_xlsx = os.path.join(out_dir, os.path.splitext(os.path.basename(spec_path))[0] + ".xlsx")
    r = subprocess.run([sys.executable, BUILD_SCRIPT, spec_path, "--out", out_xlsx], capture_output=True, text=True, timeout=300)
    try:
        payload = json.loads(r.stdout[r.stdout.index("{"):]) if "{" in r.stdout else {}
    except Exception:
        payload = {}
    ok = r.returncode == 0 and payload.get("ok")
    return ok, out_xlsx, payload, (r.stderr or "")[-1500:]


def run_recalc(xlsx_path):
    res = _shared_recalc(xlsx_path)
    status = res.get("status", "")
    if status == "success":  # Claude helper / $LIHTC_RECALC_SCRIPT path — reports a formula-error count
        errs = res.get("total_errors", 0)
        return errs == 0, ("" if errs == 0 else f"recalculated with {errs} formula error(s)")
    if status == "recalculated":  # LibreOffice fallback — error scan happens in the verify step
        return True, ""
    if status == "skipped":
        return False, res.get("reason", "no recalc engine available")
    return False, json.dumps(res)[-1500:]


def run_verify(xlsx_path, spec_path):
    r = subprocess.run([sys.executable, VERIFY_SCRIPT, xlsx_path, "--spec", spec_path, "--no-recalc", "--json"],
                        capture_output=True, text=True, timeout=300)
    try:
        return json.loads(r.stdout[r.stdout.index("{"):]) if "{" in r.stdout else {"status": "unknown", "raw": r.stdout[-1000:]}
    except Exception:
        return {"status": "unknown", "raw": r.stdout[-1000:], "stderr": (r.stderr or "")[-1000:]}


def named_row(xlsx_path):
    wb = load_workbook(xlsx_path, data_only=True)
    dn = load_workbook(xlsx_path).defined_names
    vals = {}
    for name, d in dn.items():
        try:
            for sheet, addr in d.destinations:
                vals[name] = wb[sheet][addr.replace("$", "")].value
        except Exception:
            pass
    return vals


def build_row(spec_path, do_verify):
    spec = json.load(open(spec_path))
    d = spec.get("deal") or {}
    parties = spec.get("parties") or {}
    row = {"deal_name": d.get("deal_name", os.path.basename(spec_path)), "sponsor": d.get("sponsor", ""),
           "state": d.get("deal_state", ""), "deal_type": d.get("deal_type", ""),
           "total_units": d.get("total_units"), "lihtc_units": d.get("lihtc_units"), "pis_year": d.get("pis_year"),
           "syndicator": parties.get("syndicator", ""), "construction_lender": parties.get("construction_lender", ""),
           "perm_lender": parties.get("perm_lender", ""),
           "build_status": "ERROR", "verify_status": "SKIPPED", "verdict": "", "spec_path": spec_path}
    out_dir = os.path.dirname(spec_path) or "."
    ok, xlsx_path, payload, err = run_build(spec_path, out_dir)
    if not ok:
        row["build_error"] = err or "build failed"
        return row
    row["build_status"] = "OK"
    row["workbook_path"] = xlsx_path
    recalc_ok, recalc_err = run_recalc(xlsx_path)
    if not recalc_ok:
        row["build_status"] = "RECALC_FAILED"
        row["build_error"] = recalc_err
        return row
    V = named_row(xlsx_path)

    def g(name, default=None):
        v = V.get(name, default)
        return v

    row.update({
        "tdc_total": g("TDC_TOTAL"), "tdc_per_unit": g("TDC_PER_UNIT"), "eligible_basis": g("ELIGIBLE_BASIS"),
        "annual_credit": g("ANNUAL_CREDIT"), "total_tc_equity": g("TOTAL_TC_EQUITY"), "perm_loan": g("PERM_LOAN"),
        "ddf_pct_of_fee": g("DDF_PCT_OF_FEE"), "dcr_min": g("DCR_MIN"), "dcr_min_year": g("DCR_MIN_YEAR"),
        "bond_test_pct": g("BOND_TEST_PCT"), "bond_control": g("BOND_CONTROL"), "lp_irr": g("LP_IRR"),
        "fail_count": g("FAIL_COUNT"), "warn_count": g("WARN_COUNT"), "verdict": g("VERDICT"),
    })
    bt, bc = g("BOND_TEST_PCT"), g("BOND_CONTROL")
    row["bond_cushion_pp"] = (bt - bc) * 100 if isinstance(bt, (int, float)) and isinstance(bc, (int, float)) else None

    if do_verify:
        report = run_verify(xlsx_path, spec_path)
        row["verify_status"] = report.get("status", "unknown")
        row["verify_report"] = report
    else:
        row["verify_status"] = "SKIPPED"
    return row


def write_workbook(rows, out_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Portfolio"
    ws.freeze_panes = "A2"
    hdr_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    hdr_fill = PatternFill("solid", fgColor="1F3864")
    for j, (key, label, kind) in enumerate(COLUMNS, start=1):
        c = ws.cell(row=1, column=j, value=label)
        c.font = hdr_font
        c.fill = hdr_fill
        c.alignment = Alignment(horizontal="center")
        ws.column_dimensions[get_column_letter(j)].width = 14 if kind != "text" else 20
    ws.column_dimensions["A"].width = 28
    for i, row in enumerate(rows, start=2):
        for j, (key, label, kind) in enumerate(COLUMNS, start=1):
            v = row.get(key)
            c = ws.cell(row=i, column=j, value=v)
            c.font = Font(name="Arial", size=10)
            if kind in FMT and kind != "text":
                c.number_format = FMT[kind]
    last = len(rows) + 1
    if last >= 2:
        verdict_col = [j for j, (k, *_r) in enumerate(COLUMNS, start=1) if k == "verdict"][0]
        col_letter = get_column_letter(verdict_col)
        rng = f"{col_letter}2:{col_letter}{last}"
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"Go"'], fill=PatternFill("solid", fgColor="C6EFCE")))
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"Conditional"'], fill=PatternFill("solid", fgColor="FFEB9C")))
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"No-Go"'], fill=PatternFill("solid", fgColor="FFC7CE")))
        verify_col = [j for j, (k, *_r) in enumerate(COLUMNS, start=1) if k == "verify_status"][0]
        vcl = get_column_letter(verify_col)
        vrng = f"{vcl}2:{vcl}{last}"
        ws.conditional_formatting.add(vrng, CellIsRule(operator="equal", formula=['"FAIL"'], fill=PatternFill("solid", fgColor="FFC7CE")))
        ws.conditional_formatting.add(vrng, CellIsRule(operator="equal", formula=['"PASS"'], fill=PatternFill("solid", fgColor="C6EFCE")))
    return wb


CONCENTRATION_DIMS = [("state", "State"), ("syndicator", "Syndicator"), ("construction_lender", "Construction lender"),
                      ("perm_lender", "Permanent lender"), ("pis_year", "Credit vintage (PIS year)"), ("deal_type", "Deal type")]


def concentration(rows, warn_share=0.40):
    """Cross-deal concentration by state, syndicator, construction/permanent lender, credit vintage and
    deal type, over built-OK deals — shares by deal count and by TDC. Buckets at or above warn_share of
    portfolio TDC are flagged. '(not supplied)' buckets are shown but never flagged: an unknown
    counterparty is a data gap, not a measured concentration."""
    ok = [r for r in rows if r.get("build_status") == "OK" and isinstance(r.get("tdc_total"), (int, float))]
    total_tdc = sum(r["tdc_total"] for r in ok) or 0
    out = {"deals_counted": len(ok), "portfolio_tdc": total_tdc, "warn_share": warn_share, "dimensions": {}, "flags": []}
    for key, label in CONCENTRATION_DIMS:
        buckets = {}
        for r in ok:
            b = str(r.get(key) or "").strip() or "(not supplied)"
            e = buckets.setdefault(b, {"deals": 0, "tdc": 0.0})
            e["deals"] += 1
            e["tdc"] += r["tdc_total"]
        entries = []
        for b, e in sorted(buckets.items(), key=lambda kv: -kv[1]["tdc"]):
            share = e["tdc"] / total_tdc if total_tdc else 0.0
            flagged = share >= warn_share and b != "(not supplied)" and len(ok) > 1
            entries.append({"bucket": b, "deals": e["deals"], "tdc": e["tdc"], "tdc_share": share, "flagged": flagged})
            if flagged:
                out["flags"].append(f"{label}: {b} = {share:.0%} of portfolio TDC across {e['deals']} deal(s)")
        out["dimensions"][key] = {"label": label, "buckets": entries}
    return out


def write_concentration_sheet(wb, conc):
    ws = wb.create_sheet("Concentration")
    ws.freeze_panes = "A2"
    hdr_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    hdr_fill = PatternFill("solid", fgColor="1F3864")
    for j, h in enumerate(["Dimension", "Bucket", "Deals", "TDC", "TDC share", "Flag"], start=1):
        c = ws.cell(row=1, column=j, value=h)
        c.font = hdr_font
        c.fill = hdr_fill
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 34
    for col, w in (("C", 8), ("D", 16), ("E", 11), ("F", 24)):
        ws.column_dimensions[col].width = w
    i = 2
    for key, label in CONCENTRATION_DIMS:
        for e in conc["dimensions"][key]["buckets"]:
            vals = [label, e["bucket"], e["deals"], e["tdc"], e["tdc_share"],
                    f"≥ {conc['warn_share']:.0%} of TDC" if e["flagged"] else ""]
            for j, v in enumerate(vals, start=1):
                c = ws.cell(row=i, column=j, value=v)
                c.font = Font(name="Arial", size=10, bold=bool(e["flagged"]))
                if j == 4:
                    c.number_format = "$#,##0"
                if j == 5:
                    c.number_format = "0.0%"
                if e["flagged"]:
                    c.fill = PatternFill("solid", fgColor="FFEB9C")
            i += 1
        i += 1
    note = ws.cell(row=i, column=1, value=f"Shares are of portfolio TDC across built-OK deals "
                                          f"(n={conc['deals_counted']}, TDC=${conc['portfolio_tdc']:,.0f}). "
                                          f"Counterparty fields come from the spec's parties block; "
                                          f"'(not supplied)' rows are data gaps, not measured concentration.")
    note.font = Font(name="Arial", size=9, italic=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("specs_dir", help="folder of deal-spec *.json files")
    ap.add_argument("--out", default="portfolio_summary", help="output basename (no extension)")
    ap.add_argument("--no-verify", action="store_true", help="skip the independent verifier (faster, less thorough)")
    ap.add_argument("--json", action="store_true", help="print the JSON report to stdout instead of a human summary")
    ap.add_argument("--concentration-warn", type=float, default=0.40,
                    help="flag any single state / syndicator / lender / vintage bucket at or above this share of portfolio TDC (default 0.40)")
    a = ap.parse_args()

    specs = sorted(glob.glob(os.path.join(a.specs_dir, "*.json")))
    if not specs:
        print(f"No *.json specs found in {a.specs_dir}", file=sys.stderr)
        return 2

    rows = []
    for sp in specs:
        print(f"  building {os.path.basename(sp)} ...", file=sys.stderr)
        rows.append(build_row(sp, do_verify=not a.no_verify))

    rows_sorted = sorted(rows, key=lambda r: (r.get("ddf_pct_of_fee") is None, -(r.get("ddf_pct_of_fee") or 0)))

    conc = concentration(rows_sorted, warn_share=a.concentration_warn)
    wb = write_workbook(rows_sorted, a.out + ".xlsx")
    write_concentration_sheet(wb, conc)
    wb.save(a.out + ".xlsx")
    with open(a.out + ".csv", "w") as fh:
        keys = [k for k, *_r in COLUMNS]
        fh.write(",".join(keys) + "\n")
        for r in rows_sorted:
            fh.write(",".join(str(r.get(k, "")).replace(",", ";") for k in keys) + "\n")
    with open(a.out + ".json", "w") as fh:
        json.dump({"rows": rows_sorted, "concentration": conc}, fh, indent=2, default=str)

    n_ok = sum(1 for r in rows if r["build_status"] == "OK")
    n_fail_verify = sum(1 for r in rows if r.get("verify_status") == "FAIL")
    summary = {"deals": len(rows), "built_ok": n_ok, "build_errors": len(rows) - n_ok, "verify_failed": n_fail_verify,
               "outputs": [a.out + ".xlsx", a.out + ".csv", a.out + ".json"]}
    if a.json:
        print(json.dumps({"summary": summary, "rows": rows_sorted, "concentration": conc}, indent=2, default=str))
    else:
        print(f"\nPortfolio rollup — {len(rows)} deal(s), {n_ok} built OK, {len(rows) - n_ok} build error(s), {n_fail_verify} verify FAIL(s)")
        for r in rows_sorted:
            print(f"  [{r['build_status']:6s}] [{str(r.get('verify_status')):18s}] {r['deal_name']:38s} verdict={r.get('verdict','')}")
        for fl in conc["flags"]:
            print(f"  CONCENTRATION: {fl}")
        print(f"\nwrote {a.out}.xlsx / .csv / .json")
    return 1 if (len(rows) - n_ok) or n_fail_verify else 0


if __name__ == "__main__":
    sys.exit(main())
