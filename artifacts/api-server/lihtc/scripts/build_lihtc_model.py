#!/usr/bin/env python3
"""
build_lihtc_model.py
====================
Deterministic builder for the institutional LIHTC Excel model.

    deal-spec JSON  ->  fully formula-linked .xlsx (19 tabs)

Every number a reader sees is either a blue input on 02_Inputs (registered as a
workbook-scope named range), a blue input row on 03_Unit_Mix / 04_TDC_Budget, or an
Excel formula that traces back to one. Nothing is computed in Python and pasted as a
constant, so the workbook recalculates when an analyst changes an assumption.

Usage
-----
    python build_lihtc_model.py deal.json --out /home/claude/Deal_LIHTC_Model.xlsx
    python /mnt/skills/public/xlsx/scripts/recalc.py /home/claude/Deal_LIHTC_Model.xlsx
    python verify_lihtc_model.py /home/claude/Deal_LIHTC_Model.xlsx --spec deal.json --no-recalc

See ../references/deal-spec-schema.md for every field, ../assets/example_deal.json for a
complete worked spec, and ../references/tab-specifications.md for the tab-by-tab layout
this script produces (the same layout Claude for Excel replicates by hand in Mode B).

Tab map (01-14 keep the names, order and named ranges of the legacy template)
-------
01_Summary            dashboard + verdict (links only)
02_Inputs             single source of truth; every input is a named range
03_Unit_Mix           rent roll by stream (LIHTC / PBV-HAP / market), set-aside metrics
04_TDC_Budget         classified cost ledger; construction interest is a link to 08
05_Eligible_Basis     §42(d) reductions -> boost (NC/rehab only) -> TBL -> bond test
06_Qualified_Basis    unit vs floor-space fraction (lesser controls) -> qualified basis
07_Credit_Calc        federal + state credits, equity sizing, pay-in tranches, acyclic estimate
08_Construction       monthly S-curve draw schedule, funding order, capitalized interest
09_Debt_Sizing        Available NOI -> Max DS -> Max Loan; LTV / policy caps; binding constraint
10_Amortization       annual closed-form schedule with IO months; balloon; Y15 balance
11_Sources_Uses       permanent S&U — deferred developer fee is the derived plug
12_Operations         Year 1 as modeled vs stabilized (sizing) NOI, OpEx by category
13_ProForma_15yr      16 columns, per-stream rents, component escalators, residual waterfall
14_Compliance         PASS / WARN / FAIL battery in six groups -> Go / Conditional / No-Go
15_Sensitivity        gap (pricing x rate), min DCR (OpEx x vacancy), LP IRR (pricing x exit cap)
16_Scenarios          probability-weighted downside / base / upside with floors
17_LP_GP_Economics    Year-15 exit, LP cash flow (credits at face), developer / GP cash flow
18_Assumptions_Vintage vintage stamp, sources, SOURCED / UNSOURCED, aggressive positions
19_8609_Notes         IRS Form 8609 preparation checklist (links, not the form)
"""

import argparse
import datetime as _dt
import json
import sys

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference, Series
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

# ---------------------------------------------------------------------------
# Sheet names (two-digit prefix = tab order; quoted in every cross-sheet ref)
# ---------------------------------------------------------------------------
S_SUM = "01_Summary"
S_IN = "02_Inputs"
S_UM = "03_Unit_Mix"
S_TDC = "04_TDC_Budget"
S_EB = "05_Eligible_Basis"
S_QB = "06_Qualified_Basis"
S_CR = "07_Credit_Calc"
S_CON = "08_Construction"
S_DS = "09_Debt_Sizing"
S_AM = "10_Amortization"
S_SU = "11_Sources_Uses"
S_OPS = "12_Operations"
S_PF = "13_ProForma_15yr"
S_COMP = "14_Compliance"
S_SENS = "15_Sensitivity"
S_SCEN = "16_Scenarios"
S_LPGP = "17_LP_GP_Economics"
S_ASSUM = "18_Assumptions_Vintage"
S_8609 = "19_8609_Notes"

TAB_ORDER = [S_SUM, S_IN, S_UM, S_TDC, S_EB, S_QB, S_CR, S_CON, S_DS, S_AM, S_SU, S_OPS,
             S_PF, S_COMP, S_SENS, S_SCEN, S_LPGP, S_ASSUM, S_8609]

# ---------------------------------------------------------------------------
# Styles (IB convention: blue inputs, black formulas, green cross-sheet links)
# ---------------------------------------------------------------------------
ARIAL = "Arial"
F_BASE = Font(name=ARIAL, size=10)
F_BOLD = Font(name=ARIAL, size=10, bold=True)
F_ITAL = Font(name=ARIAL, size=9, italic=True, color="595959")
F_TITLE = Font(name=ARIAL, size=14, bold=True, color="1F3864")
F_HDR = Font(name=ARIAL, size=10, bold=True, color="FFFFFF")
F_INPUT = Font(name=ARIAL, size=10, color="0070C0")
F_INPUT_B = Font(name=ARIAL, size=10, color="0070C0", bold=True)
F_LINK = Font(name=ARIAL, size=10, color="008000")
F_LINK_B = Font(name=ARIAL, size=10, color="008000", bold=True)
F_FLAG = Font(name=ARIAL, size=10, bold=True, color="C00000")
F_VERDICT = Font(name=ARIAL, size=16, bold=True)

FILL_HDR = PatternFill("solid", fgColor="1F3864")
FILL_SEC = PatternFill("solid", fgColor="D9E1F2")
FILL_INPUT = PatternFill("solid", fgColor="DEEAF6")
FILL_OUT = PatternFill("solid", fgColor="E2EFDA")
FILL_CALC = PatternFill("solid", fgColor="F2F2F2")
FILL_BASE = PatternFill("solid", fgColor="FFF2CC")
FILL_GREEN = PatternFill("solid", fgColor="C6EFCE")
FILL_YELLOW = PatternFill("solid", fgColor="FFEB9C")
FILL_RED = PatternFill("solid", fgColor="FFC7CE")

THIN = Side(style="thin", color="BFBFBF")
B_BOTTOM = Border(bottom=Side(style="thin", color="1F3864"))
B_TOP = Border(top=Side(style="thin", color="1F3864"))
B_BOX = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)

NF_USD = '$#,##0_);($#,##0);"-"_)'
NF_USD2 = '$#,##0.00_);($#,##0.00);"-"_)'
NF_PCT = "0.00%"
NF_PCT1 = "0.0%"
NF_PCT4 = "0.0000%"
NF_X = '0.00"x"'
NF_BPS = '#,##0" bps"'
NF_PP = '0.0" pp"'
NF_INT = "#,##0"
NF_NUM2 = "#,##0.00"
NF_NUM4 = "0.0000"
NF_GEN = "General"
NF_DATE = "yyyy-mm-dd"

OPEX_CATS = [  # (key, display, default growth) — management fee is % of EGI, handled separately
    ("taxes", "Real estate taxes / PILOT", 0.030),
    ("insurance", "Insurance", 0.060),
    ("utilities", "Utilities (owner-paid)", 0.035),
    ("repairs_maintenance", "Repairs & maintenance", 0.030),
    ("payroll", "Payroll & benefits", 0.035),
    ("admin", "Administrative & compliance", 0.030),
    ("marketing", "Marketing & leasing", 0.025),
    ("other", "Other operating (incl. services / security)", 0.030),
]
OPEX_KEYS = [k for k, _, _ in OPEX_CATS]

BUDGET_CATS = ["land", "acq_building", "hard", "contingency", "soft", "financing", "reserves",
               "developer_fee", "other"]
CLASSIFICATIONS = ["Non-depreciable", "Residential (TC)", "Commercial", "Amortized", "Expensed"]
DEAL_TYPES = ["9_pct_NC", "9_pct_acq_rehab", "4_pct_bond_NC", "4_pct_bond_acq_rehab"]
RENT_BASES = ["lihtc", "pbv_hap", "market"]
PAYIN_PHASES = ["closing", "construction", "completion", "stabilization", "8609"]

SCENARIO_DEFAULTS = {
    "downside": dict(probability=0.25, tdc_overrun_pct=0.05, pricing_delta=-0.04, perm_rate_delta_bps=75,
                     rent_growth_delta=-0.01, opex_growth_delta=0.01, vacancy_delta=0.02, exit_cap_delta_bps=50,
                     narrative="Correlated stress: hard-cost overrun during construction, credit pricing softens "
                               "at closing, permanent rate resets higher at conversion, AMI-driven rent growth "
                               "lags expense growth, lease-up vacancy runs long. Not worst-case-on-everything."),
    "base": dict(probability=0.50, tdc_overrun_pct=0.0, pricing_delta=0.0, perm_rate_delta_bps=0,
                 rent_growth_delta=0.0, opex_growth_delta=0.0, vacancy_delta=0.0, exit_cap_delta_bps=0,
                 narrative="Stated underwriting assumptions: GC contract, syndicator LOI pricing, lender term sheet."),
    "upside": dict(probability=0.25, tdc_overrun_pct=-0.02, pricing_delta=0.02, perm_rate_delta_bps=-25,
                   rent_growth_delta=0.005, opex_growth_delta=-0.005, vacancy_delta=-0.01, exit_cap_delta_bps=-25,
                   narrative="Contingency released, pricing firms with CRA demand, rate cushion unused, AMI growth "
                             "outpaces expenses."),
}
SENS_DEFAULTS = {
    "pricing_steps": [-0.06, -0.03, 0.0, 0.03, 0.06],
    "perm_rate_steps_bps": [-50, -25, 0, 25, 50],
    "opex_delta_steps": [-0.05, 0.0, 0.05, 0.10, 0.15],
    "vacancy_delta_steps": [-0.02, 0.0, 0.02, 0.04, 0.06],
    "exit_cap_steps_bps": [-100, -50, 0, 50, 100],
}
# Which spec source key backs each input name (for 18_Assumptions_Vintage); critical ones WARN on 14
SOURCE_MAP = {
    "APPLICABLE_PCT": ("applicable_pct", True), "APPLICABLE_PCT_ACQ": ("applicable_pct", False),
    "BOOST_MULT": ("boost", True), "TBL": ("tbl", False), "CREDIT_PRICING": ("credit_pricing", True),
    "INVESTOR_ADJ": ("credit_pricing", False), "STATE_CREDIT_PRICING": ("state_credit", False),
    "PERM_RATE": ("perm_rate", True), "PERM_AMORT": ("perm_rate", False), "PERM_TERM": ("perm_rate", False),
    "DCR_REQUIRED": ("perm_rate", False), "PERM_LOAN_INPUT": ("perm_loan", False),
    "CONSTR_RATE": ("construction_loan", True), "CONSTR_LOAN": ("construction_loan", False),
    "CONSTR_TERM_MO": ("construction_loan", False),
    "VACANCY_PCT": ("vacancy", True), "OTHER_INCOME_Y1": ("other_income", False),
    "OPEX_TAXES": ("opex", True), "OPEX_INSURANCE": ("opex", True), "OPEX_UTILITIES": ("opex", False),
    "OPEX_RM": ("opex", False), "OPEX_PAYROLL": ("opex", False), "OPEX_ADMIN": ("opex", False),
    "OPEX_MARKETING": ("opex", False), "OPEX_OTHER": ("opex", False), "MGMT_FEE_PCT": ("opex", False),
    "REPL_RESERVE_PU": ("reserves", False),
    "RENT_GROWTH": ("rent_growth", True), "G_RENT_HAP": ("rent_growth", False), "G_RENT_MARKET": ("rent_growth", False),
    "OPEX_GROWTH": ("opex_growth", False), "INSURANCE_GROWTH": ("opex_growth", False),
    "DEV_FEE_CAP": ("qap_caps", True), "POGC_CAP": ("qap_caps", False), "TBL_HEADROOM_CAP": ("qap_caps", False),
    "MIN_REHAB_PU": ("qap_caps", False), "MIN_REHAB_PCT": ("qap_caps", False),
    "BOND_PROCEEDS": ("bond_proceeds", True), "STATE_SH_FLOOR": ("bond_proceeds", False),
    "EXIT_CAP": ("exit_cap", False), "SELLING_COSTS_PCT": ("exit_cap", False),
    "SOFT1_AMT": ("soft_sources", True), "SOFT2_AMT": ("soft_sources", False), "SOFT3_AMT": ("soft_sources", False),
    "SOFT4_AMT": ("soft_sources", False), "GRANTS": ("soft_sources", False),
    "LP_AM_FEE_Y1": ("partnership", False), "GP_FEE_Y1": ("partnership", False), "LP_CASH_SHARE": ("partnership", False),
    "LP_EXIT_SHARE": ("partnership", False), "PAYIN_1_PCT": ("pay_in", True),
    "LP_IRR_HURDLE": ("hurdles", False),
}


def ycol(t):
    """Year t -> column letter. C = Year 0, D = Y1 ... R = Y15, S = Y16."""
    return get_column_letter(3 + t)


def mcol(m):
    """Month m (1-based) -> column letter on 08_Construction. D = month 1."""
    return get_column_letter(3 + m)


def q(sheet):
    return f"'{sheet}'"


def ref(sheet, addr):
    return f"{q(sheet)}!{addr}"


def get(d, path, default=None):
    cur = d
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur or cur[part] is None:
            return default
        cur = cur[part]
    return cur


def parse_date(s):
    if isinstance(s, _dt.datetime):
        return s.date()
    if isinstance(s, _dt.date):
        return s
    parsed = _dt.date.fromisoformat(str(s))
    if parsed.isoformat() != s or parsed.year < 1900:
        raise ValueError('Expected YYYY-MM-DD from 1900 onward')
    return parsed


