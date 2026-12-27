#!/usr/bin/env python3
"""
run_regression.py — the skill's CI gate. Builds, recalculates, and verifies every canonical deal
spec and compares the results against the checked-in expected values, failing loudly on any drift.

    python run_regression.py                      # run against assets/regression_expected.json
    python run_regression.py --update             # rebuild expectations from the current code (review the diff!)
    python run_regression.py --workdir /tmp/reg   # keep the built workbooks for inspection

Exit 0 = every deal builds, recalculates with zero formula errors, passes the independent verifier,
and matches its expected verdict, FAIL/WARN/PASS counts, and headline metrics (to the cent for
dollars, 1e-6 for rates). Exit 1 = drift; each mismatch is printed with expected vs actual.

Run this after ANY change to build_lihtc_model.py or verify_lihtc_model.py. The build-incident log
in references/canonical-examples.md exists because formula-level regressions here are caught only by
actually rebuilding and recalculating — a code read is not a test. This script makes that cycle one
command. --update rewrites assets/regression_expected.json from current outputs; treat that file as
reviewed source, not a scratch artifact — a diff in it IS the behavior change you are shipping.

Recalculation uses the same resolution chain as the verifier ($LIHTC_RECALC_SCRIPT, the Claude xlsx
helper, or LibreOffice headless), so this runs on any machine with Python 3, openpyxl,
numpy-financial, and LibreOffice.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
BUILD_SCRIPT = os.path.join(HERE, "build_lihtc_model.py")
VERIFY_SCRIPT = os.path.join(HERE, "verify_lihtc_model.py")
EXPECTED_PATH = os.path.join(SKILL, "assets", "regression_expected.json")

sys.path.insert(0, HERE)
from verify_lihtc_model import recalc as _shared_recalc  # noqa: E402

CANONICAL_SPECS = [
    "assets/example_deal.json",
    "assets/test_specs/millrace_commons_9pct.json",
    "assets/test_specs/riverside_gardens_acqrehab.json",
    "assets/test_specs/alder_grove_upstream.json",
]

# Headline named ranges pinned by the regression. Dollars compare to the cent; everything else to 1e-6.
PINNED = ["TDC_TOTAL", "ELIGIBLE_BASIS", "QUALIFIED_BASIS", "ANNUAL_CREDIT", "TOTAL_TC_EQUITY",
          "PERM_LOAN", "NOI", "DEFERRED_DEV_FEE", "DCR_Y1", "DCR_MIN", "DCR_MIN_YEAR",
          "BOND_TEST_PCT", "BOND_CONTROL", "BOND_NEW_ISSUE_PCT", "RENT_BREACH_YEAR",
          "LP_IRR", "LP_EM", "FAIL_COUNT", "WARN_COUNT", "PASS_COUNT", "VERDICT"]
DOLLARS = {"TDC_TOTAL", "ELIGIBLE_BASIS", "QUALIFIED_BASIS", "ANNUAL_CREDIT", "TOTAL_TC_EQUITY",
           "PERM_LOAN", "NOI", "DEFERRED_DEV_FEE"}


def named_values(xlsx_path):
    from openpyxl import load_workbook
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


def run_one(spec_rel, workdir):
    spec_path = os.path.join(SKILL, spec_rel)
    out_xlsx = os.path.join(workdir, os.path.splitext(os.path.basename(spec_rel))[0] + ".xlsx")
    result = {"spec": spec_rel, "stage": "build"}
    r = subprocess.run([sys.executable, BUILD_SCRIPT, spec_path, "--out", out_xlsx],
                       capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        result.update(ok=False, error=(r.stderr or r.stdout)[-1200:])
        return result
    result["stage"] = "recalc"
    rc = _shared_recalc(out_xlsx)
    if rc.get("status") == "success" and rc.get("total_errors", 0):
        result.update(ok=False, error=f"{rc['total_errors']} formula error(s) after recalc")
        return result
    if rc.get("status") in ("skipped", "failed"):
        result.update(ok=False, error=rc.get("reason", str(rc)))
        return result
    result["stage"] = "verify"
    v = subprocess.run([sys.executable, VERIFY_SCRIPT, out_xlsx, "--spec", spec_path, "--no-recalc", "--json"],
                       capture_output=True, text=True, timeout=300)
    try:
        report = json.loads(v.stdout[v.stdout.index("{"):])
    except Exception:
        report = {}
    if v.returncode != 0 or report.get("status") != "PASS":
        fails = [c["check"] for c in report.get("checks", []) if c.get("status") == "FAIL"]
        result.update(ok=False, error=f"verifier exit {v.returncode}; QC fails: {fails}")
        return result
    vals = named_values(out_xlsx)
    result.update(ok=True, stage="done", metrics={k: vals.get(k) for k in PINNED})
    return result


def compare(expected, actual):
    diffs = []
    for k in PINNED:
        e, a = expected.get(k), actual.get(k)
        if isinstance(e, (int, float)) and isinstance(a, (int, float)):
            tol = 0.01 if k in DOLLARS else 1e-6
            if abs(e - a) > tol:
                diffs.append(f"{k}: expected {e!r}, got {a!r}")
        elif e != a:
            diffs.append(f"{k}: expected {e!r}, got {a!r}")
    return diffs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--update", action="store_true", help="rewrite assets/regression_expected.json from current outputs")
    ap.add_argument("--workdir", default=None, help="keep built workbooks here (default: a temp dir)")
    a = ap.parse_args()

    workdir = a.workdir or tempfile.mkdtemp(prefix="lihtc_regression_")
    os.makedirs(workdir, exist_ok=True)

    results = {}
    hard_fail = False
    for spec in CANONICAL_SPECS:
        print(f"  {spec} ...", file=sys.stderr)
        res = run_one(spec, workdir)
        results[spec] = res
        if not res.get("ok"):
            hard_fail = True
            print(f"    FAIL at {res['stage']}: {res.get('error')}", file=sys.stderr)

    if a.update:
        if hard_fail:
            print("Refusing to --update: at least one deal failed to build/verify.", file=sys.stderr)
            return 1
        payload = {spec: res["metrics"] for spec, res in results.items()}
        with open(EXPECTED_PATH, "w") as fh:
            json.dump(payload, fh, indent=2, default=str)
        print(f"Wrote {EXPECTED_PATH} — review the diff before committing; it IS the behavior change.")
        return 0

    if not os.path.exists(EXPECTED_PATH):
        print(f"No {EXPECTED_PATH} — run with --update once to create it.", file=sys.stderr)
        return 1
    expected_all = json.load(open(EXPECTED_PATH))

    drift = False
    for spec, res in results.items():
        if not res.get("ok"):
            continue
        diffs = compare(expected_all.get(spec, {}), res["metrics"])
        if diffs:
            drift = True
            print(f"\nDRIFT — {spec}:")
            for d in diffs:
                print(f"  {d}")

    n_ok = sum(1 for r in results.values() if r.get("ok"))
    status = "FAIL" if (hard_fail or drift) else "PASS"
    print(f"\nRegression {status}: {n_ok}/{len(CANONICAL_SPECS)} deals green"
          + ("" if status == "PASS" else " — see drift/failures above")
          + f" (workbooks in {workdir})")
    return 1 if (hard_fail or drift) else 0


if __name__ == "__main__":
    sys.exit(main())
