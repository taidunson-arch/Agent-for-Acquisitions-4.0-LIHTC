"""Bridge between the API and the LIHTC skill scripts.

usage: engine.py <spec.json> <out.xlsx>
Builds the 19-tab workbook, recalculates and independently verifies it with the
skill's own scripts, then prints the results the app displays as JSON. No
underwriting math lives here: every number is read back from the workbook.
"""
import json
import os
import shutil
import sys
import time

from openpyxl import Workbook


def warm():
    # A blank document keeps Calc alive after each --convert-to exits. No network listener.
    anchor = os.path.join(os.environ["HOME"], "anchor.xlsx")
    Workbook().save(anchor)
    binary = shutil.which("soffice") or shutil.which("libreoffice")
    if not binary:
        sys.exit(69)
    os.execv(binary, [binary, "-env:UserInstallation=" + os.environ["LIHTC_PROFILE"],
                      "--headless", "--norestore", "--invisible", anchor])


def val(v):
    return round(v, 4) if isinstance(v, float) else v


def row_by_label(ws, prefix, first=1):
    for r in range(first, ws.max_row + 1):
        label = ws.cell(r, 1).value
        if isinstance(label, str) and label.startswith(prefix):
            return r
    return None


def grid(ws, header_row, rows, label_col):
    return {
        "columns": [val(ws.cell(header_row, c).value) for c in range(3, 8)],
        "rows": [{"label": val(ws.cell(r, label_col).value),
                  "values": [val(ws.cell(r, c).value) for c in range(3, 8)]} for r in rows],
    }


def main(spec_path, out):
    from scripts.build_lihtc_model import validate_spec, ModelBuilder
    from scripts.verify_lihtc_model import main as verify, npf
    if npf is None:
        raise ImportError("numpy_financial")
    with open(spec_path) as fh:
        spec = json.load(fh)
    try:
        errors, warnings = validate_spec(spec)
        if errors:
            print(json.dumps({"ok": False, "errors": errors}))
            return
        args = [out, "--spec", spec_path]
        if len(sys.argv) == 4:
            from labels import relabel
            relabel(sys.argv[3], out, spec["deal"])
            args.append("--no-recalc")
        else:
            if not (shutil.which("soffice") or shutil.which("libreoffice")):
                sys.exit(69)
            ModelBuilder(spec).build().save(out)
            # Concurrent first startup can race for ownership of the new profile.
            # Only forward a conversion once the blank document is open.
            home = os.path.dirname(os.environ.get("LIHTC_PROFILE", "").removeprefix("file://"))
            if os.environ.get("LIHTC_PROFILE", "").endswith("/profile"):
                until = time.monotonic() + 6
                while not os.path.exists(os.path.join(home, ".~lock.anchor.xlsx#")):
                    if time.monotonic() >= until:
                        raise RuntimeError("Calc worker startup failed")
                    time.sleep(0.025)
    except (ValueError, TypeError, KeyError, IndexError, ArithmeticError) as exc:
        print(json.dumps({"ok": False, "errors": ["Invalid workbook input: " + str(exc)[:180]]}))
        return
    try:
        report, wb = verify(args, return_book=True)
    except (ArithmeticError, ValueError, TypeError) as exc:
        print(json.dumps({"ok": False, "errors": ["Check missing or zero values in workbook inputs: " + str(exc)[:180]]}))
        return
    headline = report.get("headline", {})
    if headline.get("BOND_STATUS") not in ("PASS", "WARN", "FAIL"):
        headline["BOND_TEST_PCT"] = None  # no bond test on 9% deals

    ws = wb["14_Compliance"]
    tests = []
    for row in ws.iter_rows(min_row=5, max_row=75, max_col=7, values_only=True):
        if row[4] in ("PASS", "WARN", "FAIL", "N/A", "INFO"):
            tests.append(dict(zip(["id", "name", "group", "value", "status", "threshold", "why"], [val(v) for v in row])))

    ws = wb["11_Sources_Uses"]
    start, end = row_by_label(ws, "Permanent sources"), row_by_label(ws, "TOTAL SOURCES")
    sources = [{"label": ws.cell(r, 1).value, "amount": val(ws.cell(r, 2).value),
                "perUnit": val(ws.cell(r, 3).value), "share": val(ws.cell(r, 4).value)}
               for r in range(start + 1, end + 1) if ws.cell(r, 1).value]

    ws = wb["13_ProForma_15yr"]
    wanted = [("Effective gross income", "Effective gross income"),
              ("Operating expenses", "Total operating expenses"),
              ("Replacement reserves", "Replacement reserves"),
              ("Net operating income", "NET OPERATING INCOME"),
              ("Hard debt service", "Total hard debt service"),
              ("Cash flow after debt", "Cash flow after hard debt"),
              ("DCR", "DCR — all hard debt"),
              ("LP fee paid", "LP asset management fee — paid"),
              ("GP fee paid", "GP partnership management fee — paid"),
              ("Deferred fee paid", "Deferred developer fee — paid"),
              ("Deferred fee balance", "Deferred developer fee — balance, ending")]
    proforma = []
    for label, prefix in wanted:
        r = row_by_label(ws, prefix)
        if r:
            proforma.append({"label": label, "values": [val(ws.cell(r, c).value) for c in range(4, 19)]})

    ws = wb["16_Scenarios"]
    start = row_by_label(ws, "Metric")
    scenarios = []
    for r in range(start + 1, start + 11):
        scenarios.append({"metric": ws.cell(r, 1).value, "expected": val(ws.cell(r, 2).value),
                          "downside": val(ws.cell(r, 3).value), "base": val(ws.cell(r, 4).value),
                          "upside": val(ws.cell(r, 5).value)})

    ws = wb["15_Sensitivity"]
    g1 = row_by_label(ws, "GRID 1 —")
    g2 = row_by_label(ws, "GRID 2 —")
    g3 = row_by_label(ws, "GRID 3 —")
    sensitivity = [
        {"title": "Deferred developer fee ($): credit pricing × permanent rate", "format": "usd", "rowFormat": "price", "colFormat": "pct", **grid(ws, g1 + 1, range(g1 + 3, g1 + 8), 1)},
        {"title": "Minimum DCR, Years 1-15: OpEx shock × vacancy shock", "format": "x", "rowFormat": "pct", "colFormat": "pct", **grid(ws, g2 + 1, range(g2 + 2, g2 + 7), 1)},
        {"title": "LP IRR: credit pricing × exit cap", "format": "pct", "rowFormat": "price", "colFormat": "pct", **grid(ws, g3 + 1, range(g3 + 3, g3 + 8), 1)},
    ]
    b = row_by_label(ws, "BREAKEVENS")
    breakevens = [{"label": ws.cell(r, 1).value, "value": val(ws.cell(r, 2).value)}
                  for r in range(b + 1, b + 9) if ws.cell(r, 1).value]

    print(json.dumps({
        "ok": True,
        "warnings": warnings,
        "headline": headline,
        "qc": {"status": report.get("status"),
               "problems": [c for c in report.get("checks", []) if c.get("status") != "PASS"]},
        "tests": tests,
        "sources": sources,
        "proforma": proforma,
        "scenarios": scenarios,
        "sensitivity": sensitivity,
        "breakevens": breakevens,
    }, default=str))


if __name__ == "__main__":
    try:
        if sys.argv[1] == "--warm":
            warm()
        else:
            main(sys.argv[1], sys.argv[2])
    except ImportError:
        sys.exit(68)
    except RuntimeError:
        sys.exit(70)
