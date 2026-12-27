"""Bridge between the API and the skill's portfolio roll-up.

usage: rollup.py < rows.json
Takes one row per underwritten deal (figures already read from its verified
workbook) and applies the skill's own concentration() to them, adding the
verdict mix of each bucket. Nothing is rebuilt.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts"))
from portfolio_rollup import concentration  # noqa: E402

DIMENSIONS = ("state", "syndicator", "construction_lender", "perm_lender")


def mix(rows, total):
    out = []
    for verdict in ("Go", "Conditional", "No-Go"):
        hits = [r for r in rows if r["verdict"] == verdict]
        tdc = sum(r["tdc_total"] for r in hits)
        out.append({"verdict": verdict, "deals": len(hits), "tdc": tdc, "tdcShare": tdc / total if total else 0})
    return out


def main():
    rows = [{**r, "build_status": "OK"} for r in json.load(sys.stdin)]
    conc = concentration(rows)
    dimensions = []
    for key in DIMENSIONS:
        dim = conc["dimensions"][key]
        buckets = []
        for b in dim["buckets"]:
            members = [r for r in rows if (str(r.get(key) or "").strip() or "(not supplied)") == b["bucket"]]
            buckets.append({"bucket": b["bucket"], "deals": b["deals"], "tdc": b["tdc"], "tdcShare": b["tdc_share"],
                            "flagged": b["flagged"], "verdicts": mix(members, b["tdc"])})
        dimensions.append({"key": key, "label": dim["label"], "buckets": buckets})
    print(json.dumps({"dealsCounted": conc["deals_counted"], "totalTdc": conc["portfolio_tdc"],
                      "warnShare": conc["warn_share"], "verdicts": mix(rows, conc["portfolio_tdc"]),
                      "dimensions": dimensions}))


if __name__ == "__main__":
    main()