# ---------------------------------------------------------------------------
# Builder
# ---------------------------------------------------------------------------
class ModelBuilder:
    def __init__(self, spec):
        self.spec = spec
        self.wb = Workbook()
        self.wb.remove(self.wb.active)
        self.names = {}          # name -> absolute reference
        self.rows = {}           # sheet -> {key: row}
        self.ws = {}
        self.registry = []       # (name, label, kind, source_key, critical) for 18
        d = spec.get("deal", {}) or {}
        self.deal_type = d.get("deal_type", "4_pct_bond_NC")
        self.is_4pct = self.deal_type.startswith("4")
        self.is_acq_rehab = "acq_rehab" in self.deal_type
        con = spec.get("construction", {}) or {}
        term = int(con.get("term_months", 24) or 24)
        months = int(con.get("construction_months", 18) or 18)
        n = max(24, term, months)
        self.n_months = min(60, int(-(-n // 12) * 12))   # round up to a multiple of 12, cap 60
        self.unit_rows = 20
        self.budget_lines = self._budget_lines()
        self.soft_sources = (spec.get("debt", {}) or {}).get("soft_sources") or []
        self.sources = (spec.get("assumption_vintage", {}) or {}).get("sources") or {}

    # ------------------------------------------------------------------ utils
    def sheet(self, name):
        ws = self.wb.create_sheet(name)
        self.ws[name] = ws
        self.rows[name] = {}
        ws.sheet_view.showGridLines = False
        return ws

    def register(self, name, sheet, addr):
        col = "".join(ch for ch in addr if ch.isalpha())
        row = "".join(ch for ch in addr if ch.isdigit())
        self.names[name] = f"{q(sheet)}!${col}${row}"

    def put(self, ws, addr, value, font=F_BASE, fmt=None, fill=None, align=None, border=None):
        c = ws[addr]
        c.value = value
        c.font = font
        if fmt:
            c.number_format = fmt
        if fill:
            c.fill = fill
        if align:
            c.alignment = align
        if border:
            c.border = border
        return c

    def inp(self, ws, addr, value, fmt=None, name=None, note=None, bold=False):
        c = self.put(ws, addr, value, font=F_INPUT_B if bold else F_INPUT, fmt=fmt, fill=FILL_INPUT)
        if name:
            self.register(name, ws.title, addr)
        if note:
            c.comment = Comment(note, "model")
        return c

    def link(self, ws, addr, formula, fmt=None, name=None, bold=False):
        c = self.put(ws, addr, formula, font=F_LINK_B if bold else F_LINK, fmt=fmt)
        if name:
            self.register(name, ws.title, addr)
        return c

    def calc(self, ws, addr, formula, fmt=None, name=None, bold=False, out=False, fill=None):
        c = self.put(ws, addr, formula, font=F_BOLD if (bold or out) else F_BASE, fmt=fmt,
                     fill=FILL_OUT if out else fill)
        if name:
            self.register(name, ws.title, addr)
        return c

    def label(self, ws, addr, text, bold=False, indent=0, italic=False):
        if isinstance(text, str) and text[:1] in "=+-@":
            text = "\u200b" + text  # zero-width space so Excel/LibreOffice never parse a label as a formula
        f = F_BOLD if bold else (F_ITAL if italic else F_BASE)
        return self.put(ws, addr, text, font=f, align=Alignment(indent=indent))

    def title(self, ws, text, subtitle=None):
        self.put(ws, "A1", text, font=F_TITLE)
        if subtitle:
            self.put(ws, "A2", subtitle, font=F_ITAL)
        ws.row_dimensions[1].height = 22

    def section(self, ws, row, text, ncols=8, first_col=1):
        for ci in range(first_col, first_col + ncols):
            cell = ws.cell(row=row, column=ci)
            cell.fill = FILL_HDR
            cell.font = F_HDR
        ws.cell(row=row, column=first_col).value = text

    def subsection(self, ws, row, text, ncols=8, first_col=1):
        for ci in range(first_col, first_col + ncols):
            cell = ws.cell(row=row, column=ci)
            cell.fill = FILL_SEC
            cell.font = F_BOLD
        ws.cell(row=row, column=first_col).value = text

    def header_row(self, ws, row, headers, first_col=1, fill=FILL_SEC):
        for i, h in enumerate(headers):
            c = ws.cell(row=row, column=first_col + i)
            c.value = h
            c.font = F_BOLD
            c.fill = fill
            c.border = B_BOTTOM
            c.alignment = Alignment(horizontal="center" if i > 0 else "left", wrap_text=True)

    def widths(self, ws, spec):
        for col, w in spec.items():
            ws.column_dimensions[col].width = w

    def year_header(self, ws, row, label="Year", first_year=1, last_year=16, with_y0=False):
        self.put(ws, f"A{row}", label, font=F_BOLD, fill=FILL_SEC)
        self.put(ws, f"B{row}", "Driver / total", font=F_BOLD, fill=FILL_SEC)
        if with_y0:
            self.put(ws, f"C{row}", 0, font=F_BOLD, fill=FILL_SEC, fmt="0", align=Alignment(horizontal="center"))
        else:
            self.put(ws, f"C{row}", "", fill=FILL_SEC)
        for t in range(first_year, last_year + 1):
            self.put(ws, f"{ycol(t)}{row}", t, font=F_BOLD, fill=FILL_SEC, fmt="0",
                     align=Alignment(horizontal="center"))

    def status_cf(self, ws, rng):
        """PASS / WARN / FAIL / OK / ERROR conditional formats on a status range."""
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"PASS"'], fill=FILL_GREEN))
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"OK"'], fill=FILL_GREEN))
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"WARN"'], fill=FILL_YELLOW))
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"CHECK"'], fill=FILL_YELLOW))
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"FAIL"'], fill=FILL_RED, font=F_FLAG))
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"ERROR"'], fill=FILL_RED, font=F_FLAG))

    def _budget_lines(self):
        """Normalise the spec budget into ordered lines; the construction-interest line is always a link to 08."""
        lines = []
        for b in self.spec.get("budget") or []:
            cat = (b.get("category") or "other").lower()
            if cat not in BUDGET_CATS:
                cat = "other"
            cls = b.get("classification") or {
                "land": "Non-depreciable", "reserves": "Non-depreciable", "financing": "Amortized",
                "acq_building": "Residential (TC)"}.get(cat, "Residential (TC)")
            elig = b.get("eligible")
            if elig is None:
                elig = 1 if cat in ("hard", "contingency", "soft", "developer_fee") else 0
            if cat == "acq_building":
                elig = 0  # acquisition basis is carried separately on 05 (no boost, own applicable %)
            lines.append(dict(name=b.get("name", cat.title()), amount=float(b.get("amount", 0) or 0), category=cat,
                              classification=cls if cls in CLASSIFICATIONS else "Residential (TC)",
                              eligible=int(bool(elig)), pogc=int(bool(b.get("pogc", False))), note=b.get("note", "")))
        return lines

    # ------------------------------------------------------------- 02_Inputs
    def build_inputs(self):
        sp = self.spec
        ws = self.sheet(S_IN)
        self.title(ws, "02 · Inputs — single source of truth",
                   "Blue cells are inputs; every one is a named range referenced by downstream formulas. "
                   "Black cells on this tab are derived. Do not hard-code any number elsewhere.")
        self.widths(ws, {"A": 3, "B": 50, "C": 18, "D": 12, "E": 74})
        self.header_row(ws, 4, ["", "Assumption", "Value", "Unit", "Source / note"])
        r = 5
        d = sp.get("deal", {}) or {}
        av = sp.get("assumption_vintage", {}) or {}
        cr = sp.get("credit", {}) or {}
        sc = cr.get("state_credit", {}) or {}
        fe = sp.get("fees", {}) or {}
        con = sp.get("construction", {}) or {}
        op = sp.get("operations", {}) or {}
        gr = op.get("growth", {}) or {}
        gx = gr.get("opex", {}) or {}
        de = sp.get("debt", {}) or {}
        pm = de.get("perm", {}) or {}
        ex = sp.get("exit", {}) or {}
        hu = sp.get("hurdles", {}) or {}
        bm = sp.get("benchmarks", {}) or {}
        up = sp.get("upstream", {}) or {}
        sens = {**SENS_DEFAULTS, **(sp.get("sensitivity") or {})}

        def sec(text):
            nonlocal r
            self.section(ws, r, text, ncols=5)
            r += 1

        FMT = {"usd": NF_USD, "pct": NF_PCT, "pct4": NF_PCT4, "x": NF_X, "int": NF_INT, "num": NF_NUM2, "num4": NF_NUM4,
               "text": NF_GEN, "bps": NF_BPS, "flag": "0", "year": "0", "usd2": NF_USD2, "date": NF_DATE, "pp": NF_PP}

        def add(label, name, value, kind="num", note="", dv=None, derived=False):
            """One input row. Keyed inputs (SOURCE_MAP) get a blue source-string cell in E that 18 tests
            for SOURCED / UNSOURCED; the explanatory note becomes a cell comment so it is never mistaken
            for a source. Unkeyed inputs show the note in E as italic guidance."""
            nonlocal r
            self.label(ws, f"B{r}", label)
            if derived:
                self.calc(ws, f"C{r}", value, FMT.get(kind, NF_NUM2), name=name)
            else:
                self.inp(ws, f"C{r}", value, FMT.get(kind, NF_NUM2), name=name, note=note or None)
            self.put(ws, f"D{r}", kind if kind not in ("num", "text", "flag", "num4") else "", font=F_ITAL)
            key, critical = SOURCE_MAP.get(name, (None, False))
            if key:
                self.inp(ws, f"E{r}", self.sources.get(key, "") or "", NF_GEN)
                self.register(f"SRC_{name}", ws.title, f"E{r}")
            else:
                self.put(ws, f"E{r}", note, font=F_ITAL)
            self.registry.append((name, label, kind, key, critical, r))
            if dv:
                dv.add(ws[f"C{r}"])
            r += 1

        dv_deal = DataValidation(type="list", formula1='"' + ",".join(DEAL_TYPES) + '"', allow_blank=False)
        dv_obbba = DataValidation(type="list", formula1='"pre_obbba,post_obbba,n_a"', allow_blank=False)
        dv_setaside = DataValidation(type="list", formula1='"40_60,20_50,average_income"', allow_blank=False)
        dv_flag = DataValidation(type="list", formula1='"0,1"', allow_blank=False)
        dv_mode = DataValidation(type="list", formula1='"constrained,upstream"', allow_blank=False)
        dv_phase = DataValidation(type="list", formula1='"' + ",".join(PAYIN_PHASES) + '"', allow_blank=False)
        dv_feebasis = DataValidation(type="list", formula1='"eligible_basis_ex_fee,eligible_basis,tdc_ex_fee_land"', allow_blank=False)
        dv_exit = DataValidation(type="list", formula1='"fmv,rofr_min"', allow_blank=False)
        dv_verdict = DataValidation(type="list", formula1='"Go,Conditional,No-Go"', allow_blank=True)
        for dv in (dv_deal, dv_obbba, dv_setaside, dv_flag, dv_mode, dv_phase, dv_feebasis, dv_exit, dv_verdict):
            ws.add_data_validation(dv)

        # ---- Deal identity
        sec("DEAL IDENTITY")
        add("Deal name", "DEAL_NAME", d.get("deal_name", "Deal"), "text")
        add("Sponsor / developer", "SPONSOR", d.get("sponsor", ""), "text")
        add("Address / submarket", "ADDRESS", d.get("address", ""), "text")
        add("State (two-letter)", "DEAL_STATE", d.get("deal_state", ""), "text", "Drives which QAP / agency conventions apply")
        add("Deal type", "DEAL_TYPE", self.deal_type, "text", "9_pct_NC / 9_pct_acq_rehab / 4_pct_bond_NC / 4_pct_bond_acq_rehab", dv_deal)
        add("Is 4% bond deal (1/0)", "IS_4PCT", '=IF(LEFT(DEAL_TYPE,1)="4",1,0)', "flag", derived=True)
        add("Is acquisition / rehab (1/0)", "IS_ACQ_REHAB", '=IF(ISNUMBER(SEARCH("acq_rehab",DEAL_TYPE)),1,0)', "flag", derived=True)
        add("Placed-in-service year", "PIS_YEAR", int(d["pis_year"]), "year")
        add("Placed-in-service month (1-12)", "PIS_MONTH", int(d.get("pis_month", 1) or 1), "int", "Drives the §42(f)(2) first-year proration default")
        add("Total residential units", "TOTAL_UNITS", int(d.get("total_units", 0) or 0), "int", "Must equal the 03 rent-roll total (UNIT_CHECK = 0)")
        lihtc_units = d.get("lihtc_units")
        if lihtc_units is None:
            lihtc_units = sum(int(u.get("units", 0)) for u in (sp.get("unit_mix") or []) if int(u.get("lihtc", 1)))
        add("LIHTC (low-income) units", "LIHTC_UNITS", int(lihtc_units), "int", "Must equal the 03 LIHTC-flagged total (LIHTC_UNIT_CHECK = 0)")
        add("Minimum set-aside election", "SETASIDE_ELECT", d.get("setaside_election", "40_60"), "text", "§42(g)(1): 40_60 / 20_50 / average_income", dv_setaside)
        add("OBBBA status (4% bond test)", "OBBBA_STATUS", d.get("obbba_status", "post_obbba" if self.is_4pct else "n_a"), "text",
            "post_obbba = 25% test (bonds issued after 12/31/2025); pre_obbba = 50%; n_a for 9%", dv_obbba)
        add("State bond-test safe-harbor floor", "STATE_SH_FLOOR", float(d.get("state_safe_harbor_floor", 0) or 0), "pct", "State floor above the federal test (e.g. 0.28). 0 = none")
        add("QCT / DDA / state-designated boost tract (1/0)", "QCT_DDA", int(bool(d.get("qct_dda", False))), "flag", "Documented designation required before claiming the 130% boost", dv_flag)

        sec("STATUTORY SET-ASIDE CONSTANTS (§42(g)(1) — change only if the statute does)")
        add("20-50 election — minimum share of units", "SA_2050_UNITS", 0.20, "pct")
        add("20-50 election — maximum AMI", "SA_2050_AMI", 0.50, "pct")
        add("40-60 election — minimum share of units", "SA_4060_UNITS", 0.40, "pct")
        add("40-60 election — maximum AMI", "SA_4060_AMI", 0.60, "pct")
        add("Average-income election — maximum unit AMI", "SA_AVG_MAX_AMI", 0.80, "pct")
        add("Average-income election — maximum average AMI", "SA_AVG_AVG_AMI", 0.60, "pct")
        add("Average-income election — minimum share of units", "SA_AVG_UNITS", 0.40, "pct")

        # ---- Vintage
        sec("ASSUMPTION VINTAGE (drives the freshness tests on 14)")
        add("Vintage label", "VINTAGE_LABEL", av.get("label", ""), "text")
        add("Vintage date", "VINTAGE_DATE", parse_date(av.get("date")), "date")
        add("Build date", "BUILD_DATE", parse_date(d.get("build_date")), "date")
        add("Analyst", "ANALYST", d.get("analyst", ""), "text")
        add("AMI / MTSP rent limits effective date", "AMI_EFF_DATE", parse_date(av.get("ami_effective_date")), "date", "HUD MTSP limits — cite the table year")
        add("Utility allowance effective date", "UA_EFF_DATE", parse_date(av.get("ua_effective_date")), "date", "PHA schedule / HUD USM / engineering model")
        add("QAP year applied", "QAP_YEAR", int(av["qap_year"]), "year")
        add("Vintage age WARN threshold", "VINTAGE_MAX_DAYS", int(hu.get("vintage_max_days", 90)), "int")
        add("AMI limits age WARN threshold", "AMI_MAX_AGE_DAYS", int(hu.get("ami_max_age_days", 400)), "int")
        add("Utility allowance age WARN threshold", "UA_MAX_AGE_DAYS", int(hu.get("ua_max_age_days", 400)), "int")

        # ---- Credit & basis
        sec("CREDIT & BASIS (§42)")
        default_pct = 0.04 if self.is_4pct else 0.09
        add("Applicable percentage — NC / rehab basis", "APPLICABLE_PCT", float(cr.get("applicable_pct", default_pct)), "pct4", "9% floor (§42(b)(2)) / 4% floor (§42(b)(3)) or IRS monthly rate")
        add("Applicable percentage — acquisition basis", "APPLICABLE_PCT_ACQ", float(cr.get("applicable_pct_acq", 0.04)), "pct4", "Acquisition credit is always the 4% rate")
        add("Basis boost multiplier (NC / rehab only)", "BOOST_MULT", float(cr.get("boost_multiplier", 1.30 if d.get("qct_dda") else 1.00)), "num",
            "1.30 if QCT / DDA / state-designated, else 1.00 — never applied to acquisition basis (§42(d)(5)(B))")
        add("Threshold basis limit (TBL) — 0 = not set", "TBL", float(cr.get("tbl", 0) or 0), "usd", "State high-cost test basis limit, if any")
        add("TBL headroom cap (eligible / TBL)", "TBL_HEADROOM_CAP", float(cr.get("tbl_headroom_cap", 1.30)), "num")
        add("§42(d)(5)(A) federal grant basis reduction", "FED_GRANT_RED", float(cr.get("federal_grant_reduction", 0) or 0), "usd")
        add("§42(d)(5)(C) historic credit basis reduction", "HTC_RED", float(cr.get("htc_basis_reduction", 0) or 0), "usd")
        add("§42(k) non-qualified non-recourse reduction", "NQNR_RED", float(cr.get("nqnr_reduction", 0) or 0), "usd")
        add("Annual credit requested / allocated — 0 = qualified-basis credit", "CREDIT_REQUESTED", float(cr.get("credit_requested", 0) or 0), "usd",
            "9% allocation from the HFA; leave 0 to size at the qualified-basis ceiling")
        add("Per-project annual credit cap — 0 = none", "CREDIT_CAP_PROJECT", float(cr.get("credit_cap_project", 0) or 0), "usd", "QAP per-project / per-developer cap")
        add("Credit pricing ($ per $1 of federal credit)", "CREDIT_PRICING", float(cr.get("credit_pricing", 0.90)), "num4", "Syndicator LOI")
        add("Investor cost adjustments (deducted from gross equity)", "INVESTOR_ADJ", float(cr.get("investor_adjustments", 0) or 0), "usd", "Syndication costs, reserves funded by investor, bridge fees")
        fyp = cr.get("first_year_proration_pct")
        if fyp is None:
            fyp = round((13 - int(d.get("pis_month", 1) or 1)) / 12.0, 4)
        add("§42(f)(2) first-year credit proration", "FIRST_YEAR_PRORATION", float(fyp), "pct", "Share of the Year-1 credit earned; remainder is claimed in Year 11")

        # ---- State credit
        sec("STATE CREDIT OVERLAY (optional)")
        add("State credit enabled (1/0)", "STATE_CREDIT_ON", int(bool(sc.get("enabled", False))), "flag", "", dv_flag)
        add("State annual credit — explicit amount (0 = use ratio)", "STATE_CREDIT_ANNUAL_INPUT", float(sc.get("annual_amount", 0) or 0), "usd")
        add("State credit as ratio of federal annual credit", "STATE_CREDIT_RATIO", float(sc.get("ratio_to_federal", 0) or 0), "pct")
        add("State credit period (years)", "STATE_CREDIT_YEARS", int(sc.get("years", 10) or 10), "int", "Certificated / one-year credits: set 1")
        add("State credit pricing ($ per $1)", "STATE_CREDIT_PRICING", float(sc.get("pricing", 0.75) or 0), "num4", "State QAP controls basis and timing — specialist review")

        # ---- Pay-in
        sec("EQUITY PAY-IN SCHEDULE (share of total tax-credit equity)")
        tranches = cr.get("pay_in_tranches") or [
            {"trigger": "Closing", "phase": "closing", "year": 0, "pct": 0.15},
            {"trigger": "Construction completion / C of O", "phase": "completion", "year": 1, "pct": 0.60},
            {"trigger": "Stabilization / conversion", "phase": "stabilization", "year": 2, "pct": 0.15},
            {"trigger": "8609 / cost certification", "phase": "8609", "year": 2, "pct": 0.10},
        ]
        for i in range(1, 5):
            t = tranches[i - 1] if i - 1 < len(tranches) else {"trigger": f"Tranche {i}", "phase": "8609", "year": 3, "pct": 0.0}
            add(f"Tranche {i} — trigger", f"PAYIN_{i}_NAME", t.get("trigger", f"Tranche {i}"), "text")
            add(f"Tranche {i} — phase", f"PAYIN_{i}_PHASE", t.get("phase", "8609"), "text", "closing funds the draw schedule; closing/construction/completion count toward the completion S&U", dv_phase)
            add(f"Tranche {i} — year paid (0 = closing)", f"PAYIN_{i}_YEAR", int(t.get("year", 0)), "int")
            add(f"Tranche {i} — share of equity", f"PAYIN_{i}_PCT", float(t.get("pct", 0) or 0), "pct")

        # ---- Fees & partnership
        sec("DEVELOPER FEE, CAPS & PARTNERSHIP TERMS")
        add("Developer fee cap (% of denominator)", "DEV_FEE_CAP", float(fe.get("dev_fee_cap_pct", 0.15)), "pct", "Use the MOST restrictive funder cap")
        add("Developer fee cap denominator", "DEV_FEE_CAP_BASIS", fe.get("dev_fee_cap_basis", "eligible_basis_ex_fee"), "text", "eligible_basis_ex_fee / eligible_basis / tdc_ex_fee_land", dv_feebasis)
        add("Profit + overhead + general conditions cap (% of hard cost base)", "POGC_CAP", float(fe.get("pogc_cap_pct", 0.14)), "pct", "0.14 standard / 0.12 identity-of-interest (state-specific)")
        add("§42(e) minimum rehab per unit", "MIN_REHAB_PU", float(fe.get("min_rehab_per_unit", 0) or 0), "usd", "Greater of the statutory floor and the QAP minimum; acq/rehab only")
        add("§42(e) minimum rehab % of acquisition basis", "MIN_REHAB_PCT", float(fe.get("min_rehab_pct", 0.10) or 0), "pct")
        add("Cash developer fee paid at closing (% of cash fee)", "DEV_FEE_CASH_CLOSING_PCT", float(fe.get("dev_fee_cash_at_closing_pct", 0.20)), "pct")
        add("Cash developer fee paid at completion (% of cash fee)", "DEV_FEE_CASH_COMPLETION_PCT", float(fe.get("dev_fee_cash_at_completion_pct", 0.40)), "pct", "Remainder paid at the final-tranche year")
        add("Year the final cash fee installment is paid", "DEV_FEE_FINAL_YEAR", int(fe.get("dev_fee_final_year", 2)), "int")
        add("Interest accrued on deferred developer fee", "DDF_RATE", float(fe.get("ddf_rate", 0.0) or 0), "pct", "Often 0%; some LPAs accrue AFR")
        add("Deferred fee WARN threshold (% of total fee)", "DDF_WARN_PCT", float(fe.get("ddf_warn_pct", 0.50)), "pct")
        add("Deferred fee target payoff (years) — WARN beyond", "DDF_TARGET_PAYOFF_YEARS", int(fe.get("ddf_target_payoff_years", 10)), "int")
        add("Deferred fee maximum payoff (years) — FAIL beyond", "DDF_MAX_PAYOFF_YEARS", int(fe.get("ddf_max_payoff_years", 15)), "int", "Fee not reasonably expected to be paid is at risk of basis exclusion")
        add("Deferred fee paid before residual-receipts lenders (1/0)", "DDF_BEFORE_RR", int(bool(fe.get("ddf_before_rr", True))), "flag", "0 = RR lenders take their split first", dv_flag)
        add("LP asset management fee — Year 1", "LP_AM_FEE_Y1", float(fe.get("lp_am_fee_y1", 0) or 0), "usd")
        add("LP asset management fee growth", "LP_AM_FEE_GROWTH", float(fe.get("lp_am_fee_growth", 0.03)), "pct")
        add("GP partnership management fee — Year 1", "GP_FEE_Y1", float(fe.get("gp_fee_y1", 0) or 0), "usd")
        add("GP partnership management fee growth", "GP_FEE_GROWTH", float(fe.get("gp_fee_growth", 0.03)), "pct")
        add("Residual-receipts lenders' split of remaining cash", "RR_LENDER_SPLIT", float(fe.get("rr_lender_split", 0.50)), "pct", "Applied to cash remaining after fees (and DDF if DDF_BEFORE_RR = 1)")
        add("LP share of remaining cash flow", "LP_CASH_SHARE", float(fe.get("lp_cash_share", 0.10)), "pct", "Per LPA; GP receives the balance")
        add("LP share of net exit proceeds", "LP_EXIT_SHARE", float(fe.get("lp_exit_share", 0.10)), "pct", "Per LPA capital-transaction waterfall")

        # ---- Bond test
        sec("TAX-EXEMPT BOND TEST (4% deals)")
        add("Federal test — pre-OBBBA threshold", "BOND_TEST_PRE_OBBBA", float(get(sp, "bond.pre_obbba_threshold", 0.50)), "pct")
        add("Federal test — post-OBBBA threshold", "BOND_TEST_POST_OBBBA", float(get(sp, "bond.post_obbba_threshold", 0.25)), "pct")
        add("Federal threshold (from OBBBA status)", "BOND_FED_THRESHOLD",
            '=IF(OBBBA_STATUS="pre_obbba",BOND_TEST_PRE_OBBBA,IF(OBBBA_STATUS="post_obbba",BOND_TEST_POST_OBBBA,0))', "pct", derived=True)
        add("State safe-harbor floor (from deal identity)", "BOND_STATE_FLOOR", "=STATE_SH_FLOOR", "pct", derived=True)
        _proceeds = float(get(sp, "bond.proceeds", de.get("bond_proceeds", 0)) or 0)
        add("Tax-exempt bond proceeds financing the building", "BOND_PROCEEDS", _proceeds, "usd",
            "Numerator EXCLUDES issuance costs (§147). Re-run whenever bond sizing changes")
        _post25_default = _proceeds if str(get(sp, "deal.obbba_status", "")) == "post_obbba" else 0.0
        add("Bond proceeds from issuances after 12/31/2025", "BOND_PROCEEDS_POST2025",
            float(get(sp, "bond.proceeds_post_2025", _post25_default) or 0), "usd",
            "OBBBA sub-condition numerator. Defaults to the full proceeds on a post-OBBBA deal (all-new issuance); "
            "set it explicitly when any pre-2026 volume-cap allocation is being recycled")
        add("OBBBA new-issuance minimum (share of aggregate basis)", "BOND_NEW_ISSUE_MIN",
            float(get(sp, "bond.new_issue_min", 0.05)), "pct",
            "P.L. 119-21: the 25% threshold applies only if at least this share of aggregate basis is financed by post-2025 issuance")
        add("Bond-test cushion WARN threshold (percentage points)", "BOND_CUSHION_WARN_PP", float(get(sp, "bond.cushion_warn_pp", 3.0)), "num")
        add("OBBBA 25% test — first year of bond issuance it applies to", "OBBBA_BOND_YEAR", int(get(sp, "bond.obbba_bond_year", 2026)), "year",
            "Bonds issued after 12/31/2025 (statutory); PIS year is the proxy tested on 14")

        # ---- Construction
        sec("CONSTRUCTION PERIOD (08 monthly draw schedule)")
        loan_amt = con.get("loan_amount")
        add("Construction loan commitment (0 = size to peak balance)", "CONSTR_LOAN", float(loan_amt) if loan_amt else "=ROUNDUP(PEAK_CONSTR_BALANCE,-3)", "usd",
            "Lender term sheet; a 0 in the spec sizes the commitment to the modeled peak balance" if not loan_amt else "Lender term sheet")
        add("Construction interest rate (all-in)", "CONSTR_RATE", float(con.get("rate", 0.075)), "pct", "Index + spread + underwriting cushion")
        add("Construction loan term to conversion (months)", "CONSTR_TERM_MO", int(con.get("term_months", 24)), "int", "Must cover construction + lease-up + stabilization + pay-in constraints")
        add("Construction duration (months of draws)", "CONSTR_MONTHS", int(con.get("construction_months", 18)), "int")
        add("Lease-up / stabilization months after completion", "LEASEUP_MONTHS", int(con.get("leaseup_months", 6)), "int")
        add("S-curve steepness (0 = straight-line draws)", "S_CURVE_STEEP", float(con.get("s_curve_steepness", 6.0)), "num", "Logistic S-curve over the construction months; 6 is a standard curve")
        add("Soft / public sources drawn during construction (share)", "SOFT_AT_CLOSING_PCT", float(con.get("soft_at_closing_pct", 1.0)), "pct", "Cheaper money is drawn before construction debt")
        add("Average draw factor (sanity comparison only)", "CONSTR_DRAW_FACTOR", float(con.get("draw_factor", 0.55)), "pct", "Legacy average-balance method; the schedule computes interest on the drawn balance")

        # ---- Operations
        sec("OPERATIONS — REVENUE (Year 1)")
        add("Residential vacancy & collection — LIHTC units", "VACANCY_PCT", float(op.get("vacancy_pct", 0.05)), "pct", "Applied to LIHTC rental income only")
        add("Vacancy & collection — PBV / HAP units", "VACANCY_PCT_HAP", float(op.get("vacancy_pct_hap", 0.03)), "pct")
        add("Vacancy & collection — market units", "VACANCY_PCT_MARKET", float(op.get("vacancy_pct_market", 0.07)), "pct")
        glide = op.get("leaseup_vacancy_addon") or [0.0, 0.0]
        add("Lease-up vacancy add-on — Year 1", "LEASEUP_VAC_Y1", float(glide[0] if len(glide) > 0 else 0), "pct", "Added to every stream in Year 1 (lease-up trough)")
        add("Lease-up vacancy add-on — Year 2", "LEASEUP_VAC_Y2", float(glide[1] if len(glide) > 1 else 0), "pct")
        add("Other income — Year 1 (gross)", "OTHER_INCOME_Y1", float(op.get("other_income_y1", 0) or 0), "usd", "Laundry, parking, fees — carries its own collection %")
        add("Other-income collection %", "OTHER_INC_COLLECT", float(op.get("other_income_collection_pct", 0.90)), "pct")
        add("Management fee (% of EGI)", "MGMT_FEE_PCT", float(op.get("mgmt_fee_pct", 0.05)), "pct")
        add("Replacement reserve ($ / unit / year)", "REPL_RESERVE_PU", float(op.get("replacement_reserve_per_unit", 300)), "usd", "Below the line? No — NOI here is AFTER reserves (lender / HFA convention)")
        add("Replacement reserve minimum ($ / unit / year)", "REPL_RESERVE_MIN_PU", float(op.get("replacement_reserve_min_per_unit", 250)), "usd", "QAP / lender minimum (NC often $250-300; rehab higher)")
        add("Operating reserve requirement (months of OpEx + DS)", "OPER_RESERVE_MONTHS_REQ", float(op.get("operating_reserve_months", 6)), "num", "Tested against the reserves line in the budget")

        sec("OPERATIONS — EXPENSES (Year 1, from comparable-property actuals)")
        opex = op.get("opex") or {}
        if not opex and op.get("opex_y1_total"):
            opex = {"other": float(op["opex_y1_total"])}
        for key, disp, _g in OPEX_CATS:
            nm = {"taxes": "OPEX_TAXES", "insurance": "OPEX_INSURANCE", "utilities": "OPEX_UTILITIES", "repairs_maintenance": "OPEX_RM",
                  "payroll": "OPEX_PAYROLL", "admin": "OPEX_ADMIN", "marketing": "OPEX_MARKETING", "other": "OPEX_OTHER"}[key]
            add(f"{disp} — Year 1 (excl. mgmt fee, excl. reserves)", nm, float(opex.get(key, 0) or 0), "usd")

        sec("GROWTH RATES (dated on 18)")
        add("Rent growth — LIHTC units (AMI-driven)", "RENT_GROWTH", float(gr.get("rent_lihtc", 0.02)), "pct", "MTSP limits move with area median income; trend below expenses")
        add("Published rent-limit growth (MTSP trend)", "G_RENT_LIMIT", float(gr.get("rent_limit", gr.get("rent_lihtc", 0.02))), "pct",
            "Growth assumed for the published max-rent limits themselves; defaults to LIHTC rent growth. "
            "Set it BELOW rent growth to stress projected ceiling compliance (03 breach-year column, test A18)")
        add("Rent growth — PBV / HAP contract rents", "G_RENT_HAP", float(gr.get("rent_hap", 0.02)), "pct", "OCAF-driven; trend separately from LIHTC rents")
        add("Rent growth — market units", "G_RENT_MARKET", float(gr.get("rent_market", 0.03)), "pct")
        add("Other income growth", "G_OTHER_INC", float(gr.get("other_income", 0.02)), "pct")
        add("Blended OpEx growth (reference; categories control)", "OPEX_GROWTH", float(gr.get("opex_blended", 0.03)), "pct")
        for key, disp, dg in OPEX_CATS:
            nm = {"taxes": "G_TAXES", "insurance": "INSURANCE_GROWTH", "utilities": "G_UTILITIES", "repairs_maintenance": "G_RM",
                  "payroll": "G_PAYROLL", "admin": "G_ADMIN", "marketing": "G_MARKETING", "other": "G_OTHER_OPEX"}[key]
            add(f"{disp} — growth", nm, float(gx.get(key, dg)), "pct")
        add("Replacement reserve growth", "RESERVE_GROWTH", float(gr.get("reserves", 0.03)), "pct", "Reserves escalate separately from OpEx")
        add("CPI assumption (reference)", "CPI_ASSUMPTION", float(gr.get("cpi", 0.025)), "pct")

        sec("OPERATING BENCHMARKS (WARN bands)")
        er = bm.get("expense_ratio", [0.40, 0.60])
        pu = bm.get("opex_per_unit", [5500, 9500])
        add("Expense ratio band — low", "EXP_RATIO_LO", float(er[0]), "pct", "OpEx incl. mgmt fee, excl. reserves / EGI — affordable properties run high")
        add("Expense ratio band — high", "EXP_RATIO_HI", float(er[1]), "pct")
        add("OpEx per unit band — low", "OPEX_PU_LO", float(pu[0]), "usd", "Excl. reserves; source: comparable actuals / HFA portfolio data")
        add("OpEx per unit band — high", "OPEX_PU_HI", float(pu[1]), "usd")

        # ---- Permanent debt
        sec("PERMANENT DEBT (09 sizing chain)")
        add("Sizing mode", "PERM_SIZING_MODE", pm.get("sizing_mode", "constrained"), "text", "constrained = binding test on 09; upstream = use the loan amount below", dv_mode)
        add("Permanent loan amount (upstream mode)", "PERM_LOAN_INPUT", float(pm.get("loan_amount", 0) or 0), "usd", "From sizing-lihtc-permanent-debt or the lender term sheet")
        add("Lender type", "LENDER_TYPE", pm.get("lender_type", ""), "text")
        add("Permanent interest rate (with cushion)", "PERM_RATE", float(pm.get("rate", 0.0625)), "pct", "Rates move between term sheet and closing — carry a cushion")
        add("Amortization (years)", "PERM_AMORT", int(pm.get("amort_years", 35)), "int")
        add("Loan term to maturity (years)", "PERM_TERM", int(pm.get("term_years", 17)), "int", "Balloon at maturity; < 15 assumes refinance and WARNs")
        add("Interest-only months", "PERM_IO_MONTHS", int(pm.get("io_months", 0) or 0), "int", "Sizing always uses the amortizing constant")
        add("Required DCR for sizing", "DCR_REQUIRED", float(pm.get("dcr_required", 1.20)), "x", "Available NOI / DCR_REQUIRED = maximum debt service")
        add("DCR floor — Year 1 as modeled", "DCR_FLOOR_Y1", float(pm.get("dcr_floor_y1", 1.15)), "x")
        add("DCR floor — minimum over the 15 years", "DCR_FLOOR_MIN", float(pm.get("dcr_floor_min", 1.10)), "x")
        add("Maximum LTV (0 = not tested)", "LTV_MAX", float(pm.get("ltv_max", 0) or 0), "pct")
        add("Cap rate for the LTV value (0 = not tested)", "PERM_VALUE_CAP", float(pm.get("value_cap_rate", 0) or 0), "pct", "Restricted-rent appraisal cap rate")
        add("Lender / policy loan cap (0 = none)", "PERM_LOAN_CAP", float(pm.get("loan_cap", 0) or 0), "usd", "Per-unit or program cap converted to dollars")

        # ---- Soft sources
        sec("SOFT / PUBLIC SOURCES (mandatory-pay reduces debt capacity; residual receipts does not)")
        for i in range(1, 5):
            s = self.soft_sources[i - 1] if i - 1 < len(self.soft_sources) else {}
            add(f"Soft source {i} — name", f"SOFT{i}_NAME", s.get("name", f"Soft source {i}" if s else "—"), "text")
            add(f"Soft source {i} — amount", f"SOFT{i}_AMT", float(s.get("amount", 0) or 0), "usd")
            add(f"Soft source {i} — mandatory-pay (1) or residual receipts (0)", f"SOFT{i}_MANDATORY", int(bool(s.get("mandatory", False))), "flag", "Confirm against the loan agreement — the single most consequential toggle", dv_flag)
            add(f"Soft source {i} — interest rate (accrual)", f"SOFT{i}_RATE", float(s.get("rate", 0) or 0), "pct", "Simple annual accrual on residual-receipts balances")
            add(f"Soft source {i} — term (years)", f"SOFT{i}_TERM", int(s.get("term_years", 30) or 30), "int")
            add(f"Soft source {i} — annual payment if mandatory", f"SOFT{i}_PMT", float(s.get("annual_payment", 0) or 0), "usd")
        add("Total soft / public loans", "SOFT_LOAN", "=SOFT1_AMT+SOFT2_AMT+SOFT3_AMT+SOFT4_AMT", "usd", derived=True)
        add("Any mandatory-pay soft debt (1/0)", "SOFT_MANDATORY", "=IF(SOFT1_MANDATORY+SOFT2_MANDATORY+SOFT3_MANDATORY+SOFT4_MANDATORY>0,1,0)", "flag", derived=True)
        add("Mandatory soft debt service (Year 1)", "SOFT_ANNUAL_PMT",
            "=SOFT1_MANDATORY*SOFT1_PMT+SOFT2_MANDATORY*SOFT2_PMT+SOFT3_MANDATORY*SOFT3_PMT+SOFT4_MANDATORY*SOFT4_PMT", "usd", derived=True)
        add("Grants / AHP / other non-repayable", "GRANTS", float(de.get("grants", 0) or 0), "usd")
        add("GP / sponsor cash equity", "GP_EQUITY", float(de.get("gp_equity", 0) or 0), "usd")

        # ---- Exit
        sec("YEAR-15 EXIT")
        add("Exit scenario", "EXIT_SCENARIO", ex.get("scenario", "fmv"), "text", "fmv = sale at exit cap; rofr_min = §42(i)(7) debt + taxes price", dv_exit)
        add("Exit cap rate (on Year-16 NOI)", "EXIT_CAP", float(ex.get("exit_cap_rate", 0.07)), "pct", "Restricted-rent buyer universe; usually above market-rate caps")
        add("Selling costs", "SELLING_COSTS_PCT", float(ex.get("selling_costs_pct", 0.03)), "pct")
        add("Exit tax liability (ROFR price component)", "EXIT_TAX_LIABILITY", float(ex.get("exit_tax_liability", 0) or 0), "usd", "Investor exit taxes attributable to the sale (§42(i)(7)(B))")

        # ---- Hurdles
        sec("HURDLES & TOLERANCES")
        add("LP IRR hurdle (credits at face + cash + exit)", "LP_IRR_HURDLE", float(hu.get("lp_irr_hurdle", 0.06)), "pct", "Syndicator LOI yield; 0 = not tested")
        add("LP equity multiple hurdle", "LP_EM_HURDLE", float(hu.get("lp_em_hurdle", 1.15)), "x")
        add("Tie tolerance ($)", "TIE_TOL", float(hu.get("tie_tol", 1.0)), "num")
        add("Upstream reconciliation tolerance — dollars (relative)", "TOL_UPSTREAM_REL", float(hu.get("tol_upstream_rel", 0.02)), "pct")
        add("Upstream reconciliation tolerance — DCR", "TOL_UPSTREAM_DCR", float(hu.get("tol_upstream_dcr", 0.05)), "num")
        add("Upstream reconciliation tolerance — LP IRR", "TOL_UPSTREAM_IRR", float(hu.get("tol_upstream_irr", 0.02)), "pct", "Methodologies differ (after-tax losses) — wide by design")
        add("Conversion funding gap tolerance (% of TDC)", "CONVERSION_GAP_TOL", float(hu.get("conversion_gap_tol", 0.01)), "pct")

        # ---- Scenarios
        sec("SCENARIOS (16) — correlated deltas; base deltas must be zero")
        scen = {k: {**SCENARIO_DEFAULTS[k], **((sp.get("scenarios") or {}).get(k) or {})} for k in ("downside", "base", "upside")}
        for k, tag in (("downside", "DOWN"), ("base", "BASE"), ("upside", "UP")):
            s = scen[k]
            add(f"{k.title()} — probability", f"SC_{tag}_P", float(s["probability"]), "pct")
            add(f"{k.title()} — hard-cost overrun (% of hard + contingency)", f"SC_{tag}_TDC", float(s["tdc_overrun_pct"]), "pct")
            add(f"{k.title()} — credit pricing delta ($)", f"SC_{tag}_PRICE", float(s["pricing_delta"]), "num4")
            add(f"{k.title()} — permanent rate delta (bps)", f"SC_{tag}_RATE", float(s["perm_rate_delta_bps"]), "bps")
            add(f"{k.title()} — rent growth delta", f"SC_{tag}_RENTG", float(s["rent_growth_delta"]), "pct")
            add(f"{k.title()} — OpEx growth delta", f"SC_{tag}_OPEXG", float(s["opex_growth_delta"]), "pct")
            add(f"{k.title()} — vacancy delta", f"SC_{tag}_VAC", float(s["vacancy_delta"]), "pct")
            add(f"{k.title()} — exit cap delta (bps)", f"SC_{tag}_EXITCAP", float(s["exit_cap_delta_bps"]), "bps")
            self.label(ws, f"B{r}", f"{k.title()} — narrative")
            self.inp(ws, f"C{r}", s.get("narrative", ""), NF_GEN, name=f"SC_{tag}_NARR")
            ws.merge_cells(f"C{r}:E{r}")
            r += 1

        sec("SENSITIVITY STEPS (15) — keep a zero step in each list")
        for i, v in enumerate(sens["pricing_steps"], 1):
            add(f"Credit pricing delta step {i}", f"SENS_PRICE_{i}", float(v), "num4")
        for i, v in enumerate(sens["perm_rate_steps_bps"], 1):
            add(f"Permanent rate delta step {i} (bps)", f"SENS_RATE_{i}", float(v), "bps")
        for i, v in enumerate(sens["opex_delta_steps"], 1):
            add(f"OpEx delta step {i}", f"SENS_OPEX_{i}", float(v), "pct")
        for i, v in enumerate(sens["vacancy_delta_steps"], 1):
            add(f"Vacancy delta step {i}", f"SENS_VAC_{i}", float(v), "pct")
        for i, v in enumerate(sens["exit_cap_steps_bps"], 1):
            add(f"Exit cap delta step {i} (bps)", f"SENS_EXITCAP_{i}", float(v), "bps")

        # ---- Upstream echoes
        sec("UPSTREAM SKILL ECHOES (reconciliation tests on 14; 0 = not supplied)")
        add("front-door-lihtc-underwriting — verdict", "UP_FD_VERDICT", get(up, "front_door.verdict", "") or "", "text")
        add("front-door-lihtc-underwriting — TDC", "UP_FD_TDC", float(get(up, "front_door.tdc", 0) or 0), "usd")
        add("computing-lihtc-qualified-basis-and-credits — annual credit", "UP_CREDIT", float(get(up, "credit_calc.annual_credit", get(up, "front_door.annual_credit", 0)) or 0), "usd")
        add("sizing-lihtc-equity-and-credit-allocation — net equity", "UP_NET_EQUITY", float(get(up, "equity_sizing.net_equity", get(up, "front_door.tax_credit_equity", 0)) or 0), "usd")
        add("sizing-lihtc-permanent-debt — sized loan", "UP_PERM_LOAN", float(get(up, "debt_sizing.sized_loan", get(up, "front_door.loan_amount", 0)) or 0), "usd")
        add("modeling-lihtc-15yr-cashflow-and-dscr — Year-1 NOI", "UP_NOI_Y1", float(get(up, "cashflow.year1_noi", 0) or 0), "usd")
        add("modeling-lihtc-15yr-cashflow-and-dscr — minimum DCR", "UP_DCR_MIN", float(get(up, "cashflow.minimum_dscr", get(up, "front_door.dscr_minimum_hold", 0)) or 0), "x")
        add("lihtc-return-analysis-15yr — LP 15-year IRR", "UP_LP_IRR", float(get(up, "returns.lp_15yr_irr_headline", 0) or 0), "pct")
        add("developer-deal-advantage-report — verdict", "UP_DDA_VERDICT", get(up, "dda_report.verdict", "") or "", "text",
            "GO / GO_WITH_CONDITIONS / HOLD / REPOSITION / EXIT from the readiness diagnostic that screened this deal")
        add("developer-deal-advantage-report — TDC estimate", "UP_DDA_TDC", float(get(up, "dda_report.tdc_estimate", 0) or 0), "usd",
            "The diagnostic's TDC figure that seeded this spec; reconciled on 14 (E9)")

        sec("ANALYST VERDICT OVERRIDE (shown in red on 14 and 01; justify on 18)")
        add("Verdict override (blank = model verdict)", "VERDICT_OVERRIDE", sp.get("verdict_override") or "", "text", "", dv_verdict)
        add("Override reason", "VERDICT_OVERRIDE_REASON", sp.get("verdict_override_reason") or "", "text")
        ws.merge_cells(f"C{r - 1}:E{r - 1}")
        ws.freeze_panes = "C5"

    # ---------------------------------------------------------- 03_Unit_Mix
    def build_unit_mix(self):
        ws = self.sheet(S_UM)
        self.title(ws, "03 · Unit Mix & Rent Roll — net rent = gross rent − utility allowance",
                   "Blue columns are inputs (one row per unit type; unused rows carry 0 units). Rent basis: lihtc / pbv_hap / market — "
                   "each stream carries its own vacancy and growth. Restrictions are a ceiling, not a target: underwrite to collectible rents.")
        self.widths(ws, {"A": 26, "B": 8, "C": 8, "D": 8, "E": 10, "F": 11, "G": 10, "H": 11, "I": 12, "J": 13, "K": 10, "L": 8, "M": 12, "N": 9,
                         "O": 9, "P": 8, "Q": 8, "R": 8, "S": 9, "T": 12, "U": 12, "V": 12})
        hdr = ["Unit type", "Units", "SF / unit", "AMI %", "Rent basis", "Gross rent (mo)", "Utility allow.", "Net rent (mo)", "Annual / unit",
               "Annual / type", "Total SF", "LIHTC (1/0)", "Max LIHTC gross rent (0 = n/a)", "Rent check",
               "AMI × units", "LIHTC AMI", "Increment flag", "LIHTC units", "LIHTC SF", "GPR — LIHTC", "GPR — PBV/HAP", "GPR — market",
               "First ceiling-breach yr (99 = none)"]
        self.header_row(ws, 4, hdr)
        dv_basis = DataValidation(type="list", formula1='"lihtc,pbv_hap,market"', allow_blank=True)
        ws.add_data_validation(dv_basis)
        mix = self.spec.get("unit_mix") or []
        first, last = 5, 4 + self.unit_rows
        for i in range(self.unit_rows):
            r = first + i
            u = mix[i] if i < len(mix) else {}
            self.inp(ws, f"A{r}", u.get("type", ""), NF_GEN)
            self.inp(ws, f"B{r}", int(u.get("units", 0) or 0), NF_INT)
            self.inp(ws, f"C{r}", float(u.get("sf", 0) or 0), NF_INT)
            self.inp(ws, f"D{r}", float(u.get("ami_pct", 0) or 0), NF_PCT1)
            basis = (u.get("rent_basis") or ("lihtc" if int(u.get("lihtc", 1)) else "market")) if u else ""
            self.inp(ws, f"E{r}", basis, NF_GEN)
            dv_basis.add(ws[f"E{r}"])
            self.inp(ws, f"F{r}", float(u.get("gross_rent", 0) or 0), NF_USD)
            self.inp(ws, f"G{r}", float(u.get("utility_allowance", 0) or 0), NF_USD)
            self.calc(ws, f"H{r}", f"=F{r}-G{r}", NF_USD)
            self.calc(ws, f"I{r}", f"=H{r}*12", NF_USD)
            self.calc(ws, f"J{r}", f"=B{r}*I{r}", NF_USD)
            self.calc(ws, f"K{r}", f"=B{r}*C{r}", NF_INT)
            self.inp(ws, f"L{r}", int(u.get("lihtc", 1 if u else 0)) if u else 0, "0")
            self.inp(ws, f"M{r}", float(u.get("max_lihtc_rent", 0) or 0), NF_USD)
            self.calc(ws, f"N{r}", f'=IF(AND(L{r}=1,M{r}>0,B{r}>0),IF(F{r}<=M{r},"ok","OVER"),"")', NF_GEN)
            self.calc(ws, f"O{r}", f"=IF(L{r}=1,D{r}*B{r},0)", NF_NUM2)
            self.calc(ws, f"P{r}", f"=IF(AND(L{r}=1,B{r}>0),D{r},0)", NF_PCT1)
            self.calc(ws, f"Q{r}", f"=IF(AND(L{r}=1,B{r}>0,ABS(D{r}*10-ROUND(D{r}*10,0))>0.0001),1,0)", "0")
            self.calc(ws, f"R{r}", f"=L{r}*B{r}", NF_INT)
            self.calc(ws, f"S{r}", f"=L{r}*K{r}", NF_INT)
            self.calc(ws, f"T{r}", f'=IF(E{r}="lihtc",J{r},0)', NF_USD)
            self.calc(ws, f"U{r}", f'=IF(E{r}="pbv_hap",J{r},0)', NF_USD)
            self.calc(ws, f"V{r}", f'=IF(E{r}="market",J{r},0)', NF_USD)
            # Closed-form first year the modeled gross rent breaches the projected rent limit:
            # gross×(1+RENT_GROWTH)^(t−1) > max×(1+G_RENT_LIMIT)^(t−1) first holds at
            # t = 2 + INT( ln(max/gross) / ln((1+g_rent)/(1+g_limit)) ). Equal rent is compliant;
            # equal growth rates → never (99); rows without a supplied max (PBV/HAP convention) → 99.
            self.calc(ws, f"W{r}",
                      f'=IF(AND(L{r}=1,B{r}>0,M{r}>0),IF(F{r}>M{r},1,IF(RENT_GROWTH<=G_RENT_LIMIT+0.000001,99,'
                      f'MIN(99,2+INT((LN(M{r})-LN(F{r}))/(LN(1+RENT_GROWTH)-LN(1+G_RENT_LIMIT)))))),99)', "0")
        t = last + 2
        self.subsection(ws, t, "TOTALS", ncols=22)
        self.label(ws, f"A{t + 1}", "Rent roll totals", bold=True)
        self.calc(ws, f"B{t + 1}", f"=SUM(B{first}:B{last})", NF_INT, name="ROLL_UNITS", bold=True)
        self.calc(ws, f"J{t + 1}", f"=SUM(J{first}:J{last})", NF_USD, name="GPR_ANNUAL", bold=True)
        self.calc(ws, f"K{t + 1}", f"=SUM(K{first}:K{last})", NF_INT, name="ROLL_TOTAL_SF", bold=True)
        self.calc(ws, f"R{t + 1}", f"=SUM(R{first}:R{last})", NF_INT, name="ROLL_LIHTC_UNITS", bold=True)
        self.calc(ws, f"S{t + 1}", f"=SUM(S{first}:S{last})", NF_INT, name="ROLL_LIHTC_SF", bold=True)
        self.calc(ws, f"T{t + 1}", f"=SUM(T{first}:T{last})", NF_USD, name="GPR_LIHTC", bold=True)
        self.calc(ws, f"U{t + 1}", f"=SUM(U{first}:U{last})", NF_USD, name="GPR_HAP", bold=True)
        self.calc(ws, f"V{t + 1}", f"=SUM(V{first}:V{last})", NF_USD, name="GPR_MARKET", bold=True)
        r = t + 3
        self.subsection(ws, r, "ROLL METRICS & CHECKS", ncols=8)
        r += 1
        rows = [
            ("Gross potential rent — annual (all streams)", "=GPR_ANNUAL", NF_USD, "GPR"),
            ("Average net rent / unit / month", "=IF(ROLL_UNITS>0,GPR_ANNUAL/12/ROLL_UNITS,0)", NF_USD, "AVG_NET_RENT"),
            ("Average unit size (SF)", "=IF(ROLL_UNITS>0,ROLL_TOTAL_SF/ROLL_UNITS,0)", NF_INT, "AVG_UNIT_SF"),
            ("LIHTC share of GPR", "=IF(GPR_ANNUAL>0,GPR_LIHTC/GPR_ANNUAL,0)", NF_PCT1, "GPR_LIHTC_SHARE"),
            ("Unit-weighted average AMI of LIHTC units", f"=IF(ROLL_LIHTC_UNITS>0,SUM(O{first}:O{last})/ROLL_LIHTC_UNITS,0)", NF_PCT1, "AVG_AMI_LIHTC"),
            ("Highest AMI designation among LIHTC units", f"=MAX(P{first}:P{last})", NF_PCT1, "MAX_AMI_LIHTC"),
            ("LIHTC rows not in 10% AMI increments (count)", f"=SUM(Q{first}:Q{last})", NF_INT, "AMI_INCREMENT_BAD"),
            ("Rows with a max-rent test supplied", f'=COUNTIF(M{first}:M{last},">0")', NF_INT, "MAX_RENT_TESTED"),
            ("LIHTC rows with gross rent over the max (count)", f'=COUNTIF(N{first}:N{last},"OVER")', NF_INT, "RENT_OVER_COUNT"),
            ("Earliest projected rent-ceiling breach year (99 = none within horizon)", f"=MIN(W{first}:W{last})", NF_INT, "RENT_BREACH_YEAR"),
            ("Unit check: roll units − TOTAL_UNITS (must be 0)", "=ROLL_UNITS-TOTAL_UNITS", NF_INT, "UNIT_CHECK"),
            ("LIHTC unit check: roll LIHTC units − LIHTC_UNITS (must be 0)", "=ROLL_LIHTC_UNITS-LIHTC_UNITS", NF_INT, "LIHTC_UNIT_CHECK"),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"A{r}", lab)
            self.calc(ws, f"B{r}", f, fmt, name=nm, out=nm in ("GPR", "AVG_AMI_LIHTC"))
            r += 1
        for nm in ("UNIT_CHECK", "LIHTC_UNIT_CHECK"):
            addr = self.names[nm].split("!")[1].replace("$", "")
            ws.conditional_formatting.add(addr, CellIsRule(operator="notEqual", formula=["0"], fill=FILL_RED, font=F_FLAG))
        ws.conditional_formatting.add(f"N{first}:N{last}", CellIsRule(operator="equal", formula=['"OVER"'], fill=FILL_RED, font=F_FLAG))
        self.rows[S_UM].update(first=first, last=last, total=t + 1)
        ws.freeze_panes = "B5"

    # -------------------------------------------------------- 04_TDC_Budget
    def build_budget(self):
        ws = self.sheet(S_TDC)
        self.title(ws, "04 · Total Development Cost — classified cost ledger",
                   "Blue cells are inputs. Category drives the subtotals (hard, soft, land, acquisition, fee, reserves); the eligible flag drives "
                   "§42 basis; the P+O+GC flag drives the contractor-fee cap. Construction interest is a link to 08 — never overwrite it.")
        self.widths(ws, {"A": 46, "B": 16, "C": 14, "D": 18, "E": 10, "F": 10, "G": 12, "H": 10, "I": 50})
        self.header_row(ws, 4, ["Cost line", "Amount", "Category", "Classification", "In eligible basis (1/0)", "P+O+GC line (1/0)", "$ / unit", "% of TDC", "Note"])
        dv_cat = DataValidation(type="list", formula1='"' + ",".join(BUDGET_CATS) + '"', allow_blank=False)
        dv_cls = DataValidation(type="list", formula1='"' + ",".join(CLASSIFICATIONS) + '"', allow_blank=False)
        dv_flag = DataValidation(type="list", formula1='"0,1"', allow_blank=False)
        for dv in (dv_cat, dv_cls, dv_flag):
            ws.add_data_validation(dv)
        r = 5
        first = r
        for b in self.budget_lines:
            self.label(ws, f"A{r}", b["name"])
            self.inp(ws, f"B{r}", b["amount"], NF_USD)
            self.inp(ws, f"C{r}", b["category"], NF_GEN)
            self.inp(ws, f"D{r}", b["classification"], NF_GEN)
            self.inp(ws, f"E{r}", b["eligible"], "0")
            self.inp(ws, f"F{r}", b["pogc"], "0")
            dv_cat.add(ws[f"C{r}"]); dv_cls.add(ws[f"D{r}"]); dv_flag.add(ws[f"E{r}"]); dv_flag.add(ws[f"F{r}"])
            self.calc(ws, f"G{r}", f"=IF(TOTAL_UNITS>0,B{r}/TOTAL_UNITS,0)", NF_USD)
            self.calc(ws, f"H{r}", f"=IF(TDC_TOTAL>0,B{r}/TDC_TOTAL,0)", NF_PCT1)
            self.put(ws, f"I{r}", b.get("note", ""), font=F_ITAL)
            r += 1
        # construction interest — always a link to 08
        ir = r
        self.label(ws, f"A{r}", "Soft — construction period interest (capitalized, from 08)")
        self.link(ws, f"B{r}", "=CONSTR_INTEREST", NF_USD, name="TDC_CONSTR_INTEREST_LINE")
        self.inp(ws, f"C{r}", "soft", NF_GEN)
        self.inp(ws, f"D{r}", "Residential (TC)", NF_GEN)
        self.inp(ws, f"E{r}", 1, "0")
        self.inp(ws, f"F{r}", 0, "0")
        dv_cat.add(ws[f"C{r}"]); dv_cls.add(ws[f"D{r}"]); dv_flag.add(ws[f"E{r}"]); dv_flag.add(ws[f"F{r}"])
        self.calc(ws, f"G{r}", f"=IF(TOTAL_UNITS>0,B{r}/TOTAL_UNITS,0)", NF_USD)
        self.calc(ws, f"H{r}", f"=IF(TDC_TOTAL>0,B{r}/TDC_TOTAL,0)", NF_PCT1)
        self.put(ws, f"I{r}", "Interest on the drawn construction balance through conversion (08). Eligible basis during construction.", font=F_ITAL)
        last = r
        r += 2
        self.subsection(ws, r, "TOTALS & SUBTOTALS (formulas)", ncols=9)
        r += 1
        B = f"B{first}:B{last}"
        C = f"C{first}:C{last}"
        D = f"D{first}:D{last}"
        E = f"E{first}:E{last}"
        F = f"F{first}:F{last}"
        rows = [
            ("TOTAL DEVELOPMENT COST (TDC)", f"=SUM({B})", "TDC_TOTAL", True),
            ("TDC excluding construction interest", f"=SUM(B{first}:B{ir-1})", "TDC_EX_INTEREST", False),
            ("TDC per unit", "=IF(TOTAL_UNITS>0,TDC_TOTAL/TOTAL_UNITS,0)", "TDC_PER_UNIT", False),
            ("Land", f'=SUMIF({C},"land",{B})', "LAND_COST", False),
            ("Acquisition — building (acq/rehab)", f'=SUMIF({C},"acq_building",{B})', "ACQ_BUILDING", False),
            ("Hard costs (contract incl. P+O+GC)", f'=SUMIF({C},"hard",{B})', "HARD_COSTS", False),
            ("Contingency (hard)", f'=SUMIF({C},"contingency",{B})', "CONTINGENCY", False),
            ("Soft costs", f'=SUMIF({C},"soft",{B})', "SOFT_COSTS", False),
            ("Financing costs", f'=SUMIF({C},"financing",{B})', "FINANCING_COSTS", False),
            ("Reserves capitalized", f'=SUMIF({C},"reserves",{B})', "RESERVES_COST", False),
            ("Developer fee (total earned)", f'=SUMIF({C},"developer_fee",{B})', "DEV_FEE", True),
            ("Other", f'=SUMIF({C},"other",{B})', "OTHER_COSTS", False),
            ("Profit + overhead + general conditions (flagged lines)", f"=SUMPRODUCT({F},{B})", "POGC_AMOUNT", False),
            ("Hard cost base for the P+O+GC cap (hard − P+O+GC)", "=HARD_COSTS-POGC_AMOUNT", "HARD_COSTS_BASE", False),
            ("Eligible-flagged budget subtotal (NC / rehab basis before §42(d) reductions)", f"=SUMPRODUCT({E},{B})", "ELIGIBLE_FROM_BUDGET", True),
            ("Eligible-flagged subtotal excluding construction interest (acyclic estimate driver)", f"=SUMPRODUCT(E{first}:E{ir-1},B{first}:B{ir-1})", "ELIGIBLE_EX_INTEREST", False),
            ("Eligible developer fee (flagged)", f'=SUMIFS({B},{C},"developer_fee",{E},1)', "ELIGIBLE_DEV_FEE", False),
            ("Depreciable building basis (Residential (TC) + Commercial classifications)", f'=SUMIF({D},"Residential (TC)",{B})+SUMIF({D},"Commercial",{B})', "AGG_BASIS", False),
            ("Hard cost per unit", "=IF(TOTAL_UNITS>0,HARD_COSTS/TOTAL_UNITS,0)", "HARD_PER_UNIT", False),
            ("Hard cost per residential SF", "=IF(ROLL_TOTAL_SF>0,HARD_COSTS/ROLL_TOTAL_SF,0)", "HARD_PER_SF", False),
            ("Contingency as % of hard costs", "=IF(HARD_COSTS>0,CONTINGENCY/HARD_COSTS,0)", "CONTINGENCY_PCT", False),
            ("Developer fee as % of TDC", "=IF(TDC_TOTAL>0,DEV_FEE/TDC_TOTAL,0)", "DEV_FEE_PCT_TDC", False),
        ]
        for lab, f, nm, out in rows:
            self.label(ws, f"A{r}", lab, bold=out)
            fmt = NF_PCT1 if nm in ("CONTINGENCY_PCT", "DEV_FEE_PCT_TDC") else NF_USD
            self.calc(ws, f"B{r}", f, fmt, name=nm, out=out)
            if nm not in ("TDC_PER_UNIT", "HARD_PER_UNIT", "HARD_PER_SF", "CONTINGENCY_PCT", "DEV_FEE_PCT_TDC"):
                self.calc(ws, f"G{r}", f"=IF(TOTAL_UNITS>0,B{r}/TOTAL_UNITS,0)", NF_USD)
                self.calc(ws, f"H{r}", f"=IF(TDC_TOTAL>0,B{r}/TDC_TOTAL,0)", NF_PCT1)
            r += 1
        self.rows[S_TDC].update(first=first, last=last, interest=ir)
        ws.freeze_panes = "B5"

    # ---------------------------------------------------- 05_Eligible_Basis
    def build_eligible_basis(self):
        ws = self.sheet(S_EB)
        self.title(ws, "05 · Eligible Basis — §42(d) reductions in order → boost (NC / rehab only) → TBL → bond test",
                   "Acquisition basis is carried separately (no boost, its own applicable %). Bond test: denominator INCLUDES land, numerator EXCLUDES issuance costs (§147).")
        self.widths(ws, {"A": 62, "B": 4, "C": 18, "D": 60})
        r = 4
        self.section(ws, r, "NEW CONSTRUCTION / REHABILITATION BASIS", ncols=4); r += 1
        rows = [
            ("Eligible-flagged budget subtotal (04)", "=ELIGIBLE_FROM_BUDGET", NF_USD, None, False),
            ("Less: §42(d)(5)(A) federal grants used for eligible costs", "=-FED_GRANT_RED", NF_USD, None, False),
            ("Less: §42(d)(5)(C) historic tax credit basis reduction", "=-HTC_RED", NF_USD, None, False),
            ("Less: §42(k) non-qualified non-recourse financing", "=-NQNR_RED", NF_USD, None, False),
            ("Adjusted eligible basis — NC / rehab", "=ELIGIBLE_FROM_BUDGET-FED_GRANT_RED-HTC_RED-NQNR_RED", NF_USD, "ELIGIBLE_BASIS", True),
            ("Acquisition eligible basis (acq/rehab deals only; §42(d)(2))", "=IF(IS_ACQ_REHAB=1,ACQ_BUILDING,0)", NF_USD, "ACQ_BASIS", True),
            ("Eligible basis per unit (NC / rehab)", "=IF(TOTAL_UNITS>0,ELIGIBLE_BASIS/TOTAL_UNITS,0)", NF_USD, "ELIGIBLE_PER_UNIT", False),
            ("Rehab basis as % of acquisition basis (§42(e) test input)", "=IF(ACQ_BASIS>0,ELIGIBLE_BASIS/ACQ_BASIS,0)", NF_PCT1, "REHAB_PCT_OF_ACQ", False),
            ("Eligible basis as % of TDC", "=IF(TDC_TOTAL>0,(ELIGIBLE_BASIS+ACQ_BASIS)/TDC_TOTAL,0)", NF_PCT1, "ELIGIBLE_PCT_TDC", False),
        ]
        for lab, f, fmt, nm, out in rows:
            self.label(ws, f"A{r}", lab, bold=out)
            self.calc(ws, f"C{r}", f, fmt, name=nm, out=out)
            r += 1
        r += 1
        self.section(ws, r, "THRESHOLD BASIS LIMIT (state high-cost test)", ncols=4); r += 1
        self.label(ws, f"A{r}", "Threshold basis limit (0 = not set)"); self.link(ws, f"C{r}", "=TBL", NF_USD); r += 1
        self.label(ws, f"A{r}", "Headroom (adjusted eligible / TBL)"); self.calc(ws, f"C{r}", '=IF(TBL>0,ELIGIBLE_BASIS/TBL,0)', NF_PCT1, name="TBL_HEADROOM"); r += 1
        self.label(ws, f"A{r}", "TBL status"); self.calc(ws, f"C{r}", '=IF(TBL<=0,"N/A",IF(TBL_HEADROOM<=TBL_HEADROOM_CAP,"PASS","FAIL"))', NF_GEN, name="TBL_STATUS"); r += 1
        r += 1
        self.section(ws, r, "BASIS BOOST (§42(d)(5)(B)) — NC / rehab only", ncols=4); r += 1
        self.label(ws, f"A{r}", "Boost multiplier (input; 1.30 requires a documented QCT / DDA / state designation)"); self.link(ws, f"C{r}", "=BOOST_MULT", NF_NUM2); r += 1
        self.label(ws, f"A{r}", "Boost designation documented (1/0)"); self.link(ws, f"C{r}", "=QCT_DDA", "0"); r += 1
        self.label(ws, f"A{r}", "Boosted eligible basis — NC / rehab", bold=True); self.calc(ws, f"C{r}", "=ELIGIBLE_BASIS*BOOST_MULT", NF_USD, name="BOOSTED_ELIGIBLE", out=True); r += 1
        self.label(ws, f"A{r}", "Boost status"); self.calc(ws, f"C{r}", '=IF(BOOST_MULT<=1,"none claimed",IF(QCT_DDA=1,"claimed — designated","CLAIMED WITHOUT DESIGNATION"))', NF_GEN, name="BOOST_STATUS"); r += 1
        r += 1
        self.section(ws, r, "TAX-EXEMPT BOND TEST (4% deals) — re-run every time bond sizing changes", ncols=4); r += 1
        rows = [
            ("Aggregate depreciable basis of building (Residential (TC) + Commercial, excl. issuance costs)", "=AGG_BASIS", NF_USD, None),
            ("Land", "=LAND_COST", NF_USD, None),
            ("Denominator: aggregate basis + land", "=AGG_BASIS+LAND_COST", NF_USD, "BOND_DENOM"),
            ("Numerator: tax-exempt bond proceeds financing the building", "=BOND_PROCEEDS", NF_USD, None),
            ("Bond test %", "=IF(BOND_DENOM>0,BOND_PROCEEDS/BOND_DENOM,0)", NF_PCT, "BOND_TEST_PCT"),
            ("Post-2025 new-issuance proceeds (OBBBA sub-condition)", "=BOND_PROCEEDS_POST2025", NF_USD, None),
            ("New-issuance share of aggregate basis", "=IF(BOND_DENOM>0,BOND_PROCEEDS_POST2025/BOND_DENOM,0)", NF_PCT, "BOND_NEW_ISSUE_PCT"),
            ("25% threshold earned? (P.L. 119-21 — ≥5% must be post-2025 issuance)",
             '=IF(OBBBA_STATUS<>"post_obbba","n/a",IF(BOND_NEW_ISSUE_PCT>=BOND_NEW_ISSUE_MIN-0.000001,"yes","no — 50% test governs"))', NF_GEN, "BOND_NEW_ISSUE_OK"),
            ("Effective federal threshold (after the new-issuance sub-condition)",
             '=IF(OBBBA_STATUS="post_obbba",IF(BOND_NEW_ISSUE_PCT>=BOND_NEW_ISSUE_MIN-0.000001,BOND_TEST_POST_OBBBA,BOND_TEST_PRE_OBBBA),BOND_FED_THRESHOLD)', NF_PCT, "BOND_FED_EFFECTIVE"),
            ("State safe-harbor floor", "=BOND_STATE_FLOOR", NF_PCT, None),
            ("Controlling threshold = MAX(effective federal, state)", "=MAX(BOND_FED_EFFECTIVE,BOND_STATE_FLOOR)", NF_PCT, "BOND_CONTROL"),
            ("Cushion (percentage points)", "=(BOND_TEST_PCT-BOND_CONTROL)*100", NF_PP, "BOND_CUSHION_PP"),
            ("Bond test status", '=IF(IS_4PCT=0,"N/A",IF(BOND_TEST_PCT>=BOND_CONTROL,IF(BOND_CUSHION_PP<BOND_CUSHION_WARN_PP,"WARN","PASS"),"FAIL"))', NF_GEN, "BOND_STATUS"),
            ("Minimum bond proceeds to clear the controlling threshold", "=BOND_CONTROL*BOND_DENOM", NF_USD, "BOND_MIN_PROCEEDS"),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"A{r}", lab, bold=nm in ("BOND_TEST_PCT", "BOND_CONTROL"))
            self.calc(ws, f"C{r}", f, fmt, name=nm, out=nm in ("BOND_TEST_PCT", "BOND_STATUS"))
            r += 1
        self.status_cf(ws, f"C4:C{r}")
        ws.freeze_panes = "A4"

    # --------------------------------------------------- 06_Qualified_Basis
    def build_qualified_basis(self):
        ws = self.sheet(S_QB)
        self.title(ws, "06 · Qualified Basis — applicable fraction is the LESSER of the unit fraction and the floor-space fraction (§42(c)(1))",
                   "Both methods are computed; the model never defaults to the unit fraction. Set-aside metrics for the §42(g) election are below.")
        self.widths(ws, {"A": 62, "B": 4, "C": 18, "D": 60})
        r = 4
        self.section(ws, r, "APPLICABLE FRACTION", ncols=4); r += 1
        rows = [
            ("Total residential units", "=TOTAL_UNITS", NF_INT, None, False),
            ("LIHTC (low-income) units", "=LIHTC_UNITS", NF_INT, None, False),
            ("Unit fraction", "=IF(TOTAL_UNITS>0,LIHTC_UNITS/TOTAL_UNITS,0)", NF_PCT, "UNIT_FRACTION", False),
            ("Total residential SF (03)", "=ROLL_TOTAL_SF", NF_INT, None, False),
            ("LIHTC SF (03)", "=ROLL_LIHTC_SF", NF_INT, None, False),
            ("Floor-space fraction", "=IF(ROLL_TOTAL_SF>0,ROLL_LIHTC_SF/ROLL_TOTAL_SF,0)", NF_PCT, "FLOOR_FRACTION", False),
            ("Applicable fraction (lesser, controlling)", "=MIN(UNIT_FRACTION,FLOOR_FRACTION)", NF_PCT, "APPLICABLE_FRACTION", True),
            ("Method controlling", '=IF(UNIT_FRACTION<=FLOOR_FRACTION,"Unit fraction","Floor-space fraction")', NF_GEN, "AF_METHOD", False),
            ("Method divergence (|unit − floor|)", "=ABS(UNIT_FRACTION-FLOOR_FRACTION)", NF_PCT, "AF_DIVERGENCE", False),
        ]
        for lab, f, fmt, nm, out in rows:
            self.label(ws, f"A{r}", lab, bold=out)
            self.calc(ws, f"C{r}", f, fmt, name=nm, out=out)
            r += 1
        r += 1
        self.section(ws, r, "QUALIFIED BASIS", ncols=4); r += 1
        rows = [
            ("Boosted eligible basis — NC / rehab (05)", "=BOOSTED_ELIGIBLE", NF_USD, None, False),
            ("Acquisition eligible basis (05) — no boost", "=ACQ_BASIS", NF_USD, None, False),
            ("Qualified basis — NC / rehab", "=BOOSTED_ELIGIBLE*APPLICABLE_FRACTION", NF_USD, "QB_NCREHAB", False),
            ("Qualified basis — acquisition", "=ACQ_BASIS*APPLICABLE_FRACTION", NF_USD, "QB_ACQ", False),
            ("Total qualified basis", "=QB_NCREHAB+QB_ACQ", NF_USD, "QUALIFIED_BASIS", True),
            ("Qualified basis per LIHTC unit", "=IF(LIHTC_UNITS>0,QUALIFIED_BASIS/LIHTC_UNITS,0)", NF_USD, "QB_PER_LIHTC_UNIT", False),
        ]
        for lab, f, fmt, nm, out in rows:
            self.label(ws, f"A{r}", lab, bold=out)
            self.calc(ws, f"C{r}", f, fmt, name=nm, out=out)
            r += 1
        r += 1
        self.section(ws, r, "MINIMUM SET-ASIDE (§42(g)(1)) — election vs the rent roll", ncols=4); r += 1
        UM = self.rows[S_UM]
        um_first, um_last = UM["first"], UM["last"]
        rows = [
            ("Election", "=SETASIDE_ELECT", NF_GEN, None),
            ("Required minimum share of low-income units", '=IF(SETASIDE_ELECT="20_50",SA_2050_UNITS,IF(SETASIDE_ELECT="average_income",SA_AVG_UNITS,SA_4060_UNITS))', NF_PCT1, "SA_MIN_UNIT_PCT"),
            ("Actual share of units at/below the required AMI threshold (§42(g)(1)(A)/(B) count the SUBSET at the elected ceiling, not all LIHTC units)",
             (f'=IF(SETASIDE_ELECT="average_income",UNIT_FRACTION,IF(TOTAL_UNITS>0,SUMPRODUCT(({q(S_UM)}!$D${um_first}:$D${um_last}<=IF(SETASIDE_ELECT="20_50",SA_2050_AMI,SA_4060_AMI))'
              f'*({q(S_UM)}!$L${um_first}:$L${um_last}=1)*{q(S_UM)}!$B${um_first}:$B${um_last})/TOTAL_UNITS,0))'),
             NF_PCT1, "SA_UNIT_PCT"),
            ("Maximum AMI designation allowed roof-wide (60% for 20-50/40-60; average-income allows individual units to 80%)",
             '=IF(SETASIDE_ELECT="average_income",SA_AVG_MAX_AMI,SA_4060_AMI)', NF_PCT1, "SA_MAX_AMI"),
            ("Highest AMI designation on the roll (LIHTC units)", "=MAX_AMI_LIHTC", NF_PCT1, None),
            ("Unit-weighted average AMI (LIHTC units)", "=AVG_AMI_LIHTC", NF_PCT1, None),
            ("Average-income: average must not exceed", "=SA_AVG_AVG_AMI", NF_PCT1, None),
            ("Set-aside status",
             '=IF(SA_UNIT_PCT<SA_MIN_UNIT_PCT,"FAIL",IF(MAX_AMI_LIHTC>SA_MAX_AMI+0.0001,"FAIL",IF(SETASIDE_ELECT="average_income",IF(OR(AVG_AMI_LIHTC>SA_AVG_AVG_AMI+0.0001,AMI_INCREMENT_BAD>0),"FAIL","PASS"),"PASS")))',
             NF_GEN, "SETASIDE_STATUS"),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"A{r}", lab, bold=nm == "SETASIDE_STATUS")
            self.calc(ws, f"C{r}", f, fmt, name=nm, out=nm == "SETASIDE_STATUS")
            r += 1
        self.status_cf(ws, f"C4:C{r}")
        ws.freeze_panes = "A4"

    # ------------------------------------------------------ 07_Credit_Calc
    def build_credit(self):
        ws = self.sheet(S_CR)
        self.title(ws, "07 · Credits, Equity Sizing & Pay-In — annual credit = qualified basis × applicable %, capped at the allocation",
                   "Equity = 10-year credit × pricing − investor adjustments (+ state credit equity). The acyclic block sizes the closing tranche on "
                   "pre-interest basis so 08 never depends on itself.")
        self.widths(ws, {"A": 60, "B": 14, "C": 18, "D": 12, "E": 14, "F": 16, "G": 40})
        r = 4
        self.section(ws, r, "FEDERAL CREDIT (§42(a))", ncols=7); r += 1
        rows = [
            ("Qualified-basis credit — NC / rehab (QB × applicable %)", "=QB_NCREHAB*APPLICABLE_PCT", NF_USD, "CREDIT_QB_NCREHAB", False),
            ("Qualified-basis credit — acquisition (QB × acq applicable %)", "=QB_ACQ*APPLICABLE_PCT_ACQ", NF_USD, "CREDIT_QB_ACQ", False),
            ("Qualified-basis credit ceiling (annual)", "=CREDIT_QB_NCREHAB+CREDIT_QB_ACQ", NF_USD, "CREDIT_QB_TOTAL", False),
            ("Annual credit requested / allocated (0 = ceiling)", "=CREDIT_REQUESTED", NF_USD, None, False),
            ("Per-project cap (0 = none)", "=CREDIT_CAP_PROJECT", NF_USD, None, False),
            ("Annual federal credit (lesser of ceiling, request, cap)",
             "=MIN(CREDIT_QB_TOTAL,IF(CREDIT_REQUESTED>0,CREDIT_REQUESTED,CREDIT_QB_TOTAL),IF(CREDIT_CAP_PROJECT>0,CREDIT_CAP_PROJECT,CREDIT_QB_TOTAL))", NF_USD, "ANNUAL_CREDIT", True),
            ("Binding constraint on the credit",
             '=IF(ANNUAL_CREDIT>=CREDIT_QB_TOTAL-0.5,"Qualified basis",IF(AND(CREDIT_REQUESTED>0,ANNUAL_CREDIT>=CREDIT_REQUESTED-0.5),"Allocation / request","Per-project cap"))', NF_GEN, "CREDIT_BINDING", False),
            ("Annual credit — NC / rehab share", "=IF(CREDIT_QB_TOTAL>0,ANNUAL_CREDIT*CREDIT_QB_NCREHAB/CREDIT_QB_TOTAL,0)", NF_USD, "CREDIT_NCREHAB", False),
            ("Annual credit — acquisition share", "=IF(CREDIT_QB_TOTAL>0,ANNUAL_CREDIT*CREDIT_QB_ACQ/CREDIT_QB_TOTAL,0)", NF_USD, "CREDIT_ACQ", False),
            ("10-year federal credit", "=ANNUAL_CREDIT*10", NF_USD, "TEN_YEAR_CREDIT", True),
            ("Credit per LIHTC unit (annual)", "=IF(LIHTC_UNITS>0,ANNUAL_CREDIT/LIHTC_UNITS,0)", NF_USD, "CREDIT_PER_UNIT", False),
            ("Basis left on the table (ceiling − allocated, annual)", "=CREDIT_QB_TOTAL-ANNUAL_CREDIT", NF_USD, "CREDIT_UNUSED", False),
        ]
        for lab, f, fmt, nm, out in rows:
            self.label(ws, f"A{r}", lab, bold=out)
            self.calc(ws, f"C{r}", f, fmt, name=nm, out=out)
            r += 1
        r += 1
        self.section(ws, r, "STATE CREDIT OVERLAY", ncols=7); r += 1
        rows = [
            ("State credit enabled", "=STATE_CREDIT_ON", "0", None, False),
            ("State annual credit", "=IF(STATE_CREDIT_ON=1,IF(STATE_CREDIT_ANNUAL_INPUT>0,STATE_CREDIT_ANNUAL_INPUT,ANNUAL_CREDIT*STATE_CREDIT_RATIO),0)", NF_USD, "STATE_CREDIT_ANNUAL", False),
            ("State credit total (annual × years)", "=STATE_CREDIT_ANNUAL*STATE_CREDIT_YEARS", NF_USD, "STATE_CREDIT_TOTAL", False),
            ("State credit equity (total × state pricing)", "=STATE_CREDIT_TOTAL*STATE_CREDIT_PRICING", NF_USD, "STATE_EQUITY", True),
        ]
        for lab, f, fmt, nm, out in rows:
            self.label(ws, f"A{r}", lab, bold=out)
            self.calc(ws, f"C{r}", f, fmt, name=nm, out=out)
            r += 1
        r += 1
        self.section(ws, r, "EQUITY SIZING", ncols=7); r += 1
        rows = [
            ("10-year federal credit", "=TEN_YEAR_CREDIT", NF_USD, None, False),
            ("Credit pricing ($ per $1)", "=CREDIT_PRICING", NF_NUM4, None, False),
            ("Gross federal tax-credit equity", "=TEN_YEAR_CREDIT*CREDIT_PRICING", NF_USD, "GROSS_EQUITY", False),
            ("Less: investor cost adjustments", "=-INVESTOR_ADJ", NF_USD, None, False),
            ("Net federal tax-credit equity", "=GROSS_EQUITY-INVESTOR_ADJ", NF_USD, "NET_EQUITY", True),
            ("Plus: state credit equity", "=STATE_EQUITY", NF_USD, None, False),
            ("Total tax-credit equity (feeds 11 and the pay-in schedule)", "=NET_EQUITY+STATE_EQUITY", NF_USD, "TOTAL_TC_EQUITY", True),
            ("Equity per LIHTC unit", "=IF(LIHTC_UNITS>0,TOTAL_TC_EQUITY/LIHTC_UNITS,0)", NF_USD, "EQUITY_PER_UNIT", False),
            ("Equity as % of TDC", "=IF(TDC_TOTAL>0,TOTAL_TC_EQUITY/TDC_TOTAL,0)", NF_PCT1, "EQUITY_PCT_TDC", False),
        ]
        for lab, f, fmt, nm, out in rows:
            self.label(ws, f"A{r}", lab, bold=out)
            self.calc(ws, f"C{r}", f, fmt, name=nm, out=out)
            r += 1
        r += 1
        self.section(ws, r, "FEDERAL CREDIT STREAM (§42(f)(2) first-year proration; remainder in Year 11)", ncols=7); r += 1
        self.year_header(ws, r, "Year", 1, 16, with_y0=True)
        hy = r; r += 1
        self.label(ws, f"A{r}", "Federal credit delivered (face value)")
        self.calc(ws, f"B{r}", f"=SUM(C{r}:S{r})", NF_USD)
        self.calc(ws, f"C{r}", "=0", NF_USD)
        for t in range(1, 17):
            col = ycol(t)
            f = ("=ANNUAL_CREDIT*FIRST_YEAR_PRORATION" if t == 1 else
                 "=ANNUAL_CREDIT" if 2 <= t <= 10 else
                 "=ANNUAL_CREDIT*(1-FIRST_YEAR_PRORATION)" if t == 11 else "=0")
            self.calc(ws, f"{col}{r}", f, NF_USD)
        self.rows[S_CR]["fed_credit"] = r; r += 1
        self.label(ws, f"A{r}", "State credit delivered (face value)")
        self.calc(ws, f"B{r}", f"=SUM(C{r}:S{r})", NF_USD)
        self.calc(ws, f"C{r}", "=0", NF_USD)
        for t in range(1, 17):
            self.calc(ws, f"{ycol(t)}{r}", f"=IF({ycol(t)}{hy}<=STATE_CREDIT_YEARS,STATE_CREDIT_ANNUAL,0)", NF_USD)
        self.rows[S_CR]["state_credit"] = r; r += 2
        self.section(ws, r, "EQUITY PAY-IN SCHEDULE (LP contributions by tranche)", ncols=7); r += 1
        self.header_row(ws, r, ["Tranche", "Phase", "Year", "Share", "Amount", "", "Note"]); r += 1
        pf = r
        for i in range(1, 5):
            self.link(ws, f"A{r}", f"=PAYIN_{i}_NAME", NF_GEN)
            self.link(ws, f"B{r}", f"=PAYIN_{i}_PHASE", NF_GEN)
            self.link(ws, f"C{r}", f"=PAYIN_{i}_YEAR", "0")
            self.link(ws, f"D{r}", f"=PAYIN_{i}_PCT", NF_PCT1)
            self.calc(ws, f"E{r}", f"=D{r}*TOTAL_TC_EQUITY", NF_USD, name=f"PAYIN_{i}_AMT")
            r += 1
        pl = r - 1
        self.label(ws, f"A{r}", "Total pay-in", bold=True)
        self.calc(ws, f"D{r}", f"=SUM(D{pf}:D{pl})", NF_PCT1, name="PAYIN_SUM_PCT", bold=True)
        self.calc(ws, f"E{r}", f"=SUM(E{pf}:E{pl})", NF_USD, bold=True); r += 1
        self.label(ws, f"A{r}", "Pay-in check (Σ shares − 100%; must be 0)")
        self.calc(ws, f"D{r}", "=PAYIN_SUM_PCT-1", NF_PCT, name="PAYIN_CHECK"); r += 1
        self.label(ws, f"A{r}", "Equity paid at closing (phase = closing) — funds the 08 draw schedule")
        self.calc(ws, f"E{r}", f'=SUMIF(B{pf}:B{pl},"closing",E{pf}:E{pl})', NF_USD, name="EQUITY_AT_CLOSING"); r += 1
        self.label(ws, f"A{r}", "Equity paid through completion (closing + construction + completion phases)")
        self.calc(ws, f"E{r}", f'=EQUITY_AT_CLOSING+SUMIF(B{pf}:B{pl},"construction",E{pf}:E{pl})+SUMIF(B{pf}:B{pl},"completion",E{pf}:E{pl})', NF_USD, name="EQUITY_THRU_COMPLETION"); r += 1
        self.label(ws, f"A{r}", "Equity paid after completion (stabilization + 8609 phases)")
        self.calc(ws, f"E{r}", "=TOTAL_TC_EQUITY*PAYIN_SUM_PCT-EQUITY_THRU_COMPLETION", NF_USD, name="EQUITY_POST_COMPLETION"); r += 1
        self.label(ws, f"A{r}", "Closing tranche share of equity")
        self.calc(ws, f"D{r}", f'=SUMIF(B{pf}:B{pl},"closing",D{pf}:D{pl})', NF_PCT1, name="PAYIN_CLOSING_PCT"); r += 1
        self.rows[S_CR].update(payin_first=pf, payin_last=pl)
        r += 1
        self.section(ws, r, "ACYCLIC ESTIMATE — closing equity sized on pre-interest basis (breaks the construction-interest circularity)", ncols=7); r += 1
        rows = [
            ("Eligible basis excluding construction interest, after §42(d) reductions", "=ELIGIBLE_EX_INTEREST-FED_GRANT_RED-HTC_RED-NQNR_RED", NF_USD, "ELIGIBLE_EST"),
            ("Qualified-basis credit ceiling on that basis", "=ELIGIBLE_EST*BOOST_MULT*APPLICABLE_FRACTION*APPLICABLE_PCT+QB_ACQ*APPLICABLE_PCT_ACQ", NF_USD, "CREDIT_QB_EST"),
            ("Annual credit (same caps as above)", "=MIN(CREDIT_QB_EST,IF(CREDIT_REQUESTED>0,CREDIT_REQUESTED,CREDIT_QB_EST),IF(CREDIT_CAP_PROJECT>0,CREDIT_CAP_PROJECT,CREDIT_QB_EST))", NF_USD, "CREDIT_EST"),
            ("Total tax-credit equity on the estimate", "=CREDIT_EST*10*CREDIT_PRICING-INVESTOR_ADJ+IF(STATE_CREDIT_ON=1,IF(STATE_CREDIT_ANNUAL_INPUT>0,STATE_CREDIT_ANNUAL_INPUT,CREDIT_EST*STATE_CREDIT_RATIO)*STATE_CREDIT_YEARS*STATE_CREDIT_PRICING,0)", NF_USD, "TOTAL_EQUITY_EST"),
            ("Closing equity used in the draw schedule (closing share × estimate)", "=PAYIN_CLOSING_PCT*TOTAL_EQUITY_EST", NF_USD, "EQUITY_AT_CLOSE_EST"),
            ("Difference vs the final closing tranche (second-order; disclosed on 14)", "=EQUITY_AT_CLOSING-EQUITY_AT_CLOSE_EST", NF_USD, "PAYIN_EST_DIFF"),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"A{r}", lab)
            self.calc(ws, f"C{r}", f, fmt, name=nm)
            r += 1
        ws.freeze_panes = "A4"

    # -------------------------------------------------------- 12_Operations
    def build_operations(self):
        ws = self.sheet(S_OPS)
        self.title(ws, "12 · Operations — Year 1 as modeled (ties to 13) beside stabilized (the NOI that sizes the debt)",
                   "Vacancy is applied per rent stream; other income carries its own collection %. OpEx by category from comparable-property "
                   "actuals; management fee is % of EGI; NOI is AFTER replacement reserves (lender / HFA convention).")
        self.widths(ws, {"A": 56, "B": 18, "C": 18, "D": 14, "E": 12, "F": 44})
        self.header_row(ws, 4, ["", "Year 1 as modeled", "Stabilized (sizing)", "Stab. $ / unit", "Stab. % of EGI", "Note"])
        r = 5
        R = self.rows[S_OPS]

        def line(lab, fb, fc, fmt=NF_USD, name_b=None, name_c=None, out=False, key=None, pct=True, note=""):
            nonlocal r
            self.label(ws, f"A{r}", lab, bold=out)
            self.calc(ws, f"B{r}", fb, fmt, name=name_b, out=out)
            self.calc(ws, f"C{r}", fc, fmt, name=name_c, out=out)
            if fmt == NF_USD:
                self.calc(ws, f"D{r}", f"=IF(TOTAL_UNITS>0,C{r}/TOTAL_UNITS,0)", NF_USD)
                if pct:
                    self.calc(ws, f"E{r}", f"=IF(EGI>0,C{r}/EGI,0)", NF_PCT1)
            if note:
                self.put(ws, f"F{r}", note, font=F_ITAL)
            if key:
                R[key] = r
            r += 1

        self.section(ws, r, "REVENUE", ncols=6); r += 1
        line("Gross potential rent — LIHTC units", "=GPR_LIHTC", "=GPR_LIHTC", key="gpr_lihtc")
        line("Gross potential rent — PBV / HAP units", "=GPR_HAP", "=GPR_HAP", key="gpr_hap")
        line("Gross potential rent — market units", "=GPR_MARKET", "=GPR_MARKET", key="gpr_market")
        line("Gross potential rent (total)", f"=SUM(B{r-3}:B{r-1})", f"=SUM(C{r-3}:C{r-1})", name_c="GPR_STAB", out=True, key="gpr")
        line("Less: vacancy & collection — LIHTC", "=-GPR_LIHTC*(VACANCY_PCT+LEASEUP_VAC_Y1)", "=-GPR_LIHTC*VACANCY_PCT", key="vac_lihtc", note="Year 1 carries the lease-up add-on")
        line("Less: vacancy & collection — PBV / HAP", "=-GPR_HAP*(VACANCY_PCT_HAP+LEASEUP_VAC_Y1)", "=-GPR_HAP*VACANCY_PCT_HAP", key="vac_hap")
        line("Less: vacancy & collection — market", "=-GPR_MARKET*(VACANCY_PCT_MARKET+LEASEUP_VAC_Y1)", "=-GPR_MARKET*VACANCY_PCT_MARKET", key="vac_market")
        line("Net rental income", f"=SUM(B{R['gpr']}:B{r-1})", f"=SUM(C{R['gpr']}:C{r-1})", key="nri")
        line("Plus: other income (net of collection)", "=OTHER_INCOME_Y1*OTHER_INC_COLLECT", "=OTHER_INCOME_Y1*OTHER_INC_COLLECT", key="oi", note="Laundry / parking / fees × collection %")
        line("Effective gross income (EGI)", f"=B{R['nri']}+B{R['oi']}", f"=C{R['nri']}+C{R['oi']}", name_b="EGI_Y1_MODELED", name_c="EGI", out=True, key="egi")
        r += 1
        self.section(ws, r, "OPERATING EXPENSES (positive; from actuals)", ncols=6); r += 1
        of = r
        for key, disp, _g in OPEX_CATS:
            nm = {"taxes": "OPEX_TAXES", "insurance": "OPEX_INSURANCE", "utilities": "OPEX_UTILITIES", "repairs_maintenance": "OPEX_RM",
                  "payroll": "OPEX_PAYROLL", "admin": "OPEX_ADMIN", "marketing": "OPEX_MARKETING", "other": "OPEX_OTHER"}[key]
            line(disp, f"={nm}", f"={nm}", key=f"opex_{key}")
        line("Management fee (% of EGI)", f"=MGMT_FEE_PCT*B{R['egi']}", f"=MGMT_FEE_PCT*C{R['egi']}", key="mgmt")
        line("Total operating expenses (excl. reserves)", f"=SUM(B{of}:B{r-1})", f"=SUM(C{of}:C{r-1})", name_b="OPEX_Y1_MODELED", name_c="OPEX_Y1", out=True, key="opex")
        line("Operating expenses excluding management fee", f"=B{R['opex']}-B{R['mgmt']}", f"=C{R['opex']}-C{R['mgmt']}", name_c="OPEX_EX_MGMT_STAB", key="opex_ex_mgmt")
        line("Replacement reserves", "=REPL_RESERVE_PU*TOTAL_UNITS", "=REPL_RESERVE_PU*TOTAL_UNITS", name_c="RESERVES_Y1", key="reserves")
        line("Net operating income (after reserves)", f"=B{R['egi']}-B{R['opex']}-B{R['reserves']}", f"=C{R['egi']}-C{R['opex']}-C{R['reserves']}",
             name_b="NOI_Y1_MODELED", name_c="NOI", out=True, key="noi")
        r += 1
        self.section(ws, r, "OPERATING METRICS (stabilized)", ncols=6); r += 1
        rows = [
            ("NOI per unit", "=IF(TOTAL_UNITS>0,NOI/TOTAL_UNITS,0)", NF_USD, "NOI_PER_UNIT"),
            ("Expense ratio (OpEx incl. mgmt, excl. reserves / EGI)", "=IF(EGI>0,OPEX_Y1/EGI,0)", NF_PCT1, "EXP_RATIO_STAB"),
            ("Expense ratio within band (1/0)", "=IF(AND(EXP_RATIO_STAB>=EXP_RATIO_LO,EXP_RATIO_STAB<=EXP_RATIO_HI),1,0)", "0", "EXP_RATIO_IN_BAND"),
            ("OpEx per unit (excl. reserves)", "=IF(TOTAL_UNITS>0,OPEX_Y1/TOTAL_UNITS,0)", NF_USD, "OPEX_PER_UNIT"),
            ("OpEx per unit within band (1/0)", "=IF(AND(OPEX_PER_UNIT>=OPEX_PU_LO,OPEX_PER_UNIT<=OPEX_PU_HI),1,0)", "0", "OPEX_PU_IN_BAND"),
            ("Lease-up haircut (stabilized NOI − Year-1 NOI as modeled)", "=NOI-NOI_Y1_MODELED", NF_USD, "LEASEUP_HAIRCUT"),
            ("Operating reserve requirement (months × (OpEx + hard debt service) / 12)", "=OPER_RESERVE_MONTHS_REQ*(OPEX_Y1+RESERVES_Y1+ANNUAL_DS+SOFT_ANNUAL_PMT)/12", NF_USD, "OPER_RESERVE_REQ"),
            ("Reserves capitalized in the budget (04)", "=RESERVES_COST", NF_USD, None),
            ("Reserve coverage (capitalized / required)", "=IF(OPER_RESERVE_REQ>0,RESERVES_COST/OPER_RESERVE_REQ,0)", NF_X, "RESERVE_COVERAGE"),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"A{r}", lab)
            self.calc(ws, f"C{r}", f, fmt, name=nm)
            r += 1
        ws.freeze_panes = "B5"

    # ------------------------------------------------------- 09_Debt_Sizing
    def build_debt_sizing(self):
        ws = self.sheet(S_DS)
        self.title(ws, "09 · Permanent Debt Sizing — Available NOI = NOI − mandatory soft debt service; Max DS = Available NOI ÷ required DCR",
                   "Mandatory-pay soft debt reduces capacity BEFORE the DCR test; residual-receipts debt does not. Sizing uses the amortizing "
                   "constant even when the loan starts interest-only.")
        self.widths(ws, {"A": 62, "B": 4, "C": 18, "D": 60})
        r = 4
        self.section(ws, r, "THE DEBT-SIZING CHAIN", ncols=4); r += 1
        rows = [
            ("Stabilized NOI after reserves (12)", "=NOI", NF_USD, None, False),
            ("Less: mandatory-pay soft debt service", "=-SOFT_ANNUAL_PMT", NF_USD, None, False),
            ("Available NOI for hard debt", "=NOI-SOFT_ANNUAL_PMT", NF_USD, "AVAILABLE_NOI", True),
            ("Required DCR (sizing)", "=DCR_REQUIRED", NF_X, None, False),
            ("Maximum annual debt service", "=IF(DCR_REQUIRED>0,AVAILABLE_NOI/DCR_REQUIRED,0)", NF_USD, "MAX_DS", True),
            ("Debt service per $1 of loan (amortizing constant)", "=IF(PERM_AMORT>0,-PMT(PERM_RATE/12,PERM_AMORT*12,1)*12,0)", NF_NUM4, "DS_PER_DOLLAR", False),
            ("Maximum loan — DCR constraint", "=IF(DS_PER_DOLLAR>0,MAX_DS/DS_PER_DOLLAR,0)", NF_USD, "MAX_LOAN_DCR", True),
            ("Value for LTV (NOI / restricted-rent cap rate; 0 = not tested)", "=IF(PERM_VALUE_CAP>0,NOI/PERM_VALUE_CAP,0)", NF_USD, "PERM_VALUE", False),
            ("Maximum loan — LTV constraint (= DCR loan when not tested)", "=IF(AND(LTV_MAX>0,PERM_VALUE>0),LTV_MAX*PERM_VALUE,MAX_LOAN_DCR)", NF_USD, "MAX_LOAN_LTV", False),
            ("Maximum loan — lender / policy cap (= DCR loan when none)", "=IF(PERM_LOAN_CAP>0,PERM_LOAN_CAP,MAX_LOAN_DCR)", NF_USD, "MAX_LOAN_POLICY", False),
            ("Maximum supportable loan (binding)", "=MIN(MAX_LOAN_DCR,MAX_LOAN_LTV,MAX_LOAN_POLICY)", NF_USD, "MAX_LOAN", True),
            ("Binding constraint", '=IF(MAX_LOAN>=MAX_LOAN_DCR-0.5,"DCR",IF(MAX_LOAN>=MAX_LOAN_LTV-0.5,"LTV","Policy cap"))', NF_GEN, "BINDING_CONSTRAINT", False),
        ]
        for lab, f, fmt, nm, out in rows:
            self.label(ws, f"A{r}", lab, bold=out)
            self.calc(ws, f"C{r}", f, fmt, name=nm, out=out)
            r += 1
        r += 1
        self.section(ws, r, "SELECTED PERMANENT LOAN", ncols=4); r += 1
        rows = [
            ("Sizing mode", "=PERM_SIZING_MODE", NF_GEN, None, False),
            ("Permanent first mortgage", '=IF(PERM_SIZING_MODE="upstream",PERM_LOAN_INPUT,MAX_LOAN)', NF_USD, "PERM_LOAN", True),
            ("Headroom vs maximum supportable (max − selected)", "=MAX_LOAN-PERM_LOAN", NF_USD, "LOAN_HEADROOM", False),
            ("Annual debt service — amortizing constant (sizing)", "=PERM_LOAN*DS_PER_DOLLAR", NF_USD, "ANNUAL_DS", True),
            ("DCR at the selected loan (Available NOI / sizing DS)", "=IF(ANNUAL_DS>0,AVAILABLE_NOI/ANNUAL_DS,0)", NF_X, "DCR_SIZING", True),
            ("Loan-to-cost", "=IF(TDC_TOTAL>0,PERM_LOAN/TDC_TOTAL,0)", NF_PCT1, "LTC", False),
            ("Loan-to-value (restricted-rent value)", "=IF(PERM_VALUE>0,PERM_LOAN/PERM_VALUE,0)", NF_PCT1, "LTV", False),
            ("Debt yield (NOI / loan)", "=IF(PERM_LOAN>0,NOI/PERM_LOAN,0)", NF_PCT, "DEBT_YIELD", False),
            ("Loan per unit", "=IF(TOTAL_UNITS>0,PERM_LOAN/TOTAL_UNITS,0)", NF_USD, "LOAN_PER_UNIT", False),
            ("Yield on cost (stabilized NOI / TDC)", "=IF(TDC_TOTAL>0,NOI/TDC_TOTAL,0)", NF_PCT, "YOC", False),
            ("Yield on cost less loan constant", "=YOC-DS_PER_DOLLAR", NF_PCT, "YOC_VS_CONSTANT", False),
            ("Leverage read", '=IF(YOC_VS_CONSTANT>=0,"NOI yield covers the loan constant","Subsidized stack: NOI yield below the loan constant is expected — perm debt is a minority source")', NF_GEN, "LEVERAGE_READ", False),
        ]
        for lab, f, fmt, nm, out in rows:
            self.label(ws, f"A{r}", lab, bold=out)
            self.calc(ws, f"C{r}", f, fmt, name=nm, out=out)
            r += 1
        ws.freeze_panes = "A4"

    # ------------------------------------------------------ 10_Amortization
    def build_amortization(self):
        ws = self.sheet(S_AM)
        self.title(ws, "10 · Permanent Loan Amortization — annual roll-up of the monthly closed-form schedule, with interest-only months",
                   "Monthly compounding. IO months pay interest on the full balance; thereafter a level payment over the amortization term. "
                   "Balance is 0 after maturity (refinance assumed — 14 WARNs if maturity falls inside the 15 years).")
        self.widths(ws, {"A": 44, "B": 8, "C": 16, "D": 10, "E": 10, "F": 16, "G": 16, "H": 16, "I": 16})
        r = 4
        self.section(ws, r, "LOAN SUMMARY", ncols=9); r += 1
        rows = [
            ("Permanent loan", "=PERM_LOAN", NF_USD, None),
            ("Interest rate", "=PERM_RATE", NF_PCT, None),
            ("Monthly rate", "=PERM_RATE/12", NF_PCT4, "MONTHLY_RATE"),
            ("Amortization (years) / term (years) / IO months", '=PERM_AMORT&" / "&PERM_TERM&" / "&PERM_IO_MONTHS', NF_GEN, None),
            ("Monthly payment (amortizing)", "=IF(AND(PERM_LOAN>0,PERM_AMORT>0),PERM_LOAN*(-PMT(MONTHLY_RATE,PERM_AMORT*12,1)),0)", NF_USD, "MONTHLY_PMT"),
            ("Annual debt service — amortizing (sizing, 09)", "=ANNUAL_DS", NF_USD, None),
            ("IO burn-off year (0 = none)", "=IF(PERM_IO_MONTHS>0,ROUNDUP(PERM_IO_MONTHS/12,0),0)", "0", "IO_BURNOFF_YEAR"),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"A{r}", lab)
            self.calc(ws, f"C{r}", f, fmt, name=nm)
            r += 1
        r += 1
        self.header_row(ws, r, ["Annual schedule", "Year", "Beginning balance", "IO months", "Amort months", "Debt service", "Interest", "Principal", "Ending balance"])
        r += 1
        first = r
        for y in range(1, 41):
            self.put(ws, f"B{r}", y, font=F_BOLD, fmt="0", align=Alignment(horizontal="center"))
            self.calc(ws, f"D{r}", f"=IF(B{r}<=PERM_TERM,MAX(0,MIN(12,PERM_IO_MONTHS-12*(B{r}-1))),0)", "0")
            self.calc(ws, f"E{r}", f"=IF(B{r}<=PERM_TERM,12-D{r},0)", "0")
            self.calc(ws, f"C{r}", f"=IF(B{r}>PERM_TERM,0,IF(B{r}=1,PERM_LOAN,I{r-1}))" if y > 1 else f"=IF(B{r}>PERM_TERM,0,PERM_LOAN)", NF_USD)
            self.calc(ws, f"I{r}", (f"=IF(B{r}>PERM_TERM,0,IF(12*B{r}<=PERM_IO_MONTHS,PERM_LOAN,"
                                     f"IF(MONTHLY_RATE=0,MAX(0,PERM_LOAN-MONTHLY_PMT*(12*B{r}-PERM_IO_MONTHS)),"
                                     f"MAX(0,PERM_LOAN*(1+MONTHLY_RATE)^(12*B{r}-PERM_IO_MONTHS)-MONTHLY_PMT*((1+MONTHLY_RATE)^(12*B{r}-PERM_IO_MONTHS)-1)/MONTHLY_RATE))))"), NF_USD)
            self.calc(ws, f"F{r}", f"=IF(B{r}>PERM_TERM,0,D{r}*PERM_LOAN*MONTHLY_RATE+E{r}*MONTHLY_PMT)", NF_USD)
            self.calc(ws, f"H{r}", f"=MAX(0,C{r}-I{r})", NF_USD)
            self.calc(ws, f"G{r}", f"=F{r}-H{r}", NF_USD)
            r += 1
        last = r - 1
        self.rows[S_AM].update(first=first, last=last)
        r += 1
        self.subsection(ws, r, "TOTALS & BALLOON", ncols=9); r += 1
        rows = [
            ("Year-15 ending balance (feeds the exit on 17)", f"=I{first + 14}", NF_USD, "LOAN_BALANCE_Y15"),
            ("Balloon balance due at maturity", f"=INDEX(I{first}:I{last},MIN(PERM_TERM,40),1)", NF_USD, "BALLOON_BALANCE"),
            ("Total interest over the term", f"=SUM(G{first}:G{last})", NF_USD, "TOTAL_INTEREST_TERM"),
            ("Total principal amortized over the term", f"=SUM(H{first}:H{last})", NF_USD, "TOTAL_PRINCIPAL_TERM"),
            ("Total debt service over the term", f"=SUM(F{first}:F{last})", NF_USD, "TOTAL_DS_TERM"),
            ("Schedule check (principal + balloon − loan; must be 0)", "=TOTAL_PRINCIPAL_TERM+BALLOON_BALANCE-PERM_LOAN", NF_USD, "AM_CHECK"),
            ("Loan matures inside the 15-year period (1/0)", "=IF(PERM_TERM<15,1,0)", "0", "PERM_MATURES_IN_HOLD"),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"A{r}", lab)
            self.calc(ws, f"C{r}", f, fmt, name=nm, out=nm in ("LOAN_BALANCE_Y15", "BALLOON_BALANCE"))
            r += 1
        ws.freeze_panes = f"C{first}"

    # ------------------------------------------------------ 08_Construction
    def build_construction(self):
        ws = self.sheet(S_CON)
        N = self.n_months
        self.title(ws, "08 · Construction Period — monthly S-curve draws, funding order, interest on the drawn balance (capitalized)",
                   "Cash costs = TDC excluding interest and the deferred fee (a deferred fee is not a cash cost). Funding order each month: closing "
                   "equity → soft / public sources → construction loan. Interest accrues on the loan balance and is capitalized into it.")
        self.widths(ws, {"A": 58, "B": 16, "C": 4})
        for m in range(1, N + 1):
            ws.column_dimensions[mcol(m)].width = 12
        r = 4
        self.section(ws, r, "DRIVERS & ACYCLIC ESTIMATES", ncols=6); r += 1
        rows = [
            ("TDC excluding construction interest (04)", "=TDC_EX_INTEREST", NF_USD, None),
            ("Deferred developer fee — pre-interest estimate (TDC ex-interest − perm loan − equity est. − soft − grants − GP)",
             "=TDC_EX_INTEREST-PERM_LOAN-TOTAL_EQUITY_EST-SOFT_LOAN-GRANTS-GP_EQUITY", NF_USD, "DDF_EST"),
            ("Cash costs to fund during construction (TDC ex-interest − deferred fee estimate)", "=TDC_EX_INTEREST-MAX(0,DDF_EST)", NF_USD, "CASH_COSTS"),
            ("Closing equity pool (closing tranche × pre-interest equity estimate, 07)", "=EQUITY_AT_CLOSE_EST", NF_USD, "EQUITY_POOL_CLOSING"),
            ("Soft / public / GP pool drawn during construction", "=SOFT_AT_CLOSING_PCT*(SOFT_LOAN+GRANTS+GP_EQUITY)", NF_USD, "SOFT_POOL_CLOSING"),
            ("Construction loan commitment", "=CONSTR_LOAN", NF_USD, None),
            ("Construction rate / term (months) / construction months", '=TEXT(CONSTR_RATE,"0.00%")&" / "&CONSTR_TERM_MO&" / "&CONSTR_MONTHS', NF_GEN, None),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"A{r}", lab)
            self.calc(ws, f"B{r}", f, fmt, name=nm)
            r += 1
        r += 1
        self.section(ws, r, "MONTHLY DRAW SCHEDULE", ncols=3 + N); r += 1
        # header: month numbers
        self.put(ws, f"A{r}", "Month", font=F_BOLD, fill=FILL_SEC)
        self.put(ws, f"B{r}", "Total", font=F_BOLD, fill=FILL_SEC)
        self.put(ws, f"C{r}", "", fill=FILL_SEC)
        for m in range(1, N + 1):
            self.put(ws, f"{mcol(m)}{r}", m, font=F_BOLD, fill=FILL_SEC, fmt="0", align=Alignment(horizontal="center"))
        hr = r; r += 1
        R = self.rows[S_CON]
        M1, MN = mcol(1), mcol(N)

        def row(key, lab, fn, fmt=NF_USD, total=None, bold=False):
            nonlocal r
            self.label(ws, f"A{r}", lab, bold=bold)
            if total:
                self.calc(ws, f"B{r}", total.replace("ROW", str(r)), fmt, bold=bold)
            for m in range(1, N + 1):
                self.calc(ws, f"{mcol(m)}{r}", fn(m), fmt, bold=bold)
            R[key] = r
            r += 1

        mh = lambda m: f"{mcol(m)}${hr}"  # month index cell (absolute row)
        row("cum", "S-curve cumulative % (logistic; steepness 0 = straight line)",
            lambda m: (f"=IF({mh(m)}>=CONSTR_MONTHS,1,IF(S_CURVE_STEEP<0.01,{mh(m)}/CONSTR_MONTHS,"
                       f"(1/(1+EXP(-S_CURVE_STEEP*({mh(m)}/CONSTR_MONTHS-0.5)))-1/(1+EXP(0.5*S_CURVE_STEEP)))/"
                       f"(1/(1+EXP(-0.5*S_CURVE_STEEP))-1/(1+EXP(0.5*S_CURVE_STEEP)))))"), NF_PCT1)
        row("incr", "Incremental draw %", lambda m: f"={mcol(m)}{R['cum']}-" + (f"{mcol(m-1)}{R['cum']}" if m > 1 else "0"), NF_PCT1,
            total=f"=SUM({M1}ROW:{MN}ROW)")
        row("draw", "Cash costs drawn", lambda m: f"=CASH_COSTS*{mcol(m)}{R['incr']}", total=f"=SUM({M1}ROW:{MN}ROW)", bold=True)
        eq_bop_row = r
        row("eq_bop", "Closing equity pool — beginning", lambda m: "=EQUITY_POOL_CLOSING" if m == 1 else f"={mcol(m-1)}{eq_bop_row+2}")
        row("eq_fund", "Funded by closing equity", lambda m: f"=MIN({mcol(m)}{R['draw']},{mcol(m)}{R['eq_bop']})", total=f"=SUM({M1}ROW:{MN}ROW)")
        row("eq_eop", "Closing equity pool — ending", lambda m: f"={mcol(m)}{R['eq_bop']}-{mcol(m)}{R['eq_fund']}")
        sf_bop_row = r
        row("sf_bop", "Soft / public pool — beginning", lambda m: "=SOFT_POOL_CLOSING" if m == 1 else f"={mcol(m-1)}{sf_bop_row+2}")
        row("sf_fund", "Funded by soft / public sources", lambda m: f"=MIN({mcol(m)}{R['draw']}-{mcol(m)}{R['eq_fund']},{mcol(m)}{R['sf_bop']})", total=f"=SUM({M1}ROW:{MN}ROW)")
        row("sf_eop", "Soft / public pool — ending", lambda m: f"={mcol(m)}{R['sf_bop']}-{mcol(m)}{R['sf_fund']}")
        row("ln_draw", "Construction loan draw (residual)",
            lambda m: f"=IF({mh(m)}<=CONSTR_TERM_MO,MAX(0,{mcol(m)}{R['draw']}-{mcol(m)}{R['eq_fund']}-{mcol(m)}{R['sf_fund']}),0)",
            total=f"=SUM({M1}ROW:{MN}ROW)", bold=True)
        bal_bop_row = r
        row("bal_bop", "Construction loan balance — beginning", lambda m: "=0" if m == 1 else f"={mcol(m-1)}{bal_bop_row+2}")
        row("int", "Interest on the balance (capitalized)", lambda m: f"=IF({mh(m)}<=CONSTR_TERM_MO,{mcol(m)}{R['bal_bop']}*CONSTR_RATE/12,0)",
            total=f"=SUM({M1}ROW:{MN}ROW)", bold=True)
        row("bal_eop", "Construction loan balance — ending",
            lambda m: f"=IF({mh(m)}<=CONSTR_TERM_MO,{mcol(m)}{R['bal_bop']}+{mcol(m)}{R['ln_draw']}+{mcol(m)}{R['int']},0)", bold=True)
        cum_cost_row = r
        row("cum_cost", "Cumulative cash costs drawn", lambda m: f"={mcol(m)}{R['draw']}" + (f"+{mcol(m-1)}{cum_cost_row}" if m > 1 else ""))
        r += 1
        self.section(ws, r, "CONSTRUCTION PERIOD RESULTS", ncols=6); r += 1
        rows = [
            ("Total cash costs drawn", f"=B{R['draw']}", NF_USD, "COSTS_DRAWN_TOTAL"),
            ("Funded by closing equity", f"=B{R['eq_fund']}", NF_USD, "EQUITY_USED_CLOSING"),
            ("Funded by soft / public sources", f"=B{R['sf_fund']}", NF_USD, "SOFT_USED_CLOSING"),
            ("Construction loan draws (excl. capitalized interest)", f"=B{R['ln_draw']}", NF_USD, "LOAN_DRAWS_TOTAL"),
            ("Construction interest (capitalized; flows to 04 and eligible basis)", f"=B{R['int']}", NF_USD, "CONSTR_INTEREST"),
            ("Peak construction loan balance", f"=MAX({M1}{R['bal_eop']}:{MN}{R['bal_eop']})", NF_USD, "PEAK_CONSTR_BALANCE"),
            ("Construction loan balance at conversion (month = term)", f"=INDEX({M1}{R['bal_eop']}:{MN}{R['bal_eop']},1,MIN(CONSTR_TERM_MO,{N}))", NF_USD, "CONSTR_BAL_AT_TERM"),
            ("Peak balance vs commitment (positive = loan under-sized)", "=PEAK_CONSTR_BALANCE-CONSTR_LOAN", NF_USD, "PEAK_VS_COMMIT"),
            ("Draw completion check (costs drawn − cash costs; must be 0)", "=COSTS_DRAWN_TOTAL-CASH_COSTS", NF_USD, "DRAW_CHECK"),
            ("Construction S=U check (uses − sources; must be 0)", "=(CASH_COSTS+CONSTR_INTEREST)-(EQUITY_USED_CLOSING+SOFT_USED_CLOSING+LOAN_DRAWS_TOTAL+CONSTR_INTEREST)", NF_USD, "CONSTR_SU_CHECK"),
            ("Interest if computed on the full commitment (the classic error)", "=CONSTR_LOAN*CONSTR_RATE*CONSTR_TERM_MO/12", NF_USD, "FULL_COMMIT_INTEREST"),
            ("Interest by the legacy average-balance method (draw factor)", "=CONSTR_LOAN*CONSTR_DRAW_FACTOR*CONSTR_RATE*CONSTR_TERM_MO/12", NF_USD, "AVG_BALANCE_INTEREST"),
            ("Effective draw factor implied by the schedule", "=IF(FULL_COMMIT_INTEREST>0,CONSTR_INTEREST/FULL_COMMIT_INTEREST,0)", NF_PCT1, "EFFECTIVE_DRAW_FACTOR"),
            ("Term coverage: term − construction − lease-up months (negative = term too short)", "=CONSTR_TERM_MO-CONSTR_MONTHS-LEASEUP_MONTHS", "0", "CONSTR_TERM_COVERAGE_MO"),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"A{r}", lab, bold=nm in ("CONSTR_INTEREST", "PEAK_CONSTR_BALANCE"))
            self.calc(ws, f"B{r}", f, fmt, name=nm, out=nm in ("CONSTR_INTEREST", "PEAK_CONSTR_BALANCE", "CONSTR_BAL_AT_TERM"))
            r += 1
        r += 1
        self.section(ws, r, "CONVERSION SOURCES & USES (take-out of the construction loan)", ncols=6); r += 1
        rows = [
            ("Use: construction loan payoff at conversion", "=CONSTR_BAL_AT_TERM", NF_USD, None),
            ("Source: permanent first mortgage", "=PERM_LOAN", NF_USD, None),
            ("Source: equity tranches after closing (completion + stabilization + 8609)", "=TOTAL_TC_EQUITY*PAYIN_SUM_PCT-EQUITY_AT_CLOSING", NF_USD, "EQUITY_POST_CLOSING"),
            ("Source: soft / public / GP sources not drawn during construction", "=(1-SOFT_AT_CLOSING_PCT)*(SOFT_LOAN+GRANTS+GP_EQUITY)", NF_USD, "SOFT_POST_CLOSING"),
            ("Conversion funding gap (payoff − sources; ≈ 0 when the deal is sourced)", "=CONSTR_BAL_AT_TERM-PERM_LOAN-EQUITY_POST_CLOSING-SOFT_POST_CLOSING", NF_USD, "CONSTR_GAP"),
            ("Conversion gap as % of TDC", "=IF(TDC_TOTAL>0,CONSTR_GAP/TDC_TOTAL,0)", NF_PCT, "CONSTR_GAP_PCT"),
            ("Equity bridge need at conversion (payoff − perm − completion tranche − post-closing soft)",
             "=MAX(0,CONSTR_BAL_AT_TERM-PERM_LOAN-(EQUITY_THRU_COMPLETION-EQUITY_AT_CLOSING)-SOFT_POST_CLOSING)", NF_USD, "BRIDGE_NEED"),
            ("Bridge is repaid by the stabilization / 8609 tranches", "=EQUITY_POST_COMPLETION", NF_USD, None),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"A{r}", lab, bold=nm in ("CONSTR_GAP", "BRIDGE_NEED"))
            self.calc(ws, f"B{r}", f, fmt, name=nm, out=nm in ("CONSTR_GAP", "BRIDGE_NEED"))
            r += 1
        ws.freeze_panes = f"D{hr + 1}"

    # ------------------------------------------------------ 11_Sources_Uses
    def build_sources_uses(self):
        ws = self.sheet(S_SU)
        self.title(ws, "11 · Permanent Sources & Uses — the deferred developer fee is the DERIVED plug",
                   "Gap = TDC − perm loan − tax-credit equity − soft sources − grants − GP equity. It is never an input: every gap strategy grows "
                   "a source or cuts a use. Negative = over-sourced; above the total fee = under-sourced.")
        self.widths(ws, {"A": 56, "B": 18, "C": 14, "D": 12, "E": 44})
        self.header_row(ws, 4, ["Permanent sources", "Amount", "$ / unit", "% of TDC", "Note"])
        r = 5
        R = self.rows[S_SU]

        def line(lab, f, nm=None, out=False, key=None, note=""):
            nonlocal r
            self.label(ws, f"A{r}", lab, bold=out)
            self.calc(ws, f"B{r}", f, NF_USD, name=nm, out=out)
            self.calc(ws, f"C{r}", f"=IF(TOTAL_UNITS>0,B{r}/TOTAL_UNITS,0)", NF_USD)
            self.calc(ws, f"D{r}", f"=IF(TDC_TOTAL>0,B{r}/TDC_TOTAL,0)", NF_PCT1)
            if note:
                self.put(ws, f"E{r}", note, font=F_ITAL)
            if key:
                R[key] = r
            r += 1

        sf = r
        line("Permanent first mortgage (09)", "=PERM_LOAN", key="perm", note="Binding constraint: see 09")
        line("LP tax-credit equity — federal (net)", "=NET_EQUITY", key="eq")
        line("LP tax-credit equity — state credits", "=STATE_EQUITY", key="steq")
        for i in range(1, 5):
            self.link(ws, f"A{r}", f'=SOFT{i}_NAME&IF(SOFT{i}_MANDATORY=1," (mandatory-pay)"," (residual receipts)")', NF_GEN)
            self.calc(ws, f"B{r}", f"=SOFT{i}_AMT", NF_USD)
            self.calc(ws, f"C{r}", f"=IF(TOTAL_UNITS>0,B{r}/TOTAL_UNITS,0)", NF_USD)
            self.calc(ws, f"D{r}", f"=IF(TDC_TOTAL>0,B{r}/TDC_TOTAL,0)", NF_PCT1)
            R[f"soft{i}"] = r
            r += 1
        line("Grants / AHP / other non-repayable", "=GRANTS", key="grants")
        line("GP / sponsor cash equity", "=GP_EQUITY", key="gp")
        line("Deferred developer fee (derived plug)", f"=TDC_TOTAL-SUM(B{sf}:B{r-1})", nm="DEFERRED_DEV_FEE", out=True, key="ddf",
             note="TDC minus all other sources")
        line("TOTAL SOURCES", f"=SUM(B{sf}:B{r-1})", nm="TOTAL_SOURCES", out=True, key="ts")
        r += 1
        self.header_row(ws, r, ["Uses", "Amount", "$ / unit", "% of TDC", ""]); r += 1
        line("Total development cost (04)", "=TDC_TOTAL", nm="TOTAL_USES", out=True, key="tu")
        r += 1
        self.section(ws, r, "CHECKS & FEE STRUCTURE", ncols=5); r += 1
        rows = [
            ("Sources − uses (must be 0)", "=TOTAL_SOURCES-TOTAL_USES", NF_USD, "SU_CHECK"),
            ("Total developer fee earned (04)", "=DEV_FEE", NF_USD, None),
            ("Cash developer fee (paid through 8609)", "=DEV_FEE-DEFERRED_DEV_FEE", NF_USD, "CASH_DEV_FEE"),
            ("Deferred fee as % of total fee", "=IF(DEV_FEE>0,DEFERRED_DEV_FEE/DEV_FEE,0)", NF_PCT1, "DDF_PCT_OF_FEE"),
            ("Funded position", '=IF(DEFERRED_DEV_FEE<-TIE_TOL,"OVER-SOURCED — reduce a source or the credit request",IF(DEFERRED_DEV_FEE>DEV_FEE+TIE_TOL,"UNDER-SOURCED — deferral exceeds the fee",IF(DDF_PCT_OF_FEE>DDF_WARN_PCT,"Sourced — heavy deferral","Sourced")))', NF_GEN, "FUNDED_POSITION"),
            ("Hard debt as % of TDC", "=IF(TDC_TOTAL>0,PERM_LOAN/TDC_TOTAL,0)", NF_PCT1, "HARD_DEBT_PCT"),
            ("Tax-credit equity as % of TDC", "=IF(TDC_TOTAL>0,(NET_EQUITY+STATE_EQUITY)/TDC_TOTAL,0)", NF_PCT1, "EQUITY_SHARE_TDC"),
            ("Soft / public / grants as % of TDC", "=IF(TDC_TOTAL>0,(SOFT_LOAN+GRANTS)/TDC_TOTAL,0)", NF_PCT1, "SOFT_SHARE_TDC"),
            ("Total sources per LIHTC unit", "=IF(LIHTC_UNITS>0,TOTAL_SOURCES/LIHTC_UNITS,0)", NF_USD, "SOURCES_PER_LIHTC_UNIT"),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"A{r}", lab, bold=nm in ("SU_CHECK", "FUNDED_POSITION"))
            self.calc(ws, f"B{r}", f, fmt, name=nm, out=nm == "FUNDED_POSITION")
            r += 1
        addr = self.names["SU_CHECK"].split("!")[1].replace("$", "")
        ws.conditional_formatting.add(addr, CellIsRule(operator="notEqual", formula=["0"], fill=FILL_RED, font=F_FLAG))
        ws.freeze_panes = "B5"

    # ---------------------------------------------------- 13_ProForma_15yr
    def build_proforma(self):
        ws = self.sheet(S_PF)
        self.title(ws, "13 · 15-Year Pro Forma & Residual Receipts Waterfall — C = Year 0, D..R = Years 1-15, S = Year 16 (forward NOI for the exit)",
                   "Each rent stream carries its own growth; vacancy per stream plus a lease-up add-on in Years 1-2; OpEx by category with its own "
                   "escalator; NOI after reserves. Waterfall: hard debt service → LP / GP fees → deferred fee → residual-receipts lenders → LP / GP split.")
        self.widths(ws, {"A": 58, "B": 16, "C": 12})
        for t in range(1, 17):
            ws.column_dimensions[ycol(t)].width = 13
        self.year_header(ws, 4, "Year", 1, 16, with_y0=True)
        HY = 4
        r = 5
        R = self.rows[S_PF]
        am_first, am_last = self.rows[S_AM]["first"], self.rows[S_AM]["last"]

        def yr(col):
            return f"({col}${HY}-1)"

        def series(key, lab, fn, fmt=NF_USD, total=None, y0=None, bold=False, out=False, name_y1=None, years=range(1, 17)):
            """fn(t, col, prev) -> formula for year t; total: formula with ROW placeholder for column B; y0: formula for C."""
            nonlocal r
            self.label(ws, f"A{r}", lab, bold=bold or out)
            if total:
                self.calc(ws, f"B{r}", total.replace("ROW", str(r)), fmt, bold=bold or out)
            if y0 is not None:
                self.calc(ws, f"C{r}", y0, fmt, bold=bold or out)
            for t in years:
                col = ycol(t)
                prev = ycol(t - 1)
                self.calc(ws, f"{col}{r}", fn(t, col, prev), fmt, bold=bold or out, out=out and t <= 15)
            if name_y1:
                self.register(name_y1, ws.title, f"D{r}")
            R[key] = r
            r += 1

        SUM15 = "=SUM(D{ROW}:R{ROW})".replace("{ROW}", "ROW")
        self.section(ws, r, "REVENUE", ncols=19); r += 1
        series("gpr_lihtc", "Gross potential rent — LIHTC units", lambda t, c, p: f"=GPR_LIHTC*(1+RENT_GROWTH)^{yr(c)}")
        series("gpr_hap", "Gross potential rent — PBV / HAP units", lambda t, c, p: f"=GPR_HAP*(1+G_RENT_HAP)^{yr(c)}")
        series("gpr_market", "Gross potential rent — market units", lambda t, c, p: f"=GPR_MARKET*(1+G_RENT_MARKET)^{yr(c)}")
        series("gpr", "Gross potential rent (total)", lambda t, c, p: f"={c}{R['gpr_lihtc']}+{c}{R['gpr_hap']}+{c}{R['gpr_market']}", bold=True)
        series("addon", "Lease-up vacancy add-on (driver)", lambda t, c, p: f"=IF({c}${HY}=1,LEASEUP_VAC_Y1,IF({c}${HY}=2,LEASEUP_VAC_Y2,0))", NF_PCT1)
        series("vac_lihtc", "Less: vacancy & collection — LIHTC", lambda t, c, p: f"=-{c}{R['gpr_lihtc']}*(VACANCY_PCT+{c}{R['addon']})")
        series("vac_hap", "Less: vacancy & collection — PBV / HAP", lambda t, c, p: f"=-{c}{R['gpr_hap']}*(VACANCY_PCT_HAP+{c}{R['addon']})")
        series("vac_market", "Less: vacancy & collection — market", lambda t, c, p: f"=-{c}{R['gpr_market']}*(VACANCY_PCT_MARKET+{c}{R['addon']})")
        series("vac", "Total vacancy & collection loss", lambda t, c, p: f"={c}{R['vac_lihtc']}+{c}{R['vac_hap']}+{c}{R['vac_market']}")
        series("nri", "Net rental income", lambda t, c, p: f"={c}{R['gpr']}+{c}{R['vac']}")
        series("oi", "Other income (net of collection)", lambda t, c, p: f"=OTHER_INCOME_Y1*OTHER_INC_COLLECT*(1+G_OTHER_INC)^{yr(c)}")
        series("egi", "Effective gross income", lambda t, c, p: f"={c}{R['nri']}+{c}{R['oi']}", bold=True, total=SUM15)
        r += 1
        self.section(ws, r, "OPERATING EXPENSES", ncols=19); r += 1
        of = r
        gmap = {"taxes": ("OPEX_TAXES", "G_TAXES"), "insurance": ("OPEX_INSURANCE", "INSURANCE_GROWTH"), "utilities": ("OPEX_UTILITIES", "G_UTILITIES"),
                "repairs_maintenance": ("OPEX_RM", "G_RM"), "payroll": ("OPEX_PAYROLL", "G_PAYROLL"), "admin": ("OPEX_ADMIN", "G_ADMIN"),
                "marketing": ("OPEX_MARKETING", "G_MARKETING"), "other": ("OPEX_OTHER", "G_OTHER_OPEX")}
        for key, disp, _g in OPEX_CATS:
            nm, g = gmap[key]
            series(f"opex_{key}", disp, lambda t, c, p, nm=nm, g=g: f"={nm}*(1+{g})^{yr(c)}")
        series("mgmt", "Management fee (% of EGI)", lambda t, c, p: f"=MGMT_FEE_PCT*{c}{R['egi']}")
        series("opex", "Total operating expenses (excl. reserves)", lambda t, c, p: f"=SUM({c}{of}:{c}{r-1})", bold=True, total=SUM15)
        series("opex_ex_mgmt", "Operating expenses excluding management fee", lambda t, c, p: f"={c}{R['opex']}-{c}{R['mgmt']}")
        series("reserves", "Replacement reserves", lambda t, c, p: f"=REPL_RESERVE_PU*TOTAL_UNITS*(1+RESERVE_GROWTH)^{yr(c)}")
        series("noi", "NET OPERATING INCOME (after reserves)", lambda t, c, p: f"={c}{R['egi']}-{c}{R['opex']}-{c}{R['reserves']}", out=True, total=SUM15, name_y1="NOI_Y1_PF")
        self.register("NOI_Y15", ws.title, f"R{R['noi']}")
        self.register("NOI_Y16", ws.title, f"S{R['noi']}")
        r += 1
        self.section(ws, r, "DEBT SERVICE & COVERAGE", ncols=19); r += 1
        series("perm_ds", "Permanent first mortgage debt service (10)", lambda t, c, p: f"=INDEX({q(S_AM)}!$F${am_first}:$F${am_last},{c}${HY},1)", total=SUM15)
        for i in range(1, 5):
            series(f"soft_ds{i}", f"Mandatory soft debt service — source {i}",
                   lambda t, c, p, i=i: f"=IF(AND(SOFT{i}_MANDATORY=1,{c}${HY}<=SOFT{i}_TERM),SOFT{i}_PMT,0)", total=SUM15)
        series("soft_ds", "Total mandatory soft debt service", lambda t, c, p: f"=SUM({c}{R['soft_ds1']}:{c}{R['soft_ds4']})", total=SUM15)
        series("hard_ds", "Total hard debt service (perm + mandatory soft)", lambda t, c, p: f"={c}{R['perm_ds']}+{c}{R['soft_ds']}", bold=True, total=SUM15)
        series("cf_after_ds", "Cash flow after hard debt service", lambda t, c, p: f"={c}{R['noi']}-{c}{R['hard_ds']}", bold=True, total=SUM15)
        series("dcr_senior", "DCR — first mortgage only", lambda t, c, p: f"=IF({c}{R['perm_ds']}>0,{c}{R['noi']}/{c}{R['perm_ds']},0)", NF_X)
        series("dcr", "DCR — all hard debt (tested)", lambda t, c, p: f"=IF({c}{R['hard_ds']}>0,{c}{R['noi']}/{c}{R['hard_ds']},0)", NF_X, out=True)
        r += 1
        self.section(ws, r, "RESIDUAL RECEIPTS WATERFALL (order per 02: fees → deferred fee ↔ RR lenders → LP / GP split)", ncols=19); r += 1
        series("avail0", "Cash available for the waterfall (MAX(0, cash flow after hard DS))", lambda t, c, p: f"=MAX(0,{c}{R['cf_after_ds']})", total=SUM15)
        series("deficit", "Operating deficit (funded from the operating reserve)", lambda t, c, p: f"=MIN(0,{c}{R['cf_after_ds']})", total=SUM15)
        series("lp_fee_due", "LP asset management fee — due", lambda t, c, p: f"=LP_AM_FEE_Y1*(1+LP_AM_FEE_GROWTH)^{yr(c)}", total=SUM15)
        series("lp_fee_paid", "LP asset management fee — paid", lambda t, c, p: f"=MIN({c}{R['avail0']},{c}{R['lp_fee_due']})", total=SUM15)
        series("gp_fee_due", "GP partnership management fee — due", lambda t, c, p: f"=GP_FEE_Y1*(1+GP_FEE_GROWTH)^{yr(c)}", total=SUM15)
        series("gp_fee_paid", "GP partnership management fee — paid", lambda t, c, p: f"=MIN({c}{R['avail0']}-{c}{R['lp_fee_paid']},{c}{R['gp_fee_due']})", total=SUM15)
        series("avail1", "Cash after fees", lambda t, c, p: f"={c}{R['avail0']}-{c}{R['lp_fee_paid']}-{c}{R['gp_fee_paid']}", total=SUM15)
        # soft-loan balances (mandatory: amortize by payment; residual receipts: accrue and take RR payments)
        for i in range(1, 5):
            sb_bop_row = r
            series(f"sb{i}_bop", f"Soft source {i} — balance, beginning", lambda t, c, p, i=i, rr=sb_bop_row: f"=SOFT{i}_AMT" if t == 1 else f"={p}{rr + 2}", years=range(1, 16))
            series(f"sb{i}_acc", f"Soft source {i} — balance after accrual", lambda t, c, p, i=i: f"={c}{R[f'sb{i}_bop']}*(1+SOFT{i}_RATE)", years=range(1, 16))
            series(f"sb{i}_eop", f"Soft source {i} — balance, ending", lambda t, c, p, i=i: f"=MAX(0,{c}{R[f'sb{i}_acc']}-IF(SOFT{i}_MANDATORY=1,{c}{R[f'soft_ds{i}']},{c}{R['rr_paid'] if 'rr_paid' in R else 0}))", years=range(1, 16))
        # the eop rows above reference rr_paid, which is built below; patch after building (see fixup)
        series("rr_acc_total", "Residual-receipts balances after accrual (RR sources only)",
               lambda t, c, p: "=" + "+".join(f"(1-SOFT{i}_MANDATORY)*{c}{R[f'sb{i}_acc']}" for i in range(1, 5)), years=range(1, 16))
        ddf_bop_row = r
        series("ddf_bop", "Deferred developer fee — balance, beginning", lambda t, c, p: "=MAX(0,DEFERRED_DEV_FEE)" if t == 1 else f"={p}{ddf_bop_row + 3}", years=range(1, 16))
        series("ddf_acc", "Deferred developer fee — after accrual", lambda t, c, p: f"={c}{R['ddf_bop']}*(1+DDF_RATE)", years=range(1, 16))
        series("ddf_paid", "Deferred developer fee — paid",
               lambda t, c, p: (f"=IF(DDF_BEFORE_RR=1,MIN({c}{R['avail1']},{c}{R['ddf_acc']}),"
                                f"MIN({c}{R['avail1']}-MIN(RR_LENDER_SPLIT*{c}{R['avail1']},{c}{R['rr_acc_total']}),{c}{R['ddf_acc']}))"),
               total=SUM15, years=range(1, 16))
        series("ddf_eop", "Deferred developer fee — balance, ending", lambda t, c, p: f"={c}{R['ddf_acc']}-{c}{R['ddf_paid']}", years=range(1, 16))
        series("rr_paid", "Residual-receipts payments to soft lenders (pro-rata by balance)",
               lambda t, c, p: (f"=IF(DDF_BEFORE_RR=1,MIN(RR_LENDER_SPLIT*({c}{R['avail1']}-{c}{R['ddf_paid']}),{c}{R['rr_acc_total']}),"
                                f"MIN(RR_LENDER_SPLIT*{c}{R['avail1']},{c}{R['rr_acc_total']}))"),
               total=SUM15, years=range(1, 16))
        # fixup: soft-balance ending rows now know the rr_paid row (pro-rata share of the RR payment)
        for i in range(1, 5):
            for t in range(1, 16):
                c = ycol(t)
                ws[f"{c}{R[f'sb{i}_eop']}"].value = (f"=MAX(0,{c}{R[f'sb{i}_acc']}-IF(SOFT{i}_MANDATORY=1,{c}{R[f'soft_ds{i}']},"
                                                   f"IF({c}{R['rr_acc_total']}>0,{c}{R['rr_paid']}*{c}{R[f'sb{i}_acc']}/{c}{R['rr_acc_total']},0)))")
        series("remaining", "Cash remaining for the partners", lambda t, c, p: f"={c}{R['avail1']}-{c}{R['ddf_paid']}-{c}{R['rr_paid']}", total=SUM15, years=range(1, 16))
        series("lp_dist", "LP cash distribution", lambda t, c, p: f"=LP_CASH_SHARE*{c}{R['remaining']}", total=SUM15, bold=True, years=range(1, 16))
        series("gp_dist", "GP cash distribution", lambda t, c, p: f"={c}{R['remaining']}-{c}{R['lp_dist']}", total=SUM15, bold=True, years=range(1, 16))
        series("wf_check", "Waterfall check (payouts − cash available; must be 0)",
               lambda t, c, p: f"={c}{R['lp_fee_paid']}+{c}{R['gp_fee_paid']}+{c}{R['ddf_paid']}+{c}{R['rr_paid']}+{c}{R['lp_dist']}+{c}{R['gp_dist']}-{c}{R['avail0']}",
               total=SUM15, years=range(1, 16))
        series("soft_bal_total", "Total soft-loan balances, ending (feeds the exit on 17)", lambda t, c, p: "=" + "+".join(f"{c}{R[f'sb{i}_eop']}" for i in range(1, 5)), years=range(1, 16))
        series("lp_fee_short", "LP fee shortfall flag", lambda t, c, p: f"=IF({c}{R['lp_fee_paid']}<{c}{R['lp_fee_due']}-TIE_TOL,1,0)", "0", total=SUM15, years=range(1, 16))
        series("ddf_paid_flag", "Deferred fee repaid flag (balance ≤ $1)", lambda t, c, p: f"=IF({c}{R['ddf_eop']}<=1,1,0)", "0", years=range(1, 16))
        r += 1
        self.section(ws, r, "SUMMARY METRICS", ncols=19); r += 1
        d, rr = R["dcr"], R
        rows = [
            ("Year-1 DCR (all hard debt, as modeled)", f"=D{d}", NF_X, "DCR_Y1"),
            ("Minimum DCR, Years 1-15", f"=MIN(D{d}:R{d})", NF_X, "DCR_MIN"),
            ("Year of minimum DCR", f"=MATCH(DCR_MIN,D{d}:R{d},0)", "0", "DCR_MIN_YEAR"),
            ("Minimum DCR, Years 2-15 (post lease-up)", f"=MIN(E{d}:R{d})", NF_X, "DCR_MIN_Y2_15"),
            ("Years with DCR below 1.00x", f'=COUNTIF(D{d}:R{d},"<1")', "0", "DCR_BELOW_1_COUNT"),
            ("Pro forma tie: Year-1 NOI (13) − Year-1 NOI as modeled (12); must be 0", "=NOI_Y1_PF-NOI_Y1_MODELED", NF_USD, "PF_TIE_CHECK"),
            ("Deferred fee payoff year (0 = none deferred; 99 = not repaid by Year 15)",
             f"=IF(DEFERRED_DEV_FEE<=0,0,IF(R{rr['ddf_eop']}>1,99,16-SUM(D{rr['ddf_paid_flag']}:R{rr['ddf_paid_flag']})))", "0", "DDF_PAYOFF_YEAR"),
            ("Deferred fee unpaid at Year 15", f"=R{rr['ddf_eop']}", NF_USD, "DDF_UNPAID_Y15"),
            ("Cumulative deferred fee repaid, Years 1-15", f"=B{rr['ddf_paid']}", NF_USD, "CUM_DDF_PAID"),
            ("Cumulative LP cash distributions", f"=B{rr['lp_dist']}", NF_USD, "CUM_LP_DIST"),
            ("Cumulative GP cash distributions", f"=B{rr['gp_dist']}", NF_USD, "CUM_GP_DIST"),
            ("Cumulative residual-receipts payments to soft lenders", f"=B{rr['rr_paid']}", NF_USD, "CUM_RR_PAID"),
            ("Cumulative operating deficits (negative)", f"=B{rr['deficit']}", NF_USD, "CUM_DEFICIT"),
            ("Years with an LP fee shortfall", f"=B{rr['lp_fee_short']}", "0", "LP_FEE_SHORT_COUNT"),
            ("Soft-loan balances at Year 15 (all sources)", f"=R{rr['soft_bal_total']}", NF_USD, "SOFT_BAL_Y15"),
            ("Waterfall check, all years (must be 0)", f"=B{rr['wf_check']}", NF_USD, "WF_CHECK"),
            ("15-year cumulative NOI", f"=B{rr['noi']}", NF_USD, "CUM_NOI"),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"A{r}", lab, bold=nm in ("DCR_MIN", "DDF_PAYOFF_YEAR"))
            self.calc(ws, f"B{r}", f, fmt, name=nm, out=nm in ("DCR_Y1", "DCR_MIN", "DDF_PAYOFF_YEAR"))
            r += 1
        for nm in ("PF_TIE_CHECK", "WF_CHECK"):
            addr = self.names[nm].split("!")[1].replace("$", "")
            ws.conditional_formatting.add(addr, CellIsRule(operator="notEqual", formula=["0"], fill=FILL_RED, font=F_FLAG))
        ws.conditional_formatting.add(f"D{d}:R{d}", CellIsRule(operator="lessThan", formula=["DCR_FLOOR_MIN"], fill=FILL_YELLOW))
        ws.conditional_formatting.add(f"D{d}:R{d}", CellIsRule(operator="lessThan", formula=["1"], fill=FILL_RED, font=F_FLAG))
        # charts
        ch = BarChart(); ch.type = "col"; ch.title = "NOI vs hard debt service"; ch.height = 7.5; ch.width = 18
        cats = Reference(ws, min_col=4, max_col=18, min_row=HY, max_row=HY)
        for key, ttl in (("noi", "NOI"), ("hard_ds", "Hard debt service")):
            ch.series.append(Series(Reference(ws, min_col=4, max_col=18, min_row=R[key], max_row=R[key]), title=ttl))
        ch.set_categories(cats)
        ws.add_chart(ch, "U5")
        lc = LineChart(); lc.title = "DCR — all hard debt"; lc.height = 7.5; lc.width = 18
        lc.series.append(Series(Reference(ws, min_col=4, max_col=18, min_row=R["dcr"], max_row=R["dcr"]), title="DCR"))
        lc.set_categories(cats)
        ws.add_chart(lc, "U22")
        ws.freeze_panes = "D5"

    # -------------------------------------------------- 17_LP_GP_Economics
    def build_lp_gp(self):
        ws = self.sheet(S_LPGP)
        self.title(ws, "17 · LP & Developer / GP Economics — Year-15 exit, LP cash flow with credits at face value, developer cash flow",
                   "LP IRR here = pay-in tranches out, credits + cash + exit share in (pre-tax-loss yield; depreciation benefits are excluded, so it "
                   "reads below the syndicator's after-tax IRR). Developer economics = cash fee + deferred fee repayments + GP fees + GP cash + GP exit.")
        self.widths(ws, {"A": 58, "B": 16, "C": 12})
        for t in range(1, 16):
            ws.column_dimensions[ycol(t)].width = 13
        R = self.rows[S_LPGP]
        PF = self.rows[S_PF]
        CR = self.rows[S_CR]
        pf_, pl_ = CR["payin_first"], CR["payin_last"]
        r = 4
        self.section(ws, r, "YEAR-15 EXIT", ncols=19); r += 1
        rows = [
            ("Exit scenario (fmv / rofr_min)", "=EXIT_SCENARIO", NF_GEN, None),
            ("Year-16 NOI (forward, 13)", "=NOI_Y16", NF_USD, None),
            ("Exit cap rate", "=EXIT_CAP", NF_PCT, None),
            ("§42(i)(7) minimum ROFR price (debt + unpaid fee + exit taxes)", "=LOAN_BALANCE_Y15+SOFT_BAL_Y15+DDF_UNPAID_Y15+EXIT_TAX_LIABILITY", NF_USD, "ROFR_PRICE"),
            ("Gross exit value", '=IF(EXIT_SCENARIO="fmv",IF(EXIT_CAP>0,NOI_Y16/EXIT_CAP,0),ROFR_PRICE)', NF_USD, "GROSS_EXIT_VALUE"),
            ("Less: selling costs (FMV sale only)", '=-IF(EXIT_SCENARIO="fmv",GROSS_EXIT_VALUE*SELLING_COSTS_PCT,0)', NF_USD, "EXIT_SELLING_COSTS"),
            ("Less: permanent loan balance at Year 15 (10)", "=-LOAN_BALANCE_Y15", NF_USD, None),
            ("Less: soft-loan balances at Year 15 (13)", "=-SOFT_BAL_Y15", NF_USD, None),
            ("Less: deferred developer fee unpaid at Year 15 (13)", "=-DDF_UNPAID_Y15", NF_USD, None),
            ("Net exit proceeds to the partners", "=MAX(0,GROSS_EXIT_VALUE+EXIT_SELLING_COSTS-LOAN_BALANCE_Y15-SOFT_BAL_Y15-DDF_UNPAID_Y15)", NF_USD, "NET_EXIT_PROCEEDS"),
            ("LP share of net exit proceeds", "=LP_EXIT_SHARE*NET_EXIT_PROCEEDS", NF_USD, "LP_EXIT"),
            ("GP share of net exit proceeds", "=NET_EXIT_PROCEEDS-LP_EXIT", NF_USD, "GP_EXIT"),
            ("Exit value per unit", "=IF(TOTAL_UNITS>0,GROSS_EXIT_VALUE/TOTAL_UNITS,0)", NF_USD, "EXIT_VALUE_PER_UNIT"),
            ("Exit value as % of TDC", "=IF(TDC_TOTAL>0,GROSS_EXIT_VALUE/TDC_TOTAL,0)", NF_PCT1, "EXIT_VALUE_PCT_TDC"),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"A{r}", lab, bold=nm in ("NET_EXIT_PROCEEDS",))
            self.calc(ws, f"B{r}", f, fmt, name=nm, out=nm in ("NET_EXIT_PROCEEDS", "LP_EXIT"))
            r += 1
        r += 1
        self.section(ws, r, "LP CASH FLOW (credits at face value)", ncols=19); r += 1
        self.year_header(ws, r, "Year", 1, 15, with_y0=True); HY = r; r += 1

        def series(key, lab, fn, fmt=NF_USD, bold=False, out=False, total=True):
            nonlocal r
            self.label(ws, f"A{r}", lab, bold=bold or out)
            if total:
                self.calc(ws, f"B{r}", f"=SUM(C{r}:R{r})", fmt, bold=bold or out)
            for t in range(0, 16):
                c = ycol(t)
                self.calc(ws, f"{c}{r}", fn(t, c), fmt, bold=bold or out, out=out)
            R[key] = r
            r += 1

        series("lp_contrib", "LP capital contributions (pay-in tranches, 07)",
               lambda t, c: f"=-SUMIF({q(S_CR)}!$C${pf_}:$C${pl_},{c}${HY},{q(S_CR)}!$E${pf_}:$E${pl_})")
        series("lp_fed", "Federal credits delivered (07)", lambda t, c: f"={q(S_CR)}!{c}{CR['fed_credit']}")
        series("lp_state", "State credits delivered (07)", lambda t, c: f"={q(S_CR)}!{c}{CR['state_credit']}")
        series("lp_dist", "LP cash distributions (13)", lambda t, c: "=0" if t == 0 else f"={q(S_PF)}!{c}{PF['lp_dist']}")
        series("lp_exit", "LP share of net exit proceeds", lambda t, c: f"=IF({c}${HY}=15,LP_EXIT,0)")
        series("lp_cf", "LP cash flow (IRR input)",
               lambda t, c: f"={c}{R['lp_contrib']}+{c}{R['lp_fed']}+{c}{R['lp_state']}+{c}{R['lp_dist']}+{c}{R['lp_exit']}", out=True)
        lp = R["lp_cf"]
        r += 1
        rows = [
            ("LP IRR — 15-year (credits at face + cash + exit)", f'=IFERROR(IRR(C{lp}:R{lp},0.05),"n/a")', NF_PCT, "LP_IRR"),
            ("LP equity multiple (inflows / contributions)", f"=IF(-B{R['lp_contrib']}>0,(B{R['lp_fed']}+B{R['lp_state']}+B{R['lp_dist']}+B{R['lp_exit']})/-B{R['lp_contrib']},0)", NF_X, "LP_EM"),
            ("Total LP contributions", f"=-B{R['lp_contrib']}", NF_USD, "LP_TOTAL_CONTRIB"),
            ("Total credits delivered (federal + state)", f"=B{R['lp_fed']}+B{R['lp_state']}", NF_USD, "LP_TOTAL_CREDITS"),
            ("Credit coverage (credits / contributions)", "=IF(LP_TOTAL_CONTRIB>0,LP_TOTAL_CREDITS/LP_TOTAL_CONTRIB,0)", NF_X, "CREDIT_COVERAGE"),
            ("LP IRR vs hurdle", '=IF(LP_IRR_HURDLE<=0,"N/A",IF(ISNUMBER(LP_IRR),IF(LP_IRR>=LP_IRR_HURDLE,"PASS","WARN"),"WARN"))', NF_GEN, "LP_IRR_STATUS"),
            ("LP IRR shortfall vs hurdle (negative = below)", '=IF(ISNUMBER(LP_IRR),LP_IRR-LP_IRR_HURDLE,0)', NF_PCT, "LP_IRR_GAP"),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"A{r}", lab, bold=nm == "LP_IRR")
            self.calc(ws, f"B{r}", f, fmt, name=nm, out=nm in ("LP_IRR", "LP_EM"))
            r += 1
        r += 1
        self.section(ws, r, "DEVELOPER / GP CASH FLOW", ncols=19); r += 1
        self.year_header(ws, r, "Year", 1, 15, with_y0=True); HY2 = r; r += 1

        def series2(key, lab, fn, fmt=NF_USD, bold=False, out=False):
            nonlocal r
            self.label(ws, f"A{r}", lab, bold=bold or out)
            self.calc(ws, f"B{r}", f"=SUM(C{r}:R{r})", fmt, bold=bold or out)
            for t in range(0, 16):
                c = ycol(t)
                self.calc(ws, f"{c}{r}", fn(t, c), fmt, bold=bold or out, out=out)
            R[key] = r
            r += 1

        series2("gp_equity", "GP / sponsor cash equity contributed", lambda t, c: f"=IF({c}${HY2}=0,-GP_EQUITY,0)")
        series2("cash_fee", "Cash developer fee received (closing / completion / final installment)",
                lambda t, c: (f"=MAX(0,CASH_DEV_FEE)*(IF({c}${HY2}=0,DEV_FEE_CASH_CLOSING_PCT,0)+IF({c}${HY2}=1,DEV_FEE_CASH_COMPLETION_PCT,0)"
                              f"+IF({c}${HY2}=DEV_FEE_FINAL_YEAR,1-DEV_FEE_CASH_CLOSING_PCT-DEV_FEE_CASH_COMPLETION_PCT,0))"))
        series2("ddf_rec", "Deferred developer fee repayments (13)", lambda t, c: "=0" if t == 0 else f"={q(S_PF)}!{c}{PF['ddf_paid']}")
        series2("gp_fees", "GP partnership management fees received (13)", lambda t, c: "=0" if t == 0 else f"={q(S_PF)}!{c}{PF['gp_fee_paid']}")
        series2("gp_dist", "GP cash distributions (13)", lambda t, c: "=0" if t == 0 else f"={q(S_PF)}!{c}{PF['gp_dist']}")
        series2("gp_exit", "GP share of net exit proceeds", lambda t, c: f"=IF({c}${HY2}=15,GP_EXIT,0)")
        series2("dev_cf", "Developer / GP cash flow (IRR input)",
                lambda t, c: f"={c}{R['gp_equity']}+{c}{R['cash_fee']}+{c}{R['ddf_rec']}+{c}{R['gp_fees']}+{c}{R['gp_dist']}+{c}{R['gp_exit']}", out=True)
        dv = R["dev_cf"]
        r += 1
        rows = [
            ("Total developer / GP cash over 15 years", f"=B{dv}", NF_USD, "DEV_TOTAL_CASH"),
            ("Developer IRR (n/a when no GP equity is at risk)", f'=IF(GP_EQUITY>0,IFERROR(IRR(C{dv}:R{dv},0.1),"n/a"),"n/a")', NF_PCT, "DEV_IRR"),
            ("Developer equity multiple (n/a when no GP equity)", f"=IF(GP_EQUITY>0,(B{dv}+GP_EQUITY)/GP_EQUITY,0)", NF_X, "DEV_EM"),
            ("Fee recovery (cash fee + deferred repaid, Years 0-15) / total fee", f"=IF(DEV_FEE>0,(B{R['cash_fee']}+B{R['ddf_rec']})/DEV_FEE,0)", NF_PCT1, "FEE_RECOVERY"),
            ("Deferred fee unpaid at Year 15 (13)", "=DDF_UNPAID_Y15", NF_USD, None),
            ("Deferred fee payoff year (13)", "=DDF_PAYOFF_YEAR", "0", None),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"A{r}", lab, bold=nm in ("DEV_TOTAL_CASH",))
            self.calc(ws, f"B{r}", f, fmt, name=nm, out=nm in ("DEV_TOTAL_CASH", "FEE_RECOVERY"))
            r += 1
        self.status_cf(ws, f"B4:B{r}")
        ws.freeze_panes = "C5"

    # ------------------------------------------------------ 15_Sensitivity
    def build_sensitivity(self):
        ws = self.sheet(S_SENS)
        self.title(ws, "15 · Sensitivity — where the deal breaks: funding gap, minimum DCR, LP IRR; base case in gold",
                   "Grid 1 re-sizes the permanent loan at each rate (constrained mode) and re-prices equity. Grid 2 re-runs NOI with uniform OpEx and "
                   "vacancy shocks. Grid 3 re-runs the LP cash flow (distributions held at base — second-order). Breakevens are algebraic.")
        self.widths(ws, {"A": 46, "B": 16, "C": 14, "D": 14, "E": 14, "F": 14, "G": 14, "H": 14})
        R = self.rows[S_SENS]
        PF = self.rows[S_PF]
        LG = self.rows[S_LPGP]
        r = 4
        # ---------------- Grid 1: deferred fee (pricing x rate)
        self.section(ws, r, "GRID 1 — DEFERRED DEVELOPER FEE ($): credit pricing (rows) × permanent rate (columns)", ncols=8); r += 1
        self.label(ws, f"A{r}", "Permanent rate →", bold=True)
        self.label(ws, f"B{r}", "Equity at pricing ↓", bold=True)
        hdr = r
        for j in range(1, 6):
            col = get_column_letter(2 + j)
            self.calc(ws, f"{col}{r}", f"=PERM_RATE+SENS_RATE_{j}/10000", NF_PCT, bold=True)
        r += 1
        self.label(ws, f"A{r}", "Permanent loan at that rate (constrained mode re-sizes; upstream mode holds)", italic=True)
        loanrow = r
        for j in range(1, 6):
            col = get_column_letter(2 + j)
            const = f"(-PMT({col}${hdr}/12,PERM_AMORT*12,1)*12)"
            dcr_loan = f"IF({const}>0,MAX_DS/{const},0)"
            self.calc(ws, f"{col}{r}", (f'=IF(PERM_SIZING_MODE="upstream",PERM_LOAN,MIN({dcr_loan},IF(AND(LTV_MAX>0,PERM_VALUE>0),LTV_MAX*PERM_VALUE,{dcr_loan}),'
                                        f'IF(PERM_LOAN_CAP>0,PERM_LOAN_CAP,{dcr_loan})))'), NF_USD)
        r += 1
        g1 = r
        for i in range(1, 6):
            self.calc(ws, f"A{r}", f"=CREDIT_PRICING+SENS_PRICE_{i}", NF_NUM4, bold=True)
            self.calc(ws, f"B{r}", f"=TEN_YEAR_CREDIT*A{r}-INVESTOR_ADJ+STATE_EQUITY", NF_USD)
            for j in range(1, 6):
                col = get_column_letter(2 + j)
                c = self.calc(ws, f"{col}{r}", f"=TDC_TOTAL-{col}${loanrow}-$B{r}-SOFT_LOAN-GRANTS-GP_EQUITY", NF_USD)
                if i == 3 and j == 3:
                    c.fill = FILL_BASE
            r += 1
        rng = f"C{g1}:G{r - 1}"
        ws.conditional_formatting.add(rng, CellIsRule(operator="greaterThan", formula=["DEV_FEE"], fill=FILL_RED, font=F_FLAG))
        ws.conditional_formatting.add(rng, CellIsRule(operator="lessThan", formula=["0"], fill=FILL_RED, font=F_FLAG))
        ws.conditional_formatting.add(rng, CellIsRule(operator="between", formula=["DEV_FEE*DDF_WARN_PCT", "DEV_FEE"], fill=FILL_YELLOW))
        ws.conditional_formatting.add(rng, CellIsRule(operator="between", formula=["0", "DEV_FEE*DDF_WARN_PCT"], fill=FILL_GREEN))
        self.register("SENS_DDF_BASE", ws.title, f"E{g1 + 2}")
        self.label(ws, f"A{r}", "Green ≤ WARN share of the fee · yellow ≤ total fee · red = deferral exceeds the fee or the deal is over-sourced", italic=True)
        r += 2
        # ---------------- Grid 2: minimum DCR (OpEx x vacancy) — engine block below
        self.section(ws, r, "GRID 2 — MINIMUM DCR, YEARS 1-15: OpEx shock (rows) × vacancy shock (columns)", ncols=8); r += 1
        self.label(ws, f"A{r}", "Vacancy delta →", bold=True)
        hdr2 = r
        for j in range(1, 6):
            col = get_column_letter(2 + j)
            self.calc(ws, f"{col}{r}", f"=SENS_VAC_{j}", NF_PCT1, bold=True)
        r += 1
        g2 = r
        r += 5  # reserve grid rows; filled after the engine
        rng2 = f"C{g2}:G{g2 + 4}"
        ws.conditional_formatting.add(rng2, CellIsRule(operator="lessThan", formula=["1"], fill=FILL_RED, font=F_FLAG))
        ws.conditional_formatting.add(rng2, CellIsRule(operator="between", formula=["1", "DCR_FLOOR_MIN"], fill=FILL_YELLOW))
        ws.conditional_formatting.add(rng2, CellIsRule(operator="greaterThanOrEqual", formula=["DCR_FLOOR_MIN"], fill=FILL_GREEN))
        self.label(ws, f"A{r}", "Green ≥ DCR floor · yellow between 1.00x and the floor · red below 1.00x", italic=True)
        r += 2
        # ---------------- Grid 3: LP IRR (pricing x exit cap)
        self.section(ws, r, "GRID 3 — LP IRR: credit pricing (rows) × exit cap rate (columns)", ncols=8); r += 1
        self.label(ws, f"A{r}", "Exit cap →", bold=True)
        hdr3 = r
        for j in range(1, 6):
            col = get_column_letter(2 + j)
            self.calc(ws, f"{col}{r}", f"=EXIT_CAP+SENS_EXITCAP_{j}/10000", NF_PCT, bold=True)
        r += 1
        self.label(ws, f"A{r}", "LP exit proceeds at that cap", italic=True)
        exitrow = r
        for j in range(1, 6):
            col = get_column_letter(2 + j)
            self.calc(ws, f"{col}{r}", (f'=LP_EXIT_SHARE*MAX(0,IF(EXIT_SCENARIO="fmv",IF({col}${hdr3}>0,NOI_Y16/{col}${hdr3},0)*(1-SELLING_COSTS_PCT),ROFR_PRICE)'
                                        f'-LOAN_BALANCE_Y15-SOFT_BAL_Y15-DDF_UNPAID_Y15)'), NF_USD)
        r += 1
        g3 = r
        r += 5
        rng3 = f"C{g3}:G{g3 + 4}"
        ws.conditional_formatting.add(rng3, CellIsRule(operator="lessThan", formula=["LP_IRR_HURDLE"], fill=FILL_YELLOW))
        ws.conditional_formatting.add(rng3, CellIsRule(operator="greaterThanOrEqual", formula=["LP_IRR_HURDLE"], fill=FILL_GREEN))
        self.label(ws, f"A{r}", "Green ≥ LP IRR hurdle · yellow below. Distributions held at base; pricing changes scale the pay-in.", italic=True)
        r += 2
        # ---------------- Breakevens
        self.section(ws, r, "BREAKEVENS (algebraic, from the base case)", ncols=8); r += 1
        n_, ds_, ox_, gp_ = PF["noi"], PF["hard_ds"], PF["opex_ex_mgmt"], PF["gpr"]
        rows = [
            ("Credit pricing at which no fee is deferred (DDF = 0)", "=IF(TEN_YEAR_CREDIT>0,CREDIT_PRICING+DEFERRED_DEV_FEE/TEN_YEAR_CREDIT,0)", NF_NUM4, "BE_PRICING_NO_DEFERRAL"),
            ("Credit pricing at which the deferral equals the total fee", "=IF(TEN_YEAR_CREDIT>0,CREDIT_PRICING+(DEFERRED_DEV_FEE-DEV_FEE)/TEN_YEAR_CREDIT,0)", NF_NUM4, "BE_PRICING_FULL_DEFERRAL"),
            ("Pricing cushion before the deferral exceeds the fee ($ per credit)", "=CREDIT_PRICING-BE_PRICING_FULL_DEFERRAL", NF_NUM4, "PRICING_CUSHION"),
            ("Cost overrun absorbable by additional deferral ($, = cash fee)", "=MAX(0,DEV_FEE-DEFERRED_DEV_FEE)", NF_USD, "OVERRUN_CAPACITY"),
            ("… as % of hard costs + contingency", "=IF(HARD_COSTS+CONTINGENCY>0,OVERRUN_CAPACITY/(HARD_COSTS+CONTINGENCY),0)", NF_PCT1, "OVERRUN_CAPACITY_PCT"),
            ("Uniform OpEx increase that drives the minimum DCR to 1.00x (at the min-DCR year)",
             f"=IF(INDEX({q(S_PF)}!D{ox_}:R{ox_},1,DCR_MIN_YEAR)>0,(INDEX({q(S_PF)}!D{n_}:R{n_},1,DCR_MIN_YEAR)-INDEX({q(S_PF)}!D{ds_}:R{ds_},1,DCR_MIN_YEAR))/INDEX({q(S_PF)}!D{ox_}:R{ox_},1,DCR_MIN_YEAR),0)", NF_PCT1, "BE_OPEX_PCT"),
            ("Additional vacancy (pp of GPR) that drives the minimum DCR to 1.00x",
             f"=IF(INDEX({q(S_PF)}!D{gp_}:R{gp_},1,DCR_MIN_YEAR)>0,(INDEX({q(S_PF)}!D{n_}:R{n_},1,DCR_MIN_YEAR)-INDEX({q(S_PF)}!D{ds_}:R{ds_},1,DCR_MIN_YEAR))/(INDEX({q(S_PF)}!D{gp_}:R{gp_},1,DCR_MIN_YEAR)*(1-MGMT_FEE_PCT)),0)", NF_PCT1, "BE_VACANCY_PP"),
            ("Permanent loan at the DCR floor (max supportable at DCR_FLOOR_MIN on stabilized NOI)", "=IF(AND(DCR_FLOOR_MIN>0,DS_PER_DOLLAR>0),AVAILABLE_NOI/DCR_FLOOR_MIN/DS_PER_DOLLAR,0)", NF_USD, "LOAN_AT_FLOOR"),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"A{r}", lab)
            self.calc(ws, f"B{r}", f, fmt, name=nm)
            r += 1
        r += 1
        # ---------------- Engine block for grid 2
        self.section(ws, r, "ENGINE — GRID 2 (DCR by year at each OpEx × vacancy shock; MIN feeds the grid)", ncols=19); r += 1
        self.year_header(ws, r, "Year", 1, 15, with_y0=False); HY = r; r += 1
        for i in range(1, 6):
            for j in range(1, 6):
                self.label(ws, f"A{r}", f"OpEx step {i} × vacancy step {j}")
                for t in range(1, 16):
                    c = ycol(t)
                    noi_ = (f"(({q(S_PF)}!{c}{PF['nri']}+{q(S_PF)}!{c}{PF['oi']}-SENS_VAC_{j}*{q(S_PF)}!{c}{PF['gpr']})*(1-MGMT_FEE_PCT)"
                            f"-{q(S_PF)}!{c}{PF['opex_ex_mgmt']}*(1+SENS_OPEX_{i})-{q(S_PF)}!{c}{PF['reserves']})")
                    self.calc(ws, f"{c}{r}", f"=IF({q(S_PF)}!{c}{PF['hard_ds']}>0,{noi_}/{q(S_PF)}!{c}{PF['hard_ds']},0)", NF_X)
                self.calc(ws, f"B{r}", f"=MIN(D{r}:R{r})", NF_X, bold=True)
                grid_cell = f"{get_column_letter(2 + j)}{g2 + i - 1}"
                c = self.calc(ws, grid_cell, f"=B{r}", NF_X)
                if i == 2 and j == 2:
                    c.fill = FILL_BASE
                r += 1
        for i in range(1, 6):
            self.calc(ws, f"A{g2 + i - 1}", f"=SENS_OPEX_{i}", NF_PCT1, bold=True)
        self.label(ws, f"B{g2 - 1}", "OpEx delta ↓", bold=True)
        r += 1
        # ---------------- Engine block for grid 3
        self.section(ws, r, "ENGINE — GRID 3 (LP cash flow at each pricing × exit cap; IRR feeds the grid)", ncols=19); r += 1
        self.year_header(ws, r, "Year", 1, 15, with_y0=True); HY3 = r; r += 1
        for i in range(1, 6):
            for j in range(1, 6):
                self.label(ws, f"A{r}", f"Pricing step {i} × exit cap step {j} — LP cash flow (IRR input)")
                eq_ = f"(TEN_YEAR_CREDIT*(CREDIT_PRICING+SENS_PRICE_{i})-INVESTOR_ADJ+STATE_EQUITY)"
                for t in range(0, 16):
                    c = ycol(t)
                    self.calc(ws, f"{c}{r}", (f"={q(S_LPGP)}!{c}{LG['lp_contrib']}*IF(TOTAL_TC_EQUITY>0,{eq_}/TOTAL_TC_EQUITY,1)"
                                              f"+{q(S_LPGP)}!{c}{LG['lp_fed']}+{q(S_LPGP)}!{c}{LG['lp_state']}+{q(S_LPGP)}!{c}{LG['lp_dist']}"
                                              f"+IF({c}${HY3}=15,{get_column_letter(2 + j)}${exitrow},0)"), NF_USD)
                self.calc(ws, f"B{r}", f'=IFERROR(IRR(C{r}:R{r},0.05),"n/a")', NF_PCT, bold=True)
                grid_cell = f"{get_column_letter(2 + j)}{g3 + i - 1}"
                c = self.calc(ws, grid_cell, f"=B{r}", NF_PCT)
                if i == 3 and j == 3:
                    c.fill = FILL_BASE
                r += 1
        for i in range(1, 6):
            self.calc(ws, f"A{g3 + i - 1}", f"=CREDIT_PRICING+SENS_PRICE_{i}", NF_NUM4, bold=True)
        self.label(ws, f"B{g3 - 1}", "Pricing ↓", bold=True)
        self.register("SENS_DCR_BASE", ws.title, f"D{g2 + 1}")
        self.register("SENS_LPIRR_BASE", ws.title, f"E{g3 + 2}")
        ws.freeze_panes = "A4"

    # --------------------------------------------------------- 16_Scenarios
    def build_scenarios(self):
        ws = self.sheet(S_SCEN)
        self.title(ws, "16 · Scenarios — probability-weighted downside / base / upside with correlated deltas",
                   "Each scenario re-runs cost (overrun → basis → credit for 4% deals), pricing → equity, rate → perm loan (constrained mode), rent / OpEx "
                   "growth, vacancy and exit cap through the pro forma and the deferred-fee waterfall. Base deltas are zero, so base must reproduce 11 and 13.")
        self.widths(ws, {"A": 60, "B": 16, "C": 14, "D": 14, "E": 14, "F": 14})
        for t in range(1, 17):
            ws.column_dimensions[ycol(t)].width = 13
        R = self.rows[S_SCEN]
        PF = self.rows[S_PF]
        LG = self.rows[S_LPGP]
        OPS = self.rows[S_OPS]
        r = 4
        self.section(ws, r, "SCENARIO DEFINITIONS (02)", ncols=6); r += 1
        self.header_row(ws, r, ["Delta", "", "Downside", "Base", "Upside"]); r += 1
        tags = [("DOWN", "C"), ("BASE", "D"), ("UP", "E")]
        for lab, key, fmt in [("Probability", "P", NF_PCT1), ("Hard-cost overrun (% of hard + contingency)", "TDC", NF_PCT1), ("Credit pricing delta ($)", "PRICE", NF_NUM4),
                              ("Permanent rate delta (bps)", "RATE", NF_BPS), ("Rent growth delta", "RENTG", NF_PCT), ("OpEx growth delta", "OPEXG", NF_PCT),
                              ("Vacancy delta", "VAC", NF_PCT1), ("Exit cap delta (bps)", "EXITCAP", NF_BPS)]:
            self.label(ws, f"A{r}", lab)
            for tag, col in tags:
                self.link(ws, f"{col}{r}", f"=SC_{tag}_{key}", fmt)
            r += 1
        self.label(ws, f"A{r}", "Probabilities sum (must be 1)")
        self.calc(ws, f"C{r}", "=SC_DOWN_P+SC_BASE_P+SC_UP_P", NF_PCT1, name="P_SUM"); r += 1
        for tag, _c in tags:
            self.label(ws, f"A{r}", f"{tag.title()} narrative"); self.link(ws, f"C{r}", f"=SC_{tag}_NARR", NF_GEN); ws.merge_cells(f"C{r}:S{r}"); r += 1
        r += 1
        self.section(ws, r, "RESULTS", ncols=6); r += 1
        self.header_row(ws, r, ["Metric", "Expected (Σ p × x)", "Downside", "Base", "Upside"]); r += 1
        res_first = r
        result_keys = [("Total development cost", "TDC", NF_USD), ("Annual federal credit", "CREDIT", NF_USD), ("Total tax-credit equity", "EQUITY", NF_USD),
                       ("Permanent loan", "LOAN", NF_USD), ("Deferred developer fee", "DDF", NF_USD), ("Deferred fee as % of total fee", "DDF_PCT", NF_PCT1),
                       ("Deferred fee payoff year (99 = not by Year 15)", "PAYOFF", "0"), ("Year-1 DCR", "DCR_Y1", NF_X), ("Minimum DCR, Years 1-15", "DCR_MIN", NF_X),
                       ("LP IRR", "LP_IRR", NF_PCT)]
        res_rows = {}
        for lab, key, fmt in result_keys:
            self.label(ws, f"A{r}", lab, bold=key in ("DDF", "DCR_MIN", "LP_IRR"))
            res_rows[key] = r
            r += 1
        r += 1
        self.label(ws, f"A{r}", "Base-case check: |base DDF − 11 DDF| + |base min DCR − 13 min DCR| (must be 0)")
        self.calc(ws, f"C{r}", f"=ABS(D{res_rows['DDF']}-DEFERRED_DEV_FEE)+ABS(D{res_rows['DCR_MIN']}-DCR_MIN)", NF_NUM4, name="SCEN_BASE_CHECK"); r += 1
        self.label(ws, f"A{r}", "Downside floor — deferred fee within the total fee")
        self.calc(ws, f"C{r}", f'=IF(C{res_rows["DDF"]}<=DEV_FEE+TIE_TOL,"PASS","FAIL")', NF_GEN, name="SC_DOWN_DDF_STATUS"); r += 1
        self.label(ws, f"A{r}", "Downside floor — minimum DCR ≥ 1.00x")
        self.calc(ws, f"C{r}", f'=IF(C{res_rows["DCR_MIN"]}>=1,"PASS","WARN")', NF_GEN, name="SC_DOWN_DCR_STATUS"); r += 1
        self.label(ws, f"A{r}", "Downside floor — deferred fee repaid by the maximum payoff year")
        self.calc(ws, f"C{r}", f'=IF(C{res_rows["PAYOFF"]}<=DDF_MAX_PAYOFF_YEARS,"PASS","WARN")', NF_GEN, name="SC_DOWN_PAYOFF_STATUS"); r += 1
        self.label(ws, f"A{r}", "Deferred-fee dispersion (upside − downside)")
        self.calc(ws, f"C{r}", f"=E{res_rows['DDF']}-C{res_rows['DDF']}", NF_USD, name="SC_DDF_RANGE"); r += 1
        self.status_cf(ws, f"C{res_first}:C{r}")
        r += 1
        # ---------------- engines
        for tag, col in tags:
            self.section(ws, r, f"ENGINE — {tag.title()}", ncols=19); r += 1
            d = f"SC_{tag}"
            rows = [
                ("Stabilized NOI for sizing (vacancy shock applied)",
                 f"=({q(S_OPS)}!$C${OPS['gpr']}+{q(S_OPS)}!$C${OPS['vac_lihtc']}+{q(S_OPS)}!$C${OPS['vac_hap']}+{q(S_OPS)}!$C${OPS['vac_market']}-{d}_VAC*{q(S_OPS)}!$C${OPS['gpr']}+{q(S_OPS)}!$C${OPS['oi']})*(1-MGMT_FEE_PCT)-OPEX_EX_MGMT_STAB-RESERVES_Y1",
                 NF_USD, f"{d}_NOI_STAB"),
                ("Loan constant at the scenario rate", f"=IF(PERM_AMORT>0,-PMT((PERM_RATE+{d}_RATE/10000)/12,PERM_AMORT*12,1)*12,0)", NF_NUM4, f"{d}_CONST"),
                ("Permanent loan (constrained mode re-sizes; upstream holds)",
                 (f'=IF(PERM_SIZING_MODE="upstream",PERM_LOAN,MIN(IF({d}_CONST>0,({d}_NOI_STAB-SOFT_ANNUAL_PMT)/DCR_REQUIRED/{d}_CONST,0),'
                  f'IF(AND(LTV_MAX>0,PERM_VALUE_CAP>0),LTV_MAX*{d}_NOI_STAB/PERM_VALUE_CAP,IF({d}_CONST>0,({d}_NOI_STAB-SOFT_ANNUAL_PMT)/DCR_REQUIRED/{d}_CONST,0)),'
                  f'IF(PERM_LOAN_CAP>0,PERM_LOAN_CAP,IF({d}_CONST>0,({d}_NOI_STAB-SOFT_ANNUAL_PMT)/DCR_REQUIRED/{d}_CONST,0))))'), NF_USD, f"{d}_LOAN"),
                ("Total development cost with the overrun", f"=TDC_TOTAL+{d}_TDC*(HARD_COSTS+CONTINGENCY)", NF_USD, f"{d}_TDC_X"),
                ("Annual federal credit (4%: scales with basis; 9%: allocation is fixed)",
                 (f"=IF(IS_4PCT=1,MIN(IF(ELIGIBLE_BASIS>0,CREDIT_QB_TOTAL*(ELIGIBLE_BASIS+{d}_TDC*(HARD_COSTS+CONTINGENCY))/ELIGIBLE_BASIS,CREDIT_QB_TOTAL),"
                  f"IF(CREDIT_REQUESTED>0,CREDIT_REQUESTED,1E+15),IF(CREDIT_CAP_PROJECT>0,CREDIT_CAP_PROJECT,1E+15)),ANNUAL_CREDIT)"), NF_USD, f"{d}_CREDIT"),
                ("Total tax-credit equity at the scenario pricing",
                 (f"={d}_CREDIT*10*(CREDIT_PRICING+{d}_PRICE)-INVESTOR_ADJ+IF(STATE_CREDIT_ON=1,IF(STATE_CREDIT_ANNUAL_INPUT>0,STATE_CREDIT_ANNUAL_INPUT,"
                  f"{d}_CREDIT*STATE_CREDIT_RATIO)*STATE_CREDIT_YEARS*STATE_CREDIT_PRICING,0)"), NF_USD, f"{d}_EQUITY"),
                ("Deferred developer fee (derived)", f"={d}_TDC_X-{d}_LOAN-{d}_EQUITY-SOFT_LOAN-GRANTS-GP_EQUITY", NF_USD, f"{d}_DDF"),
            ]
            for lab, f, fmt, nm in rows:
                self.label(ws, f"A{r}", lab)
                self.calc(ws, f"B{r}", f, fmt, name=nm)
                r += 1
            self.year_header(ws, r, "Year", 1, 16, with_y0=True); HY = r; r += 1
            E = {}

            def srow(key, lab, fn, fmt=NF_USD, years=range(1, 16), total=False, y0=None):
                nonlocal r
                self.label(ws, f"A{r}", lab)
                if total:
                    self.calc(ws, f"B{r}", f"=SUM(D{r}:R{r})", fmt)
                if y0 is not None:
                    self.calc(ws, f"C{r}", y0, fmt)
                for t in years:
                    c = ycol(t)
                    self.calc(ws, f"{c}{r}", fn(t, c, ycol(t - 1)), fmt)
                E[key] = r
                r += 1

            yr = lambda c: f"({c}${HY}-1)"
            srow("gpr", "Gross potential rent (rent-growth delta)", lambda t, c, p: f"={q(S_PF)}!{c}{PF['gpr']}*(1+{d}_RENTG)^{yr(c)}", years=range(1, 17))
            srow("vac", "Vacancy & collection (vacancy delta)", lambda t, c, p: f"=IF({q(S_PF)}!{c}{PF['gpr']}>0,{q(S_PF)}!{c}{PF['vac']}*{c}{E['gpr']}/{q(S_PF)}!{c}{PF['gpr']},0)-{d}_VAC*{c}{E['gpr']}", years=range(1, 17))
            srow("egi", "Effective gross income", lambda t, c, p: f"={c}{E['gpr']}+{c}{E['vac']}+{q(S_PF)}!{c}{PF['oi']}", years=range(1, 17))
            srow("opex", "Operating expenses (OpEx-growth delta) incl. management fee", lambda t, c, p: f"={q(S_PF)}!{c}{PF['opex_ex_mgmt']}*(1+{d}_OPEXG)^{yr(c)}+MGMT_FEE_PCT*{c}{E['egi']}", years=range(1, 17))
            srow("noi", "NOI after reserves", lambda t, c, p: f"={c}{E['egi']}-{c}{E['opex']}-{q(S_PF)}!{c}{PF['reserves']}", years=range(1, 17))
            srow("ds", "Hard debt service (perm scaled by loan and constant; mandatory soft unchanged)",
                 lambda t, c, p: f"={q(S_PF)}!{c}{PF['perm_ds']}*IF(PERM_LOAN>0,{d}_LOAN/PERM_LOAN,0)*IF(DS_PER_DOLLAR>0,{d}_CONST/DS_PER_DOLLAR,1)+{q(S_PF)}!{c}{PF['soft_ds']}")
            srow("dcr", "DCR — all hard debt", lambda t, c, p: f"=IF({c}{E['ds']}>0,{c}{E['noi']}/{c}{E['ds']},0)", NF_X)
            srow("avail0", "Cash available for the waterfall", lambda t, c, p: f"=MAX(0,{c}{E['noi']}-{c}{E['ds']})")
            srow("fees", "LP + GP fees paid", lambda t, c, p: f"=MIN({c}{E['avail0']},{q(S_PF)}!{c}{PF['lp_fee_due']}+{q(S_PF)}!{c}{PF['gp_fee_due']})")
            srow("avail1", "Cash after fees", lambda t, c, p: f"={c}{E['avail0']}-{c}{E['fees']}")
            ddf_bop_row2 = r
            srow("ddf_bop", "Deferred fee — beginning", lambda t, c, p: f"=MAX(0,{d}_DDF)" if t == 1 else f"={p}{ddf_bop_row2 + 3}")
            srow("ddf_acc", "Deferred fee — after accrual", lambda t, c, p: f"={c}{E['ddf_bop']}*(1+DDF_RATE)")
            srow("ddf_paid", "Deferred fee — paid",
                 lambda t, c, p: (f"=IF(DDF_BEFORE_RR=1,MIN({c}{E['avail1']},{c}{E['ddf_acc']}),"
                                  f"MIN({c}{E['avail1']}-MIN(RR_LENDER_SPLIT*{c}{E['avail1']},{q(S_PF)}!{c}{PF['rr_acc_total']}),{c}{E['ddf_acc']}))"), total=True)
            srow("ddf_eop", "Deferred fee — ending", lambda t, c, p: f"={c}{E['ddf_acc']}-{c}{E['ddf_paid']}")
            srow("rr_paid", "Residual-receipts payments (capped at the base-case RR balances)",
                 lambda t, c, p: (f"=IF(DDF_BEFORE_RR=1,MIN(RR_LENDER_SPLIT*({c}{E['avail1']}-{c}{E['ddf_paid']}),{q(S_PF)}!{c}{PF['rr_acc_total']}),"
                                  f"MIN(RR_LENDER_SPLIT*{c}{E['avail1']},{q(S_PF)}!{c}{PF['rr_acc_total']}))"))
            srow("lp_dist", "LP cash distribution", lambda t, c, p: f"=LP_CASH_SHARE*({c}{E['avail1']}-{c}{E['ddf_paid']}-{c}{E['rr_paid']})")
            srow("paid_flag", "Deferred fee repaid flag", lambda t, c, p: f"=IF({c}{E['ddf_eop']}<=1,1,0)", "0")
            srow("lp_cf", "LP cash flow (IRR input)",
                 lambda t, c, p: (f"={q(S_LPGP)}!{c}{LG['lp_contrib']}*IF(TOTAL_TC_EQUITY>0,{d}_EQUITY/TOTAL_TC_EQUITY,1)"
                                  f"+{q(S_LPGP)}!{c}{LG['lp_fed']}*IF(ANNUAL_CREDIT>0,{d}_CREDIT/ANNUAL_CREDIT,1)"
                                  f"+{q(S_LPGP)}!{c}{LG['lp_state']}*IF(AND(STATE_CREDIT_ANNUAL_INPUT=0,ANNUAL_CREDIT>0),{d}_CREDIT/ANNUAL_CREDIT,1)"
                                  f"+{c}{E['lp_dist']}"
                                  f"+IF({c}${HY}=15,LP_EXIT_SHARE*MAX(0,IF(EXIT_SCENARIO=\"fmv\",IF(EXIT_CAP+{d}_EXITCAP/10000>0,S{E['noi']}/(EXIT_CAP+{d}_EXITCAP/10000),0)*(1-SELLING_COSTS_PCT),ROFR_PRICE)"
                                  f"-LOAN_BALANCE_Y15*IF(PERM_LOAN>0,{d}_LOAN/PERM_LOAN,0)-SOFT_BAL_Y15-R{E['ddf_eop']}),0)"),
                 y0=(f"={q(S_LPGP)}!C{LG['lp_contrib']}*IF(TOTAL_TC_EQUITY>0,{d}_EQUITY/TOTAL_TC_EQUITY,1)"))
            lp = E["lp_cf"]
            summ = [
                ("Year-1 DCR", f"=D{E['dcr']}", NF_X, f"{d}_DCR_Y1"),
                ("Minimum DCR, Years 1-15", f"=MIN(D{E['dcr']}:R{E['dcr']})", NF_X, f"{d}_DCR_MIN"),
                ("Deferred fee payoff year", f"=IF({d}_DDF<=0,0,IF(R{E['ddf_eop']}>1,99,16-SUM(D{E['paid_flag']}:R{E['paid_flag']})))", "0", f"{d}_PAYOFF"),
                ("Deferred fee as % of total fee", f"=IF(DEV_FEE>0,{d}_DDF/DEV_FEE,0)", NF_PCT1, f"{d}_DDF_PCT"),
                ("LP IRR", f'=IFERROR(IRR(C{lp}:R{lp},0.05),"n/a")', NF_PCT, f"{d}_LP_IRR"),
            ]
            for lab, f, fmt, nm in summ:
                self.label(ws, f"A{r}", lab, bold=True)
                self.calc(ws, f"B{r}", f, fmt, name=nm, out=True)
                r += 1
            r += 1
            # fill the results table column
            for key, nm in (("TDC", f"{d}_TDC_X"), ("CREDIT", f"{d}_CREDIT"), ("EQUITY", f"{d}_EQUITY"), ("LOAN", f"{d}_LOAN"), ("DDF", f"{d}_DDF"),
                            ("DDF_PCT", f"{d}_DDF_PCT"), ("PAYOFF", f"{d}_PAYOFF"), ("DCR_Y1", f"{d}_DCR_Y1"), ("DCR_MIN", f"{d}_DCR_MIN"), ("LP_IRR", f"{d}_LP_IRR")):
                fmt = dict(result_keys and [(k, f_) for _l, k, f_ in result_keys])[key]
                self.calc(ws, f"{col}{res_rows[key]}", f"={nm}", fmt)
        # expected values
        for key, nm in (("TDC", "SC_EXP_TDC"), ("CREDIT", "SC_EXP_CREDIT"), ("EQUITY", "SC_EXP_EQUITY"), ("LOAN", "SC_EXP_LOAN"), ("DDF", "SC_EXP_DDF"),
                        ("DDF_PCT", "SC_EXP_DDF_PCT"), ("DCR_Y1", "SC_EXP_DCR_Y1"), ("DCR_MIN", "SC_EXP_DCR_MIN")):
            rr = res_rows[key]
            fmt = dict([(k, f_) for _l, k, f_ in result_keys])[key]
            self.calc(ws, f"B{rr}", f"=SC_DOWN_P*C{rr}+SC_BASE_P*D{rr}+SC_UP_P*E{rr}", fmt, name=nm, out=key in ("DDF", "DCR_MIN"))
        rr = res_rows["LP_IRR"]
        self.calc(ws, f"B{rr}", f'=IF(AND(ISNUMBER(C{rr}),ISNUMBER(D{rr}),ISNUMBER(E{rr})),SC_DOWN_P*C{rr}+SC_BASE_P*D{rr}+SC_UP_P*E{rr},"n/a")', NF_PCT, name="SC_EXP_LP_IRR", out=True)
        self.label(ws, f"B{res_rows['PAYOFF']}", "—")
        ws.freeze_panes = "A4"

    # -------------------------------------------------------- 14_Compliance
    def build_compliance(self):
        ws = self.sheet(S_COMP)
        self.title(ws, "14 · Compliance & Feasibility Battery — PASS / WARN / FAIL → Go / Conditional / No-Go",
                   "A = §42 & program · B = feasibility · C = construction period · D = model integrity (never overridable) · E = upstream reconciliation · "
                   "F = structure & sourcing. Any FAIL → No-Go. Thresholds live on 02. INFO rows are not counted.")
        self.widths(ws, {"A": 6, "B": 62, "C": 16, "D": 16, "E": 10, "F": 34, "G": 60})
        self.header_row(ws, 4, ["#", "Test", "Group", "Value", "Status", "Threshold / basis", "Why it matters"])
        r = 5
        first = r
        T = [
            # id, group, test, value formula, fmt, status formula, threshold text, why
            ("A1", "§42 / program", "Developer fee within the funder cap", '=IF(DEV_FEE_CAP_BASIS="eligible_basis",IF(ELIGIBLE_BASIS+ACQ_BASIS>0,DEV_FEE/(ELIGIBLE_BASIS+ACQ_BASIS),0),IF(DEV_FEE_CAP_BASIS="tdc_ex_fee_land",IF(TDC_TOTAL-DEV_FEE-LAND_COST>0,DEV_FEE/(TDC_TOTAL-DEV_FEE-LAND_COST),0),IF(ELIGIBLE_BASIS+ACQ_BASIS-ELIGIBLE_DEV_FEE>0,DEV_FEE/(ELIGIBLE_BASIS+ACQ_BASIS-ELIGIBLE_DEV_FEE),0)))', NF_PCT1,
             '=IF(DEV_FEE<=0,"N/A",IF(D{r}<=DEV_FEE_CAP+0.0001,"PASS","FAIL"))', '="≤ "&TEXT(DEV_FEE_CAP,"0.0%")&" of "&DEV_FEE_CAP_BASIS', "Fee above the cap is disallowed from basis and from the budget at 8609 — the deferral grows by the excess."),
            ("A2", "§42 / program", "Profit + overhead + general conditions within the contractor-fee cap", "=IF(HARD_COSTS_BASE>0,POGC_AMOUNT/HARD_COSTS_BASE,0)", NF_PCT1,
             '=IF(POGC_AMOUNT<=0,"N/A",IF(D{r}<=POGC_CAP+0.0001,"PASS","FAIL"))', '="≤ "&TEXT(POGC_CAP,"0.0%")&" of hard cost base"', "Contractor fee above the QAP cap is excluded from eligible basis; identity-of-interest GCs face a lower cap."),
            ("A3", "§42 / program", "Applicable fraction is the lesser of unit and floor-space fractions", "=APPLICABLE_FRACTION", NF_PCT,
             '=IF(APPLICABLE_FRACTION<=MIN(UNIT_FRACTION,FLOOR_FRACTION)+0.000001,"PASS","FAIL")', "§42(c)(1)(B)", "Defaulting to the unit fraction overstates qualified basis whenever the low-income units are smaller than average."),
            ("A4", "§42 / program", "Unit vs floor-space fraction divergence", "=AF_DIVERGENCE", NF_PCT,
             '=IF(AF_DIVERGENCE<=0.05,"PASS","WARN")', "≤ 5 pp", "Large divergence means the mix of low-income units by size drives basis — confirm which units are designated."),
            ("A5", "§42 / program", "Basis boost claimed only with a documented QCT / DDA / state designation", "=BOOST_MULT", NF_NUM2,
             '=IF(BOOST_MULT<=1,"N/A",IF(QCT_DDA=1,"PASS","FAIL"))', "§42(d)(5)(B)", "A 130% boost without designation is a 23% overstatement of credit and equity — the deal unravels at 8609."),
            ("A6", "§42 / program", "Boost never applied to acquisition basis (structural)", "=QB_ACQ", NF_USD,
             '=IF(ABS(QB_ACQ-ACQ_BASIS*APPLICABLE_FRACTION)<=TIE_TOL,"PASS","FAIL")', "§42(d)(5)(B)", "Acquisition basis earns the 4% rate only and is never boosted."),
            ("A7", "§42 / program", "Threshold basis limit headroom", "=TBL_HEADROOM", NF_PCT1,
             "=TBL_STATUS", '="≤ "&TEXT(TBL_HEADROOM_CAP,"0.00")&" × TBL"', "State high-cost limits cap the basis the agency will recognize."),
            ("A8", "§42 / program", "Minimum set-aside election satisfied by the rent roll", "=SA_UNIT_PCT", NF_PCT1,
             "=SETASIDE_STATUS", "=SETASIDE_ELECT", "The election is irrevocable (Form 8609 line 10c); average-income adds the 10% increment and 60% average tests."),
            ("A9", "§42 / program", "Gross LIHTC rents within the maximum rent limits (03)", "=RENT_OVER_COUNT", "0",
             '=IF(MAX_RENT_TESTED=0,"N/A",IF(RENT_OVER_COUNT=0,"PASS","FAIL"))', "0 rows over", "Rents above the MTSP limit are non-compliant; underwrite to collectible rents below the ceiling."),
            ("A10", "§42 / program", "Tax-exempt bond test (4% deals)", "=BOND_TEST_PCT", NF_PCT,
             "=BOND_STATUS", '="≥ "&TEXT(BOND_CONTROL,"0.0%")&"; WARN < "&TEXT(BOND_CUSHION_WARN_PP,"0.0")&" pp cushion"', "Failing the test forfeits the 4% credits entirely; re-run whenever bond sizing or basis changes."),
            ("A11", "§42 / program", "§42(e) minimum rehabilitation per unit (acq/rehab)", "=ELIGIBLE_PER_UNIT", NF_USD,
             '=IF(IS_ACQ_REHAB=0,"N/A",IF(MIN_REHAB_PU<=0,"WARN",IF(ELIGIBLE_PER_UNIT>=MIN_REHAB_PU,"PASS","FAIL")))', '="≥ "&TEXT(MIN_REHAB_PU,"$#,##0")&" per unit"', "Rehab below the statutory / QAP floor disqualifies the rehabilitation credit."),
            ("A12", "§42 / program", "§42(e) rehabilitation ≥ % of acquisition basis", "=REHAB_PCT_OF_ACQ", NF_PCT1,
             '=IF(IS_ACQ_REHAB=0,"N/A",IF(REHAB_PCT_OF_ACQ>=MIN_REHAB_PCT,"PASS","FAIL"))', '="≥ "&TEXT(MIN_REHAB_PCT,"0%")&" of acquisition basis"', "The greater-of test: rehab expenditures must clear both the per-unit floor and the percentage floor."),
            ("A13", "§42 / program", "OBBBA status consistent with deal type and placed-in-service year", "=OBBBA_STATUS", NF_GEN,
             '=IF(IS_4PCT=0,IF(OBBBA_STATUS="n_a","PASS","WARN"),IF(OBBBA_STATUS="n_a","FAIL",IF(OR(AND(PIS_YEAR>=OBBBA_BOND_YEAR,OBBBA_STATUS="pre_obbba"),AND(PIS_YEAR<OBBBA_BOND_YEAR,OBBBA_STATUS="post_obbba")),"WARN","PASS")))', "Confirm the bond issuance date", "The 25% test applies only to bonds issued after the statutory date; the wrong threshold mis-sizes the bonds by half."),
            ("A14", "§42 / program", "Credit request within the qualified-basis ceiling", "=CREDIT_REQUESTED", NF_USD,
             '=IF(CREDIT_REQUESTED=0,"N/A",IF(CREDIT_REQUESTED<=CREDIT_QB_TOTAL+TIE_TOL,"PASS","WARN"))', "≤ qualified-basis credit", "A request above basis support is cut at 8609 — equity shrinks after the deal is capitalized."),
            ("A15", "§42 / program", "Credits limited to need — deal not over-sourced", "=DEFERRED_DEV_FEE", NF_USD,
             '=IF(DEFERRED_DEV_FEE<-TIE_TOL,"FAIL","PASS")', "Deferred fee ≥ 0", "A negative plug means sources exceed uses: the agency will reduce the allocation (§42(m)(2)) or a soft lender will pull back."),
            ("A16", "§42 / program", "First-year credit proration set (0-100%)", "=FIRST_YEAR_PRORATION", NF_PCT1,
             '=IF(AND(FIRST_YEAR_PRORATION>0,FIRST_YEAR_PRORATION<=1),"PASS","FAIL")', "§42(f)(2)", "The Year-1 credit is prorated by months in service; the remainder is claimed in Year 11 — pay-in timing depends on it."),
            ("A17", "§42 / program", "OBBBA 25% threshold earned — ≥5% of aggregate basis from post-2025 issuance", "=BOND_NEW_ISSUE_PCT", NF_PCT,
             '=IF(OR(IS_4PCT=0,OBBBA_STATUS<>"post_obbba"),"N/A",IF(BOND_NEW_ISSUE_PCT>=BOND_NEW_ISSUE_MIN-0.000001,"PASS","WARN"))',
             '="≥ "&TEXT(BOND_NEW_ISSUE_MIN,"0%")&" of aggregate basis"',
             "P.L. 119-21 transition rule: recycled pre-2026 volume cap alone does not earn the 25% test — below 5% new issuance, the controlling threshold above snaps to 50% automatically and the bond test (A10) is judged against it."),
            ("A18", "§42 / program", "Projected rents stay under the projected rent limits through Year 15", "=RENT_BREACH_YEAR", "0",
             '=IF(MAX_RENT_TESTED=0,"N/A",IF(RENT_BREACH_YEAR>15,"PASS","FAIL"))',
             '="rent growth "&TEXT(RENT_GROWTH,"0.0%")&" vs limit growth "&TEXT(G_RENT_LIMIT,"0.0%")',
             "Closed-form first-breach year per unit type (03 column W): modeled rent compounding above the published-limit trend is uncollectible revenue. Equal growth rates never breach by construction; set G_RENT_LIMIT below rent growth to stress this."),
            # ---- B
            ("B1", "Feasibility", "Year-1 DCR (as modeled, all hard debt)", "=DCR_Y1", NF_X,
             '=IF(DCR_Y1>=DCR_FLOOR_Y1,"PASS",IF(DCR_Y1>=1,"WARN","FAIL"))', '="≥ "&TEXT(DCR_FLOOR_Y1,"0.00")&"x; FAIL < 1.00x"', "Lease-up year coverage; below 1.00x the operating reserve funds the shortfall."),
            ("B2", "Feasibility", "Minimum DCR over Years 1-15", "=DCR_MIN", NF_X,
             '=IF(DCR_MIN>=DCR_FLOOR_MIN,"PASS",IF(DCR_MIN>=1,"WARN","FAIL"))', '="≥ "&TEXT(DCR_FLOOR_MIN,"0.00")&"x; FAIL < 1.00x"', "AMI-driven rents trending below expenses erode coverage over the compliance period."),
            ("B3", "Feasibility", "Sizing DCR at the selected loan ≥ required", "=DCR_SIZING", NF_X,
             '=IF(PERM_LOAN<=0,"N/A",IF(DCR_SIZING>=DCR_REQUIRED-0.005,"PASS","FAIL"))', '="≥ "&TEXT(DCR_REQUIRED,"0.00")&"x"', "The loan must clear the lender's test on stabilized NOI after mandatory soft debt service."),
            ("B4", "Feasibility", "Permanent loan within maximum supportable (upstream mode)", "=LOAN_HEADROOM", NF_USD,
             '=IF(PERM_LOAN<=MAX_LOAN+TIE_TOL,"PASS","WARN")', "Headroom ≥ 0", "An upstream loan above capacity will be cut at conversion, growing the gap."),
            ("B5", "Feasibility", "Deferred developer fee within the total fee", "=DEFERRED_DEV_FEE", NF_USD,
             '=IF(DEFERRED_DEV_FEE<=DEV_FEE+TIE_TOL,"PASS","FAIL")', "≤ total developer fee", "A deferral above the fee is an unfunded gap — the deal does not close without another source."),
            ("B6", "Feasibility", "Deferred fee share of the total fee", "=DDF_PCT_OF_FEE", NF_PCT1,
             '=IF(DDF_PCT_OF_FEE<=DDF_WARN_PCT,"PASS","WARN")', '="≤ "&TEXT(DDF_WARN_PCT,"0%")', "Heavy deferral stretches repayment and tests the investor's 'reasonably expected to be paid' standard."),
            ("B7", "Feasibility", "Deferred fee repaid from cash flow within the target", "=DDF_PAYOFF_YEAR", "0",
             '=IF(DEFERRED_DEV_FEE<=0,"N/A",IF(DDF_PAYOFF_YEAR<=DDF_TARGET_PAYOFF_YEARS,"PASS",IF(DDF_PAYOFF_YEAR<=DDF_MAX_PAYOFF_YEARS,"WARN","FAIL")))', '="≤ "&DDF_TARGET_PAYOFF_YEARS&" yrs; FAIL > "&DDF_MAX_PAYOFF_YEARS', "A fee that cannot be repaid within the compliance period risks exclusion from eligible basis."),
            ("B8", "Feasibility", "Expense ratio within the benchmark band", "=EXP_RATIO_STAB", NF_PCT1,
             '=IF(EXP_RATIO_IN_BAND=1,"PASS","WARN")', '=TEXT(EXP_RATIO_LO,"0%")&" – "&TEXT(EXP_RATIO_HI,"0%")', "Out-of-band ratios usually mean missing line items or mis-stated rents, not a genuinely efficient property."),
            ("B9", "Feasibility", "OpEx per unit within the benchmark band", "=OPEX_PER_UNIT", NF_USD,
             '=IF(OPEX_PU_IN_BAND=1,"PASS","WARN")', '=TEXT(OPEX_PU_LO,"$#,##0")&" – "&TEXT(OPEX_PU_HI,"$#,##0")', "Agency reviewers benchmark against portfolio actuals; understated OpEx inflates the loan and the gap surfaces at conversion."),
            ("B10", "Feasibility", "Replacement reserve at or above the minimum", "=REPL_RESERVE_PU", NF_USD,
             '=IF(REPL_RESERVE_PU>=REPL_RESERVE_MIN_PU,"PASS","WARN")', '="≥ "&TEXT(REPL_RESERVE_MIN_PU,"$#,##0")&" / unit / yr"', "Lenders and HFAs set reserve floors; NOI here is after reserves so a thin reserve flatters coverage."),
            ("B11", "Feasibility", "Operating reserve capitalized meets the requirement", "=RESERVE_COVERAGE", NF_X,
             '=IF(OPER_RESERVE_REQ<=0,"N/A",IF(RESERVE_COVERAGE>=1,"PASS","WARN"))', '=TEXT(OPER_RESERVE_MONTHS_REQ,"0.0")&" months of OpEx + DS"', "The operating reserve absorbs lease-up deficits and Year-1 coverage shortfalls."),
            ("B12", "Feasibility", "LP asset management fee paid in full every year", "=LP_FEE_SHORT_COUNT", "0",
             '=IF(LP_FEE_SHORT_COUNT=0,"PASS","WARN")', "0 years short", "Unpaid investor fees accrue and rank ahead of the deferred fee."),
            ("B13", "Feasibility", "No operating deficits after hard debt service", "=CUM_DEFICIT", NF_USD,
             '=IF(CUM_DEFICIT>=-TIE_TOL,"PASS","WARN")', "≥ 0", "Deficits are funded from the operating reserve; persistent deficits signal an over-leveraged stack."),
            ("B14", "Feasibility", "LP IRR meets the syndicator hurdle", "=LP_IRR", NF_PCT,
             "=LP_IRR_STATUS", '="≥ "&TEXT(LP_IRR_HURDLE,"0.0%")', "Below-hurdle yields re-price equity or push pay-in later — both grow the gap."),
            ("B15", "Feasibility", "LP equity multiple meets the hurdle", "=LP_EM", NF_X,
             '=IF(LP_EM_HURDLE<=0,"N/A",IF(LP_EM>=LP_EM_HURDLE,"PASS","WARN"))', '="≥ "&TEXT(LP_EM_HURDLE,"0.00")&"x"', "Credits delivered plus cash and exit should comfortably exceed capital contributed."),
            ("B16", "Feasibility", "Permanent loan matures after the 15-year compliance period", "=PERM_TERM", "0",
             '=IF(PERM_MATURES_IN_HOLD=1,"WARN","PASS")', "≥ 15 years", "A balloon inside the compliance period forces a refinance the model cannot size."),
            # ---- C
            ("C1", "Construction", "Construction interest computed on the drawn balance, below the full-commitment figure", "=CONSTR_INTEREST", NF_USD,
             '=IF(CONSTR_INTEREST<=FULL_COMMIT_INTEREST+TIE_TOL,"PASS","FAIL")', "< full-commitment interest", "Interest on the full commitment from day one is the classic pro forma error — it overstates basis and TDC."),
            ("C2", "Construction", "Peak construction balance within the commitment", "=PEAK_VS_COMMIT", NF_USD,
             '=IF(PEAK_VS_COMMIT<=TIE_TOL,"PASS","FAIL")', "≤ 0", "A commitment below the peak balance means the loan is under-sized before the first draw."),
            ("C3", "Construction", "Loan term covers construction plus lease-up to conversion", "=CONSTR_TERM_COVERAGE_MO", "0",
             '=IF(CONSTR_TERM_COVERAGE_MO>=0,"PASS","WARN")', "≥ 0 months of cushion", "Short terms force extensions at fee plus a higher rate exactly when the deal is least liquid."),
            ("C4", "Construction", "Conversion funding reconciles (payoff vs perm + remaining equity + remaining soft)", "=CONSTR_GAP_PCT", NF_PCT,
             '=IF(ABS(CONSTR_GAP_PCT)<=CONVERSION_GAP_TOL,"PASS","WARN")', '="|gap| ≤ "&TEXT(CONVERSION_GAP_TOL,"0.0%")&" of TDC"', "The take-out must retire the construction loan; a residual means a source is missing or mistimed."),
            ("C5", "Construction", "Equity bridge need at conversion", "=BRIDGE_NEED", NF_USD,
             '=IF(BRIDGE_NEED<=TIE_TOL,"PASS","WARN")', "0 (no bridge)", "Tranches paid after conversion must be bridged by the sponsor or an equity bridge loan at a cost not in the budget."),
            ("C6", "Construction", "Closing equity used in the draws vs the final closing tranche (acyclic convention)", "=PAYIN_EST_DIFF", NF_USD,
             '=IF(ABS(PAYIN_EST_DIFF)<=0.02*MAX(1,EQUITY_AT_CLOSING),"PASS","WARN")', "|diff| ≤ 2% of the tranche", "The draw schedule sizes closing equity on pre-interest basis; a large difference means interest is a big share of basis."),
            # ---- D
            ("D1", "Integrity", "Permanent sources equal uses", "=SU_CHECK", NF_USD, '=IF(ABS(SU_CHECK)<=TIE_TOL,"PASS","FAIL")', "= 0", "The deferred fee is derived as the plug; a residual means a formula was overwritten."),
            ("D2", "Integrity", "Construction-period sources equal uses", "=CONSTR_SU_CHECK", NF_USD, '=IF(ABS(CONSTR_SU_CHECK)<=TIE_TOL,"PASS","FAIL")', "= 0", "Every dollar of cash cost is funded by closing equity, soft sources or the construction loan."),
            ("D3", "Integrity", "Draw schedule fully draws the cash costs inside the grid", "=DRAW_CHECK", NF_USD, '=IF(ABS(DRAW_CHECK)<=TIE_TOL,"PASS","FAIL")', "= 0", "Construction months longer than the grid leave costs undrawn and interest understated."),
            ("D4", "Integrity", "Pro forma Year-1 NOI ties to 12_Operations", "=PF_TIE_CHECK", NF_USD, '=IF(ABS(PF_TIE_CHECK)<=TIE_TOL,"PASS","FAIL")', "= 0", "One NOI: the sizing tab and the 15-year engine must agree in Year 1."),
            ("D5", "Integrity", "Rent-roll units tie to the deal identity", "=UNIT_CHECK", "0", '=IF(UNIT_CHECK=0,"PASS","FAIL")', "= 0", "Applicable fraction and per-unit metrics depend on it."),
            ("D6", "Integrity", "Rent-roll LIHTC units tie to the deal identity", "=LIHTC_UNIT_CHECK", "0", '=IF(LIHTC_UNIT_CHECK=0,"PASS","FAIL")', "= 0", "The unit fraction is computed from the deal identity; the roll must agree."),
            ("D7", "Integrity", "Equity pay-in tranches sum to 100%", "=PAYIN_CHECK", NF_PCT, '=IF(ABS(PAYIN_CHECK)<=0.0001,"PASS","FAIL")', "= 0", "Under- or over-stated tranches distort the draw schedule and the LP IRR."),
            ("D8", "Integrity", "Scenario probabilities sum to 100%", "=P_SUM", NF_PCT1, '=IF(ABS(P_SUM-1)<=0.0001,"PASS","FAIL")', "= 100%", "Expected values are meaningless otherwise."),
            ("D9", "Integrity", "Base scenario reproduces the deferred fee and minimum DCR", "=SCEN_BASE_CHECK", NF_NUM4, '=IF(SCEN_BASE_CHECK<=0.001,"PASS","FAIL")', "= 0", "If the base engine disagrees with 11 and 13, the scenario engine is wrong, not the model."),
            ("D10", "Integrity", "Residual-receipts waterfall ties in every year", "=WF_CHECK", NF_USD, '=IF(ABS(WF_CHECK)<=TIE_TOL,"PASS","FAIL")', "= 0", "Payouts must equal cash available; a residual means a priority was double-counted."),
            ("D11", "Integrity", "Amortization schedule ties (principal + balloon = loan)", "=AM_CHECK", NF_USD, '=IF(ABS(AM_CHECK)<=TIE_TOL,"PASS","FAIL")', "= 0", "The Year-15 balance and the balloon feed the exit."),
            ("D12", "Integrity", "Credit chain sanity (credit ≤ ceiling; QB ≤ boosted + acquisition; basis ≤ TDC)", "=ANNUAL_CREDIT", NF_USD,
             '=IF(AND(ANNUAL_CREDIT<=CREDIT_QB_TOTAL+TIE_TOL,QUALIFIED_BASIS<=BOOSTED_ELIGIBLE+ACQ_BASIS+TIE_TOL,ELIGIBLE_BASIS+ACQ_BASIS<=TDC_TOTAL+TIE_TOL),"PASS","FAIL")', "Chain monotonic", "Basis can never exceed cost and credit can never exceed the qualified-basis ceiling."),
            # ---- E
            ("E1", "Upstream", "TDC vs front-door-lihtc-underwriting", "=TDC_TOTAL", NF_USD, '=IF(UP_FD_TDC=0,"N/A",IF(ABS(TDC_TOTAL-UP_FD_TDC)<=TOL_UPSTREAM_REL*UP_FD_TDC,"PASS","WARN"))', '="±"&TEXT(TOL_UPSTREAM_REL,"0%")', "Cost changes since the front-door pass move basis, credit and the gap."),
            ("E2", "Upstream", "Annual credit vs computing-lihtc-qualified-basis-and-credits", "=ANNUAL_CREDIT", NF_USD, '=IF(UP_CREDIT=0,"N/A",IF(ABS(ANNUAL_CREDIT-UP_CREDIT)<=TOL_UPSTREAM_REL*UP_CREDIT,"PASS","WARN"))', '="±"&TEXT(TOL_UPSTREAM_REL,"0%")', "A different credit means a different basis, fraction, boost or cap — find which."),
            ("E3", "Upstream", "Net federal equity vs sizing-lihtc-equity-and-credit-allocation", "=NET_EQUITY", NF_USD, '=IF(UP_NET_EQUITY=0,"N/A",IF(ABS(NET_EQUITY-UP_NET_EQUITY)<=TOL_UPSTREAM_REL*UP_NET_EQUITY,"PASS","WARN"))', '="±"&TEXT(TOL_UPSTREAM_REL,"0%")', "Pricing or adjustments changed between skills."),
            ("E4", "Upstream", "Permanent loan vs sizing-lihtc-permanent-debt", "=PERM_LOAN", NF_USD, '=IF(UP_PERM_LOAN=0,"N/A",IF(ABS(PERM_LOAN-UP_PERM_LOAN)<=TOL_UPSTREAM_REL*UP_PERM_LOAN,"PASS","WARN"))', '="±"&TEXT(TOL_UPSTREAM_REL,"0%")', "NOI, DCR, rate or the mandatory-soft toggle differ."),
            ("E5", "Upstream", "Year-1 NOI vs modeling-lihtc-15yr-cashflow-and-dscr", "=NOI_Y1_MODELED", NF_USD, '=IF(UP_NOI_Y1=0,"N/A",IF(ABS(NOI_Y1_MODELED-UP_NOI_Y1)<=TOL_UPSTREAM_REL*UP_NOI_Y1,"PASS","WARN"))', '="±"&TEXT(TOL_UPSTREAM_REL,"0%")', "Rent roll, vacancy or OpEx assumptions moved."),
            ("E6", "Upstream", "Minimum DCR vs modeling-lihtc-15yr-cashflow-and-dscr", "=DCR_MIN", NF_X, '=IF(UP_DCR_MIN=0,"N/A",IF(ABS(DCR_MIN-UP_DCR_MIN)<=TOL_UPSTREAM_DCR,"PASS","WARN"))', '="±"&TEXT(TOL_UPSTREAM_DCR,"0.00")&"x"', "Escalator or debt-service differences compound over 15 years."),
            ("E7", "Upstream", "LP IRR vs lihtc-return-analysis-15yr", "=LP_IRR", NF_PCT, '=IF(UP_LP_IRR=0,"N/A",IF(ISNUMBER(LP_IRR),IF(ABS(LP_IRR-UP_LP_IRR)<=TOL_UPSTREAM_IRR,"PASS","WARN"),"WARN"))', '="±"&TEXT(TOL_UPSTREAM_IRR,"0.0%")', "This model excludes tax-loss benefits; the returns skill may include them — a wide tolerance is deliberate."),
            ("E8", "Upstream", "Front-door verdict (information only)", "=UP_FD_VERDICT", NF_GEN, '=IF(UP_FD_VERDICT="","N/A","INFO")', "Compare with the verdict below", "A different verdict here should be explainable by the tests above."),
            ("E9", "Upstream", "TDC vs developer-deal-advantage-report", "=TDC_TOTAL", NF_USD,
             '=IF(UP_DDA_TDC=0,"N/A",IF(ABS(TDC_TOTAL-UP_DDA_TDC)<=TOL_UPSTREAM_REL*UP_DDA_TDC,"PASS","WARN"))', '="±"&TEXT(TOL_UPSTREAM_REL,"0%")',
             "Hand-off from the readiness diagnostic that screened this deal: its TDC estimate seeds this spec, and drift means the deal moved after the screen — read its verdict (UP_DDA_VERDICT on 02) beside this model's."),
            # ---- F
            ("F1", "Sourcing", "Assumption vintage age", "=VINTAGE_AGE_DAYS", "0", '=IF(VINTAGE_AGE_DAYS<=VINTAGE_MAX_DAYS,"PASS","WARN")', '="≤ "&VINTAGE_MAX_DAYS&" days"', "Stale assumptions are the most common reason a deal fails at closing."),
            ("F2", "Sourcing", "AMI / MTSP rent limits are current", "=AMI_AGE_DAYS", "0", '=IF(AMI_AGE_DAYS<=AMI_MAX_AGE_DAYS,"PASS","WARN")', '="≤ "&AMI_MAX_AGE_DAYS&" days"', "HUD publishes annually; old limits mis-state every LIHTC rent on the roll."),
            ("F3", "Sourcing", "Utility allowances are current", "=UA_AGE_DAYS", "0", '=IF(UA_AGE_DAYS<=UA_MAX_AGE_DAYS,"PASS","WARN")', '="≤ "&UA_MAX_AGE_DAYS&" days"', "Utility allowances move net rents dollar for dollar."),
            ("F4", "Sourcing", "Critical assumptions carry a source", "=UNSOURCED_CRITICAL", "0", '=IF(UNSOURCED_CRITICAL=0,"PASS","WARN")', "0 unsourced critical", "Pricing, rates, OpEx, caps and soft sources must each trace to a document."),
            ("F5", "Sourcing", "Analyst verdict override disclosed", "=VERDICT_OVERRIDE", NF_GEN, '=IF(VERDICT_OVERRIDE="","N/A","INFO")', "Reason on 02 / 18", "An override is legitimate only when justified in writing."),
        ]
        for tid, grp, test, val, fmt, status, thr, why in T:
            self.put(ws, f"A{r}", tid, font=F_BOLD)
            self.label(ws, f"B{r}", test)
            self.put(ws, f"C{r}", grp, font=F_ITAL)
            self.calc(ws, f"D{r}", val, fmt)
            self.calc(ws, f"E{r}", status.replace("{r}", str(r)), NF_GEN, bold=True)
            if isinstance(thr, str) and thr.startswith("="):
                self.calc(ws, f"F{r}", thr, NF_GEN)
            else:
                self.put(ws, f"F{r}", thr, font=F_ITAL)
            self.put(ws, f"G{r}", why, font=F_ITAL, align=Alignment(wrap_text=True))
            r += 1
        last = r - 1
        self.rows[S_COMP].update(first=first, last=last)
        self.status_cf(ws, f"E{first}:E{last}")
        ws.conditional_formatting.add(f"E{first}:E{last}", CellIsRule(operator="equal", formula=['"INFO"'], fill=FILL_SEC))
        r += 1
        self.section(ws, r, "SUMMARY", ncols=7); r += 1
        E = f"E{first}:E{last}"
        # integrity fails are rows whose id starts with D
        d_rows = [rr for rr, t in zip(range(first, last + 1), T) if t[0].startswith("D")]
        rows = [
            ("FAIL count", f'=COUNTIF({E},"FAIL")', "0", "FAIL_COUNT"),
            ("WARN count", f'=COUNTIF({E},"WARN")', "0", "WARN_COUNT"),
            ("PASS count", f'=COUNTIF({E},"PASS")', "0", "PASS_COUNT"),
            ("Tests not applicable", f'=COUNTIF({E},"N/A")', "0", "NA_COUNT"),
            ("Integrity FAILs (group D — never overridable)", f'=COUNTIF(E{d_rows[0]}:E{d_rows[-1]},"FAIL")', "0", "INTEGRITY_FAIL_COUNT"),
            ("Model verdict", '=IF(FAIL_COUNT>0,"No-Go",IF(WARN_COUNT>0,"Conditional","Go"))', NF_GEN, "MODEL_VERDICT"),
            ("Analyst override (02)", "=VERDICT_OVERRIDE", NF_GEN, None),
            ("VERDICT (override applies only when no integrity FAIL)", '=IF(AND(VERDICT_OVERRIDE<>"",INTEGRITY_FAIL_COUNT=0),VERDICT_OVERRIDE,MODEL_VERDICT)', NF_GEN, "VERDICT"),
            ("Override flag", '=IF(AND(VERDICT_OVERRIDE<>"",VERDICT_OVERRIDE<>MODEL_VERDICT),IF(INTEGRITY_FAIL_COUNT=0,"OVERRIDDEN — see reason on 02","OVERRIDE IGNORED — integrity FAIL"),"")', NF_GEN, "OVERRIDE_FLAG"),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"B{r}", lab, bold=nm in ("VERDICT", "MODEL_VERDICT"))
            c = self.calc(ws, f"D{r}", f, fmt, name=nm, out=nm == "VERDICT")
            if nm == "VERDICT":
                c.font = F_VERDICT
            r += 1
        vaddr = self.names["VERDICT"].split("!")[1].replace("$", "")
        ws.conditional_formatting.add(vaddr, CellIsRule(operator="equal", formula=['"Go"'], fill=FILL_GREEN))
        ws.conditional_formatting.add(vaddr, CellIsRule(operator="equal", formula=['"Conditional"'], fill=FILL_YELLOW))
        ws.conditional_formatting.add(vaddr, CellIsRule(operator="equal", formula=['"No-Go"'], fill=FILL_RED, font=Font(name=ARIAL, size=16, bold=True, color="C00000")))
        oaddr = self.names["OVERRIDE_FLAG"].split("!")[1].replace("$", "")
        ws.conditional_formatting.add(oaddr, FormulaRule(formula=[f'{oaddr}<>""'], font=F_FLAG, fill=FILL_RED))
        r += 1
        self.section(ws, r, "DISCLOSED SCOPE BOUNDARIES — what this battery tests once, approximates, or does not model", ncols=7); r += 1
        for lab, why in [
            ("Applicable fraction is a single scalar", "Computed once on 06 and held for all 15 years; §42(j) recapture from a mid-hold applicable-fraction decline is not simulated. Underwriting scope, not compliance monitoring."),
            ("Utility allowances do not escalate", "Net rent grows only because gross rent does — implicitly assuming UAs track the gross-rent limit. UAs rising faster than AMI-linked limits compress net rent in a way this model will not show."),
            ("Rent-ceiling projection is a trend assumption, not published limits", "A18 projects the Year-1 limits forward at G_RENT_LIMIT; actual MTSP limits are published annually and can move differently. Re-verify against published limits at each underwriting refresh."),
            ("No post-close compliance monitoring", "Tenant income certifications, recertification, VAWA, ongoing rent/limit tracking, and 8823 exposure are out of scope — this is an underwriting model, not a compliance-monitoring system."),
        ]:
            self.label(ws, f"B{r}", lab, bold=True)
            self.put(ws, f"D{r}", why, font=F_ITAL, align=Alignment(wrap_text=True))
            ws.merge_cells(f"D{r}:G{r}")
            r += 1
        ws.freeze_panes = "A5"

    # --------------------------------------------- 18_Assumptions_Vintage
    def build_assumptions(self):
        ws = self.sheet(S_ASSUM)
        self.title(ws, "18 · Assumption Vintage & Sourcing — what the model assumed, where it came from, how old it is",
                   "A model is only as defensible as its least-sourced input. Every keyed assumption is listed with its source string from 02; "
                   "critical UNSOURCED items WARN on 14 (F4).")
        self.widths(ws, {"A": 30, "B": 52, "C": 18, "D": 60, "E": 12, "F": 10, "G": 8})
        r = 4
        self.section(ws, r, "VINTAGE STAMP", ncols=7); r += 1
        rows = [
            ("Vintage label", "=VINTAGE_LABEL", NF_GEN, None),
            ("Vintage date", "=VINTAGE_DATE", NF_DATE, None),
            ("Build date", "=BUILD_DATE", NF_DATE, None),
            ("Vintage age (days)", "=BUILD_DATE-VINTAGE_DATE", "0", "VINTAGE_AGE_DAYS"),
            ("AMI / MTSP limits effective date", "=AMI_EFF_DATE", NF_DATE, None),
            ("AMI limits age (days)", "=BUILD_DATE-AMI_EFF_DATE", "0", "AMI_AGE_DAYS"),
            ("Utility allowance effective date", "=UA_EFF_DATE", NF_DATE, None),
            ("Utility allowance age (days)", "=BUILD_DATE-UA_EFF_DATE", "0", "UA_AGE_DAYS"),
            ("QAP year applied", "=QAP_YEAR", "0", None),
            ("Analyst", "=ANALYST", NF_GEN, None),
            ("Deal / sponsor", '=DEAL_NAME&" — "&SPONSOR', NF_GEN, None),
        ]
        for lab, f, fmt, nm in rows:
            self.label(ws, f"B{r}", lab)
            self.calc(ws, f"C{r}", f, fmt, name=nm)
            r += 1
        r += 1
        self.section(ws, r, "ASSUMPTION REGISTER (keyed inputs from 02 — value, source, status)", ncols=7); r += 1
        self.header_row(ws, r, ["Named range", "Assumption", "Value", "Source (02 col E)", "Status", "Critical", "Flag"]); r += 1
        rf = r
        for name, label, kind, key, critical, irow in self.registry:
            if not key:
                continue
            self.put(ws, f"A{r}", name, font=F_ITAL)
            self.label(ws, f"B{r}", label)
            fmt = {"usd": NF_USD, "pct": NF_PCT, "pct4": NF_PCT4, "x": NF_X, "int": NF_INT, "num": NF_NUM2, "num4": NF_NUM4, "bps": NF_BPS}.get(kind, NF_GEN)
            self.link(ws, f"C{r}", f"={q(S_IN)}!C{irow}", fmt)
            self.link(ws, f"D{r}", f"={q(S_IN)}!E{irow}", NF_GEN)
            self.calc(ws, f"E{r}", f'=IF(LEN(TRIM(D{r}))>0,"SOURCED","UNSOURCED")', NF_GEN)
            self.put(ws, f"F{r}", "critical" if critical else "", font=F_ITAL)
            self.calc(ws, f"G{r}", f'=IF(AND(F{r}="critical",E{r}="UNSOURCED"),1,0)', "0")
            r += 1
        rl = r - 1
        ws.conditional_formatting.add(f"E{rf}:E{rl}", CellIsRule(operator="equal", formula=['"UNSOURCED"'], fill=FILL_YELLOW))
        ws.conditional_formatting.add(f"E{rf}:E{rl}", CellIsRule(operator="equal", formula=['"SOURCED"'], fill=FILL_GREEN))
        r += 1
        self.label(ws, f"B{r}", "Unsourced assumptions (count)", bold=True); self.calc(ws, f"C{r}", f'=COUNTIF(E{rf}:E{rl},"UNSOURCED")', "0", name="UNSOURCED_COUNT", out=True); r += 1
        self.label(ws, f"B{r}", "Unsourced CRITICAL assumptions (count) — WARNs on 14", bold=True); self.calc(ws, f"C{r}", f"=SUM(G{rf}:G{rl})", "0", name="UNSOURCED_CRITICAL", out=True); r += 1
        r += 1
        self.section(ws, r, "AGGRESSIVE POSITIONS & ANALYST NOTES (from the deal spec)", ncols=7); r += 1
        notes = self.spec.get("notes") or ["(none recorded)"]
        for n in notes:
            self.inp(ws, f"B{r}", str(n), NF_GEN)
            ws.merge_cells(f"B{r}:G{r}")
            r += 1
        r += 1
        self.section(ws, r, "MODELING CONVENTIONS (read before relying on any number)", ncols=7); r += 1
        conv = [
            "NOI is after replacement reserves; debt is sized on STABILIZED NOI (12 col C); Year 1 as modeled (12 col B) carries the lease-up add-on and ties to 13.",
            "Available NOI for hard debt = NOI − mandatory-pay soft debt service; residual-receipts debt never reduces capacity (09).",
            "Applicable fraction is the LESSER of unit and floor-space fractions; the boost applies to NC / rehab basis only, never acquisition (05-06).",
            "Construction interest accrues on the DRAWN balance in a monthly S-curve schedule and is capitalized; costs are funded closing equity → soft / public → loan (08).",
            "Acyclic convention: the closing equity used in the draw schedule and the cash costs are sized on PRE-interest basis (07 / 08); the difference is disclosed on 14 (C6) and the conversion gap on 08.",
            "The deferred developer fee is DERIVED on 11 as TDC − all other sources; it is never an input. Repayment follows the residual-receipts waterfall on 13.",
            "LP IRR = pay-in tranches out; credits at face value, cash distributions and the exit share in. Tax-loss benefits are excluded, so it reads below a syndicator's after-tax IRR (17).",
            "Scenario engines scale permanent debt service by (loan ratio × constant ratio) and apply uniform rent / OpEx growth deltas; base deltas are zero so base reproduces 11 and 13 exactly (16, D9).",
            "Sensitivity grid 3 holds cash distributions at base when re-pricing equity — second-order for LIHTC (15).",
            "Soft-loan balances accrue simple annual interest at each source's rate; residual-receipts payments are allocated pro-rata by balance (13).",
            "State credits are modeled at face over the state credit period with their own pricing; certificated / one-year credits need specialist review (07).",
            "This workbook is a practitioner underwriting model, not a §42 opinion: eligible basis, the applicable fraction and the credit require CPA cost-certification and tax-counsel review before reliance.",
        ]
        for line in conv:
            self.label(ws, f"B{r}", line)
            ws.merge_cells(f"B{r}:G{r}")
            r += 1
        ws.freeze_panes = "A4"

    # --------------------------------------------------------- 19_8609_Notes
    def build_8609(self):
        ws = self.sheet(S_8609)
        self.title(ws, "19 · Form 8609 Preparation Notes — checklist of the model values the certification will rest on",
                   "Links only; not the form. The cost certification, the CPA's basis opinion and the agency's 8609 issuance control — the model "
                   "shows what the deal was underwritten to.")
        self.widths(ws, {"A": 60, "B": 20, "C": 60})
        self.header_row(ws, 4, ["Item", "Model value", "Status / note (blue = analyst entry)"])
        f8 = self.spec.get("form_8609") or {}
        r = 5
        rows = [
            ("Building identification number(s) (BIN)", None, f8.get("bin", "")),
            ("Placed-in-service year / month", '=PIS_YEAR&" / "&PIS_MONTH', f8.get("pis_note", "Confirm certificate of occupancy dates per building")),
            ("Deal type", "=DEAL_TYPE", ""),
            ("Eligible basis — NC / rehab (Part II line 7)", "=ELIGIBLE_BASIS", f8.get("eligible_basis_note", "Cost certification by an independent CPA")),
            ("Eligible basis — acquisition", "=ACQ_BASIS", f8.get("acq_basis_note", "")),
            ("Applicable fraction (line 8) — lesser of unit / floor-space", "=APPLICABLE_FRACTION", "=AF_METHOD"),
            ("Qualified basis", "=QUALIFIED_BASIS", ""),
            ("Applicable percentage — NC / rehab (line 2)", "=APPLICABLE_PCT", f8.get("applicable_pct_note", "Elect the month of the binding commitment or PIS; 9% / 4% floors")),
            ("Applicable percentage — acquisition", "=APPLICABLE_PCT_ACQ", ""),
            ("Basis boost claimed (line 3b)", "=BOOST_MULT", "=BOOST_STATUS"),
            ("Minimum set-aside election (line 10c) — irrevocable", "=SETASIDE_ELECT", "=SETASIDE_STATUS"),
            ("First-year credit proration (§42(f)(2))", "=FIRST_YEAR_PRORATION", f8.get("first_year_note", "Consider the election to begin the credit period in the year after PIS")),
            ("Annual federal credit (line 1b)", "=ANNUAL_CREDIT", "=CREDIT_BINDING"),
            ("10-year federal credit", "=TEN_YEAR_CREDIT", ""),
            ("Tax-exempt bond financed (line 6)", '=IF(IS_4PCT=1,"Yes","No")', '=IF(IS_4PCT=1,"Bond test "&TEXT(BOND_TEST_PCT,"0.0%")&" vs "&TEXT(BOND_CONTROL,"0.0%")&" — "&BOND_STATUS,"n/a")'),
            ("Carryover allocation / 10% test (9% deals)", '=IF(IS_4PCT=0,"Required","n/a")', f8.get("carryover_note", "")),
            ("Extended low-income housing commitment recorded", None, f8.get("euc_note", "")),
            ("Cost certification status", None, f8.get("cost_cert_note", "")),
            ("State credit (annual)", "=STATE_CREDIT_ANNUAL", f8.get("state_credit_note", "")),
            ("Deferred developer fee (must be reasonably expected to be paid)", "=DEFERRED_DEV_FEE", '="Payoff year "&DDF_PAYOFF_YEAR'),
        ]
        for lab, f, note in rows:
            self.label(ws, f"A{r}", lab)
            if f:
                self.calc(ws, f"B{r}", f, NF_USD if "basis" in lab.lower() or "credit" in lab.lower() or "fee" in lab.lower() else NF_GEN)
                if "fraction" in lab.lower() or "percentage" in lab.lower() or "proration" in lab.lower():
                    ws[f"B{r}"].number_format = NF_PCT4 if "percentage" in lab.lower() else NF_PCT
                if "boost" in lab.lower():
                    ws[f"B{r}"].number_format = NF_NUM2
            if isinstance(note, str) and note.startswith("="):
                self.calc(ws, f"C{r}", note, NF_GEN)
            else:
                self.inp(ws, f"C{r}", note, NF_GEN)
            r += 1
        ws.freeze_panes = "A5"

    # ----------------------------------------------------------- 01_Summary
    def build_summary(self):
        ws = self.sheet(S_SUM)
        self.widths(ws, {"A": 44, "B": 18, "C": 4, "D": 44, "E": 18})
        self.put(ws, "A1", '=DEAL_NAME&" — LIHTC Underwriting Model"', font=F_TITLE)
        self.put(ws, "A2", '="Sponsor: "&SPONSOR&" · "&DEAL_STATE&" · "&DEAL_TYPE&" · "&TOTAL_UNITS&" units ("&LIHTC_UNITS&" LIHTC) · PIS "&PIS_YEAR&" · vintage "&VINTAGE_LABEL&" · analyst "&ANALYST', font=F_ITAL)
        r = 4
        self.section(ws, r, "VERDICT", ncols=5); r += 1
        self.label(ws, f"A{r}", "Verdict (14)", bold=True)
        c = self.link(ws, f"B{r}", "=VERDICT", NF_GEN); c.font = F_VERDICT
        ws.conditional_formatting.add(f"B{r}", CellIsRule(operator="equal", formula=['"Go"'], fill=FILL_GREEN))
        ws.conditional_formatting.add(f"B{r}", CellIsRule(operator="equal", formula=['"Conditional"'], fill=FILL_YELLOW))
        ws.conditional_formatting.add(f"B{r}", CellIsRule(operator="equal", formula=['"No-Go"'], fill=FILL_RED, font=Font(name=ARIAL, size=16, bold=True, color="C00000")))
        self.label(ws, f"D{r}", "Funded position (11)", bold=True); self.link(ws, f"E{r}", "=FUNDED_POSITION", NF_GEN); r += 1
        self.label(ws, f"A{r}", "Model verdict / override flag"); self.link(ws, f"B{r}", '=MODEL_VERDICT&IF(OVERRIDE_FLAG<>""," · "&OVERRIDE_FLAG,"")', NF_GEN)
        ws.conditional_formatting.add(f"B{r}", FormulaRule(formula=['OVERRIDE_FLAG<>""'], font=F_FLAG, fill=FILL_RED))
        self.label(ws, f"D{r}", "FAIL / WARN / PASS"); self.link(ws, f"E{r}", '=FAIL_COUNT&" / "&WARN_COUNT&" / "&PASS_COUNT', NF_GEN); r += 1
        self.label(ws, f"A{r}", "Override reason (02)"); self.link(ws, f"B{r}", "=VERDICT_OVERRIDE_REASON", NF_GEN); r += 2

        def pair(rows_left, rows_right, title):
            nonlocal r
            self.section(ws, r, title, ncols=5); r += 1
            n = max(len(rows_left), len(rows_right))
            for i in range(n):
                if i < len(rows_left):
                    lab, f, fmt = rows_left[i]
                    self.label(ws, f"A{r}", lab); self.link(ws, f"B{r}", f, fmt)
                if i < len(rows_right):
                    lab, f, fmt = rows_right[i]
                    self.label(ws, f"D{r}", lab); self.link(ws, f"E{r}", f, fmt)
                r += 1
            r += 1

        pair([("Total development cost", "=TDC_TOTAL", NF_USD), ("TDC per unit", "=TDC_PER_UNIT", NF_USD), ("Hard cost per unit", "=HARD_PER_UNIT", NF_USD),
              ("Developer fee (total)", "=DEV_FEE", NF_USD), ("Eligible basis — NC / rehab", "=ELIGIBLE_BASIS", NF_USD), ("Eligible basis — acquisition", "=ACQ_BASIS", NF_USD),
              ("Boost multiplier", "=BOOST_MULT", NF_NUM2), ("Applicable fraction (method)", '=TEXT(APPLICABLE_FRACTION,"0.00%")&" ("&AF_METHOD&")"', NF_GEN),
              ("Qualified basis", "=QUALIFIED_BASIS", NF_USD)],
             [("Annual federal credit (binding)", '=TEXT(ANNUAL_CREDIT,"$#,##0")&" ("&CREDIT_BINDING&")"', NF_GEN), ("10-year federal credit", "=TEN_YEAR_CREDIT", NF_USD),
              ("Credit pricing", "=CREDIT_PRICING", NF_NUM4), ("Net federal equity", "=NET_EQUITY", NF_USD), ("State credit equity", "=STATE_EQUITY", NF_USD),
              ("Total tax-credit equity", "=TOTAL_TC_EQUITY", NF_USD), ("Equity per LIHTC unit", "=EQUITY_PER_UNIT", NF_USD),
              ("Bond test (4%)", '=IF(IS_4PCT=1,TEXT(BOND_TEST_PCT,"0.0%")&" vs "&TEXT(BOND_CONTROL,"0.0%")&" — "&BOND_STATUS,"n/a")', NF_GEN),
              ("Set-aside election", '=SETASIDE_ELECT&" — "&SETASIDE_STATUS', NF_GEN)], "§42 CHAIN — BASIS → CREDIT → EQUITY")
        pair([("Permanent first mortgage (binding)", '=TEXT(PERM_LOAN,"$#,##0")&" ("&BINDING_CONSTRAINT&"; "&PERM_SIZING_MODE&")"', NF_GEN), ("Tax-credit equity", "=TOTAL_TC_EQUITY", NF_USD),
              ("Soft / public loans", "=SOFT_LOAN", NF_USD), ("Grants", "=GRANTS", NF_USD), ("GP equity", "=GP_EQUITY", NF_USD),
              ("Deferred developer fee (plug)", "=DEFERRED_DEV_FEE", NF_USD), ("Deferred fee as % of fee", "=DDF_PCT_OF_FEE", NF_PCT1), ("Sources − uses", "=SU_CHECK", NF_USD)],
             [("Hard debt % of TDC", "=HARD_DEBT_PCT", NF_PCT1), ("Equity % of TDC", "=EQUITY_SHARE_TDC", NF_PCT1), ("Soft % of TDC", "=SOFT_SHARE_TDC", NF_PCT1),
              ("Stabilized NOI (after reserves)", "=NOI", NF_USD), ("Year-1 NOI as modeled", "=NOI_Y1_MODELED", NF_USD), ("Expense ratio", "=EXP_RATIO_STAB", NF_PCT1),
              ("OpEx per unit", "=OPEX_PER_UNIT", NF_USD), ("Yield on cost", "=YOC", NF_PCT)], "SOURCES & USES · OPERATIONS")
        pair([("Sizing DCR / required", '=TEXT(DCR_SIZING,"0.00")&"x / "&TEXT(DCR_REQUIRED,"0.00")&"x"', NF_GEN), ("Year-1 DCR (as modeled)", "=DCR_Y1", NF_X),
              ("Minimum DCR (year)", '=TEXT(DCR_MIN,"0.00")&"x (Y"&DCR_MIN_YEAR&")"', NF_GEN), ("Annual debt service (sizing)", "=ANNUAL_DS", NF_USD),
              ("Mandatory soft debt service", "=SOFT_ANNUAL_PMT", NF_USD), ("Debt yield", "=DEBT_YIELD", NF_PCT), ("Year-15 loan balance", "=LOAN_BALANCE_Y15", NF_USD)],
             [("Construction interest (capitalized)", "=CONSTR_INTEREST", NF_USD), ("Peak construction balance / commitment", '=TEXT(PEAK_CONSTR_BALANCE,"$#,##0")&" / "&TEXT(CONSTR_LOAN,"$#,##0")', NF_GEN),
              ("Effective draw factor", "=EFFECTIVE_DRAW_FACTOR", NF_PCT1), ("Closing equity used in draws", "=EQUITY_USED_CLOSING", NF_USD),
              ("Conversion gap (% of TDC)", '=TEXT(CONSTR_GAP,"$#,##0")&" ("&TEXT(CONSTR_GAP_PCT,"0.00%")&")"', NF_GEN), ("Equity bridge need", "=BRIDGE_NEED", NF_USD),
              ("Term coverage (months)", "=CONSTR_TERM_COVERAGE_MO", "0")], "DEBT · CONSTRUCTION PERIOD")
        pair([("Deferred fee payoff year", "=DDF_PAYOFF_YEAR", "0"), ("Deferred fee unpaid at Year 15", "=DDF_UNPAID_Y15", NF_USD), ("Cash developer fee", "=CASH_DEV_FEE", NF_USD),
              ("Developer total cash (15 yrs)", "=DEV_TOTAL_CASH", NF_USD), ("Fee recovery", "=FEE_RECOVERY", NF_PCT1), ("Developer IRR", "=DEV_IRR", NF_PCT)],
             [("LP IRR (credits at face) / hurdle", '=IF(ISNUMBER(LP_IRR),TEXT(LP_IRR,"0.00%"),"n/a")&" / "&TEXT(LP_IRR_HURDLE,"0.0%")&" — "&LP_IRR_STATUS', NF_GEN),
              ("LP equity multiple", "=LP_EM", NF_X), ("Credit coverage", "=CREDIT_COVERAGE", NF_X), ("Net exit proceeds (Y15)", "=NET_EXIT_PROCEEDS", NF_USD),
              ("LP exit share", "=LP_EXIT", NF_USD), ("Exit value / unit", "=EXIT_VALUE_PER_UNIT", NF_USD)], "PARTNER ECONOMICS")
        pair([("Downside deferred fee (status)", '=TEXT(SC_DOWN_DDF,"$#,##0")&" — "&SC_DOWN_DDF_STATUS', NF_GEN), ("Downside minimum DCR (status)", '=TEXT(SC_DOWN_DCR_MIN,"0.00")&"x — "&SC_DOWN_DCR_STATUS', NF_GEN),
              ("Downside payoff year (status)", '=SC_DOWN_PAYOFF&" — "&SC_DOWN_PAYOFF_STATUS', NF_GEN), ("Expected deferred fee", "=SC_EXP_DDF", NF_USD),
              ("Expected minimum DCR", "=SC_EXP_DCR_MIN", NF_X), ("Expected LP IRR", "=SC_EXP_LP_IRR", NF_PCT)],
             [("Pricing at which no fee is deferred", "=BE_PRICING_NO_DEFERRAL", NF_NUM4), ("Pricing cushion before deferral exceeds the fee", "=PRICING_CUSHION", NF_NUM4),
              ("OpEx increase to a 1.00x minimum DCR", "=BE_OPEX_PCT", NF_PCT1), ("Vacancy increase to a 1.00x minimum DCR", "=BE_VACANCY_PP", NF_PCT1),
              ("Overrun absorbable by deferral", "=OVERRUN_CAPACITY", NF_USD), ("Unsourced critical assumptions", "=UNSOURCED_CRITICAL", "0")], "RISK · SCENARIOS · BREAKEVENS")
        self.section(ws, r, "UPSTREAM RECONCILIATION (14, group E)", ncols=5); r += 1
        CF = self.rows[S_COMP]
        comp = self.ws[S_COMP]
        for rr in range(CF["first"], CF["last"] + 1):
            if str(comp[f"A{rr}"].value).startswith("E"):
                self.label(ws, f"A{r}", comp[f"B{rr}"].value)
                self.link(ws, f"B{r}", f"={q(S_COMP)}!E{rr}", NF_GEN)
                self.label(ws, f"D{r}", "Value"); self.link(ws, f"E{r}", f"={q(S_COMP)}!D{rr}", comp[f"D{rr}"].number_format)
                r += 1
        self.status_cf(ws, f"B5:B{r}")
        r += 1
        self.section(ws, r, "NAVIGATION", ncols=5); r += 1
        nav = [("02_Inputs", "every assumption, named"), ("03_Unit_Mix", "rent roll by stream, set-aside metrics"), ("04_TDC_Budget", "classified costs; interest links to 08"),
               ("05-07", "eligible basis → qualified basis → credit, equity, pay-in"), ("08_Construction", "monthly S-curve draws and capitalized interest"),
               ("09-11", "debt sizing chain → amortization → sources & uses (deferred fee is the plug)"), ("12-13", "operations and the 15-year pro forma with the residual-receipts waterfall"),
               ("14_Compliance", "the test battery behind the verdict"), ("15-16", "sensitivity grids and probability-weighted scenarios"),
               ("17_LP_GP_Economics", "exit, LP cash flow, developer cash flow"), ("18-19", "assumption vintage and sourcing; Form 8609 preparation notes")]
        for tab, desc in nav:
            self.label(ws, f"A{r}", tab, bold=True); self.label(ws, f"B{r}", desc, italic=True); r += 1
        ws.freeze_panes = "A4"

    # -------------------------------------------------------------- finish
    def finalize(self):
        for name, ref_ in self.names.items():
            dn = DefinedName(name, attr_text=ref_)
            try:
                self.wb.defined_names[name] = dn
            except TypeError:
                self.wb.defined_names.append(dn)
        order = {n: i for i, n in enumerate(TAB_ORDER)}
        self.wb._sheets.sort(key=lambda s: order.get(s.title, 99))
        colors = {S_SUM: "1F3864", S_IN: "0070C0", S_UM: "0070C0", S_TDC: "0070C0", S_COMP: "C00000", S_SENS: "7030A0", S_SCEN: "7030A0",
                  S_LPGP: "7030A0", S_ASSUM: "808080", S_8609: "808080", S_CON: "00B050"}
        for s in self.wb.worksheets:
            s.sheet_properties.tabColor = colors.get(s.title, "008000")
        self.wb.active = 0

    def build(self):
        self.build_inputs()
        self.build_unit_mix()
        self.build_budget()
        self.build_eligible_basis()
        self.build_qualified_basis()
        self.build_credit()
        self.build_operations()
        self.build_debt_sizing()
        self.build_amortization()
        self.build_construction()
        self.build_sources_uses()
        self.build_proforma()
        self.build_lp_gp()
        self.build_sensitivity()
        self.build_scenarios()
        self.build_compliance()
        self.build_assumptions()
        self.build_8609()
        self.build_summary()
        self.finalize()
        return self.wb


# ---------------------------------------------------------------------------
# Spec validation
# ---------------------------------------------------------------------------
def validate_spec(spec):
    errors, warnings = [], []
    d = spec.get("deal") or {}
    for field in ('assumption_vintage.date', 'assumption_vintage.ami_effective_date',
                  'assumption_vintage.ua_effective_date', 'deal.build_date'):
        try:
            parse_date(get(spec, field))
        except ValueError:
            errors.append(f'{field} requires a valid YYYY-MM-DD date from 1900 onward')
    for field in ('assumption_vintage.qap_year', 'deal.pis_year'):
        year = get(spec, field)
        if not isinstance(year, int) or not 1900 <= year <= 9999:
            errors.append(f'{field} requires a four-digit year from 1900 onward')
    if d.get("deal_type") not in DEAL_TYPES:
        errors.append(f"deal.deal_type must be one of {DEAL_TYPES}")
    if int(d.get("total_units", 0) or 0) <= 0:
        errors.append("deal.total_units must be > 0")
    mix = spec.get("unit_mix") or []
    if not mix:
        errors.append("unit_mix must have at least one row")
    if len(mix) > 20:
        errors.append("unit_mix supports up to 20 rows")
    if sum(int(u.get("units", 0) or 0) for u in mix) != int(d.get("total_units", 0) or 0):
        warnings.append("unit_mix units do not sum to deal.total_units — UNIT_CHECK will FAIL (D5)")
    for u in mix:
        if u.get("rent_basis") and u["rent_basis"] not in RENT_BASES:
            errors.append(f"unit_mix.rent_basis must be one of {RENT_BASES}: {u}")
    budget = spec.get("budget") or []
    if not budget:
        errors.append("budget must have at least one line")
    if not any((b.get("category") == "developer_fee") for b in budget):
        warnings.append("no budget line with category developer_fee — the deferred-fee tests will read DEV_FEE = 0")
    if any((b.get("category") in (None, "")) for b in budget):
        warnings.append("budget lines without a category are treated as 'other'")
    con = spec.get("construction") or {}
    if int(con.get("term_months", 24) or 24) > 60 or int(con.get("construction_months", 18) or 18) > 60:
        errors.append("construction.term_months and construction_months must be ≤ 60 (monthly grid limit)")
    if int(con.get("construction_months", 18) or 18) > int(con.get("term_months", 24) or 24):
        warnings.append("construction_months exceeds term_months — draws after conversion are unfunded (D3 will FAIL)")
    pm = (spec.get("debt") or {}).get("perm") or {}
    if pm.get("sizing_mode", "constrained") == "upstream" and not pm.get("loan_amount"):
        errors.append("debt.perm.loan_amount is required when sizing_mode = upstream")
    if pm.get("sizing_mode", "constrained") not in ("constrained", "upstream"):
        errors.append("debt.perm.sizing_mode must be constrained or upstream")
    soft = (spec.get("debt") or {}).get("soft_sources") or []
    if len(soft) > 4:
        errors.append("debt.soft_sources supports up to 4 sources (aggregate the rest)")
    for s in soft:
        if s.get("mandatory") and not s.get("annual_payment"):
            warnings.append(f"soft source '{s.get('name')}' is mandatory-pay with no annual_payment — it will not reduce debt capacity")
    tr = (spec.get("credit") or {}).get("pay_in_tranches")
    if tr:
        if len(tr) > 4:
            errors.append("credit.pay_in_tranches supports up to 4 tranches")
        if abs(sum(float(t.get("pct", 0) or 0) for t in tr) - 1.0) > 1e-6:
            errors.append("credit.pay_in_tranches pct must sum to 1.0")
        for t in tr:
            if t.get("phase") and t["phase"] not in PAYIN_PHASES:
                errors.append(f"pay_in_tranches.phase must be one of {PAYIN_PHASES}")
        if not any(t.get("phase") == "closing" for t in tr):
            warnings.append("no closing-phase tranche — the draw schedule will fund entirely from soft sources and the construction loan")
    sc = spec.get("scenarios") or {}
    probs = [float((sc.get(k) or {}).get("probability", SCENARIO_DEFAULTS[k]["probability"])) for k in ("downside", "base", "upside")]
    if abs(sum(probs) - 1.0) > 1e-6:
        errors.append(f"scenario probabilities must sum to 1.0 (got {sum(probs):.3f})")
    dt = d.get("deal_type", "")
    if str(dt).startswith("4"):
        if d.get("obbba_status", "post_obbba") == "n_a":
            errors.append("4% deals need deal.obbba_status = pre_obbba or post_obbba")
        if not (get(spec, "bond.proceeds") or (spec.get("debt") or {}).get("bond_proceeds")):
            warnings.append("4% deal with no bond.proceeds — the bond test will FAIL until bond sizing is supplied")
    sens = {**SENS_DEFAULTS, **(spec.get("sensitivity") or {})}
    for k, mid in (("pricing_steps", 2), ("perm_rate_steps_bps", 2), ("opex_delta_steps", 1), ("vacancy_delta_steps", 1), ("exit_cap_steps_bps", 2)):
        v = sens[k]
        if len(v) != 5:
            errors.append(f"sensitivity.{k} must have exactly 5 steps")
        elif abs(float(v[mid])) > 1e-9:
            warnings.append(f"sensitivity.{k}: the base (zero) step is expected at index {mid} so the gold base cell is correct")
    return errors, warnings


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the LIHTC Excel model from a deal-spec JSON.")
    ap.add_argument("spec")
    ap.add_argument("--out", help="output .xlsx path (default: <DealName>_LIHTC_Model_<YYYYMMDD>.xlsx in cwd)")
    ap.add_argument("--force", action="store_true", help="build even if validation reports errors")
    a = ap.parse_args(argv)
    with open(a.spec) as fh:
        spec = json.load(fh)
    errors, warnings = validate_spec(spec)
    for w in warnings:
        print(f"WARN  {w}", file=sys.stderr)
    if errors and not a.force:
        for e in errors:
            print(f"ERROR {e}", file=sys.stderr)
        print(json.dumps({"ok": False, "errors": errors, "warnings": warnings}))
        return 2
    b = ModelBuilder(spec)
    wb = b.build()
    out = a.out
    if not out:
        nm = "".join(ch if ch.isalnum() else "_" for ch in (spec.get("deal", {}).get("deal_name") or "Deal")).strip("_")
        out = f"{nm}_LIHTC_Model_{_dt.date.today():%Y%m%d}.xlsx"
    wb.save(out)
    print(json.dumps({"ok": True, "output": out, "tabs": len(wb.worksheets), "named_ranges": len(b.names), "months_in_grid": b.n_months,
                      "warnings": warnings, "errors_overridden": errors,
                      "next": ["python /mnt/skills/public/xlsx/scripts/recalc.py " + out,
                               "python verify_lihtc_model.py " + out + " --spec " + a.spec + " --no-recalc"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
