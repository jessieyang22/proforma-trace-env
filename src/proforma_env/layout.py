"""Cell-by-cell spec of the pro forma workbook.

cells() returns an ordered dict {"Sheet!A1": value}, where value is a number,
a label string, or an Excel formula string starting with "=".
The structure (Assumptions, 5-year Pro Forma, Debt Schedule, Waterfall,
Returns) follows a common small-bay industrial value-add layout.
"""
from collections import OrderedDict

from .assumptions import INPUTS

SHEETS = ["Assumptions", "Pro Forma", "Debt Schedule", "Waterfall", "Returns"]
FUND = "Sample Industrial Fund"
YCOLS = "DEFGH"          # Pro Forma years 1-5
DCOLS = "CDEFG"          # Debt Schedule years 1-5
A = "Assumptions!$C$"    # absolute ref prefix into the Assumptions sheet

# Where the headline metrics live (used by tasks and the cross-check)
METRIC_CELLS = {
    "levered_irr": "Returns!C14",
    "equity_multiple": "Returns!C15",
    "y1_dscr": "Returns!C17",
    "exit_value": "Returns!C18",
    "lp_irr": "Returns!C27",
    "lp_multiple": "Returns!C28",
}
METRIC_LABELS = {
    "levered_irr": "levered project IRR (before promote)",
    "equity_multiple": "project equity multiple (before promote)",
    "y1_dscr": "Year 1 DSCR",
    "exit_value": "exit value (gross sale price)",
    "lp_irr": "LP net IRR (after promote)",
    "lp_multiple": "LP net equity multiple (after promote)",
}
# Inputs a what-if task may change
WHATIF_INPUTS = {"ltv": "Assumptions!C29", "exit_cap": "Assumptions!C50"}

FORMATS = {}   # "Sheet!A1" -> number format


def _put(c, sheet, addr, v, fmt=None):
    key = "%s!%s" % (sheet, addr)
    c[key] = v
    if fmt:
        FORMATS[key] = fmt


def cells(a):
    c = OrderedDict()
    s = "Assumptions"
    _put(c, s, "B2", FUND + " - Deal Assumptions")
    for r, t in [(4, "PROPERTY"), (14, "INCOME AND LEASING"), (22, "OPERATING EXPENSES"),
                 (28, "FINANCING"), (36, "SPONSOR FEES AND WATERFALL"), (49, "EXIT")]:
        _put(c, s, "B%d" % r, t)
    for name, (row, label, fmt) in INPUTS.items():
        _put(c, s, "B%d" % row, label)
        _put(c, s, "C%d" % row, a[name], fmt)
        _put(c, s, "D%d" % row, "input")
    calc = {
        8: ("Purchase price ($)", "=C5*C7"),
        10: ("Closing costs ($)", "=C8*C9"),
        12: ("Total capitalization ($)", "=C8+C10+C11"),
        30: ("Loan amount ($)", "=C8*C29"),
        33: ("Hold period (years)", 5),
        34: ("Equity required ($)", "=C12+C38+C40-C30"),
        38: ("Acquisition fee ($)", "=C8*C37"),
        40: ("Construction management fee ($)", "=C11*C39"),
        42: ("Asset management fee ($/yr)", "=C34*C41"),
    }
    for row, (label, f) in calc.items():
        _put(c, s, "B%d" % row, label)
        _put(c, s, "C%d" % row, f, "#,##0")
        _put(c, s, "D%d" % row, "calculated" if isinstance(f, str) else "fixed")

    # ---------------- Pro Forma ----------------
    s = "Pro Forma"
    _put(c, s, "B2", FUND + " - 5-Year Pro Forma")
    _put(c, s, "B4", "Line item")
    _put(c, s, "C4", "Year 0")
    for i, col in enumerate(YCOLS):
        _put(c, s, "%s4" % col, "Year %d" % (i + 1))
    _put(c, s, "I4", "Total")
    labels = {
        6: "SOURCES AND USES (YEAR 0)", 7: "Purchase price ($)", 8: "Closing costs ($)",
        9: "Value-add capex ($)", 10: "Acquisition fee ($)", 11: "Construction management fee ($)",
        12: "Total uses ($)", 13: "Loan proceeds ($)", 14: "Equity required ($)",
        16: "INCOME", 17: "Occupancy", 18: "Average NNN rent ($/SF/yr)",
        19: "Gross potential rent ($)", 20: "Less vacancy ($)", 21: "Less credit loss ($)",
        22: "Effective gross income ($)", 23: "NNN expense recoveries ($)", 24: "Total revenue ($)",
        26: "OPERATING EXPENSES", 27: "Property management fee ($)",
        28: "Recoverable expenses ($)", 29: "G&A ($)", 30: "Asset management fee ($)",
        31: "Total operating expenses ($)", 33: "NET OPERATING INCOME", 34: "NOI ($)",
        35: "Going-in cap rate", 36: "Year 3 return on cost", 38: "DEBT SERVICE",
        39: "Interest ($)", 40: "Principal ($)", 41: "Total debt service ($)",
        42: "DSCR (NOI / debt service)", 44: "LEVERED CASH FLOW", 45: "Cash flow before tax ($)",
        46: "Cash-on-cash return", 48: "EXIT (YEAR 5)", 49: "Year 5 NOI ($)",
        50: "Forward (Year 6) NOI ($)", 51: "Gross sale price ($)", 52: "Less cost of sale ($)",
        53: "Less disposition fee ($)", 54: "Less loan payoff ($)", 55: "Net sale proceeds ($)",
        57: "EQUITY CASH FLOWS", 58: "Levered cash flow ($)", 59: "Cumulative cash flow ($)",
    }
    for r, t in labels.items():
        _put(c, s, "B%d" % r, t)
    m = "#,##0"
    for r, f in [(7, "=%s8" % A), (8, "=%s10" % A), (9, "=%s11" % A), (10, "=%s38" % A),
                 (11, "=%s40" % A), (12, "=SUM(C7:C11)"), (13, "=%s30" % A), (14, "=C12-C13")]:
        _put(c, s, "C%d" % r, f, m)
    for i, col in enumerate(YCOLS):
        prev = "CDEFG"[i]
        g = "" if i == 0 else ("*(1+%s26)" % A if i == 1 else "*(1+%s26)^%d" % (A, i))
        occ = ["=%s17" % A, "=%s17+(%s18-%s17)/2" % (A, A, A)] + ["=%s18" % A] * 3
        _put(c, s, "%s17" % col, occ[i], "0.0%")
        rent = "=%s15" % A if i == 0 else "=%s18+(%s16-%s15)/4" % (prev, A, A)
        _put(c, s, "%s18" % col, rent, "0.00")
        _put(c, s, "%s19" % col, "=%s5*%s18" % (A, col), m)
        _put(c, s, "%s20" % col, "=-%s19*(1-%s17)" % (col, col), m)
        _put(c, s, "%s21" % col, "=-%s19*%s17*%s20" % (col, col, A), m)
        _put(c, s, "%s22" % col, "=%s19+%s20+%s21" % (col, col, col), m)
        _put(c, s, "%s23" % col, "=%s5*%s24%s*%s17*%s19" % (A, A, g, col, A), m)
        _put(c, s, "%s24" % col, "=%s22+%s23" % (col, col), m)
        _put(c, s, "%s27" % col, "=%s24*%s23" % (col, A), m)
        _put(c, s, "%s28" % col, "=%s5*%s24%s" % (A, A, g), m)
        _put(c, s, "%s29" % col, "=%s25%s" % (A, g), m)
        _put(c, s, "%s30" % col, "=%s42" % A, m)
        _put(c, s, "%s31" % col, "=SUM(%s27:%s30)" % (col, col), m)
        _put(c, s, "%s34" % col, "=%s24-%s31" % (col, col), m)
        dc = DCOLS[i]
        _put(c, s, "%s39" % col, "='Debt Schedule'!%s9" % dc, m)
        _put(c, s, "%s40" % col, "='Debt Schedule'!%s10" % dc, m)
        _put(c, s, "%s41" % col, "=%s39+%s40" % (col, col), m)
        _put(c, s, "%s42" % col, "=%s34/%s41" % (col, col), "0.00x")
        _put(c, s, "%s45" % col, "=%s34-%s41" % (col, col), m)
        _put(c, s, "%s46" % col, "=%s45/$C$14" % col, "0.0%")
        _put(c, s, "%s58" % col, ("=%s45" % col) if i < 4 else "=H45+H55", m)
        _put(c, s, "%s59" % col, "=%s59+%s58" % (prev, col), m)
    for r in [19, 20, 21, 22, 23, 24, 27, 28, 29, 30, 31, 34, 39, 40, 41, 45]:
        _put(c, s, "I%d" % r, "=SUM(D%d:H%d)" % (r, r), m)
    _put(c, s, "D35", "=D34/%s8" % A, "0.00%")
    _put(c, s, "F36", "=F34/%s12" % A, "0.00%")
    _put(c, s, "H49", "=H34", m)
    _put(c, s, "H50", "=H49*(1+%s52)" % A, m)
    _put(c, s, "H51", "=H50/%s50" % A, m)
    _put(c, s, "H52", "=-H51*%s51" % A, m)
    _put(c, s, "H53", "=-H51*%s43" % A, m)
    _put(c, s, "H54", "=-'Debt Schedule'!G11", m)
    _put(c, s, "H55", "=SUM(H51:H54)", m)
    _put(c, s, "C58", "=-C14", m)
    _put(c, s, "C59", "=C58", m)

    # ---------------- Debt Schedule ----------------
    s = "Debt Schedule"
    _put(c, s, "B2", FUND + " - Debt Schedule")
    _put(c, s, "B3", "Fixed rate, annual pay, balloon at exit")
    for i, col in enumerate(DCOLS):
        _put(c, s, "%s5" % col, "Year %d" % (i + 1))
    for r, t in [(8, "Beginning balance ($)"), (9, "Interest ($)"), (10, "Principal ($)"),
                 (11, "Ending balance ($)"), (12, "Debt service ($)"), (13, "DSCR"),
                 (15, "LOAN SUMMARY"), (16, "Original loan ($)"), (17, "Interest rate"),
                 (18, "Amortization (years)"), (19, "Loan-to-value"), (20, "Annual debt service ($)")]:
        _put(c, s, "B%d" % r, t)
    for i, col in enumerate(DCOLS):
        prev = "BCDEF"[i]
        _put(c, s, "%s8" % col, "=%s30" % A if i == 0 else "=%s11" % prev, m)
        _put(c, s, "%s9" % col, "=%s8*%s31" % (col, A), m)
        _put(c, s, "%s10" % col, "=-PMT(%s31,%s32,%s30)-%s9" % (A, A, A, col), m)
        _put(c, s, "%s11" % col, "=%s8-%s10" % (col, col), m)
        _put(c, s, "%s12" % col, "=%s9+%s10" % (col, col), m)
        _put(c, s, "%s13" % col, "='Pro Forma'!%s34/%s12" % (YCOLS[i], col), "0.00x")
    _put(c, s, "C16", "=%s30" % A, m)
    _put(c, s, "C17", "=%s31" % A, "0.00%")
    _put(c, s, "C18", "=%s32" % A)
    _put(c, s, "C19", "=%s29" % A, "0.0%")
    _put(c, s, "C20", "=-PMT(%s31,%s32,%s30)" % (A, A, A), m)

    # ---------------- Waterfall ----------------
    s = "Waterfall"
    _put(c, s, "B2", FUND + " - Distribution Waterfall")
    _put(c, s, "B3", "Return of capital, compounding pref, then two promote tiers (whole-deal basis)")
    rows = [
        (7, "PROCEEDS", None),
        (8, "Operating cash flow, Years 1-5 ($)", "='Pro Forma'!I45"),
        (9, "Net sale proceeds ($)", "='Pro Forma'!H55"),
        (10, "Total distributable ($)", "=C8+C9"),
        (11, "Equity invested ($)", "='Pro Forma'!C14"),
        (12, "Profit ($)", "=C10-C11"),
        (14, "TIER 1 - PREFERRED RETURN (100% LP)", None),
        (15, "Pref required ($)", "=C11*((1+%s44)^5-1)" % A),
        (16, "Pref paid ($)", "=MIN(MAX(C12,0),C15)"),
        (18, "TIER 2 - ABOVE PREF, UP TO TIER 3 HURDLE", None),
        (19, "Tier 2 capacity ($)", "=C11*((1+%s46)^5-1)-C15" % A),
        (20, "Tier 2 profit ($)", "=MIN(MAX(C12-C15,0),C19)"),
        (21, "LP share ($)", "=C20*(1-%s45)" % A),
        (22, "GP promote ($)", "=C20*%s45" % A),
        (24, "TIER 3 - ABOVE HURDLE", None),
        (25, "Tier 3 profit ($)", "=MAX(C12-C15-C20,0)"),
        (26, "LP share ($)", "=C25*(1-%s47)" % A),
        (27, "GP promote ($)", "=C25*%s47" % A),
        (29, "SUMMARY", None),
        (30, "Total LP distributions ($)", "=C10-C31"),
        (31, "Total GP promote ($)", "=C22+C27"),
        (32, "GP fee income ($)", "='Pro Forma'!C10+'Pro Forma'!C11+'Pro Forma'!I30-'Pro Forma'!H53"),
        (33, "GP total (fees + promote) ($)", "=C31+C32"),
    ]
    for r, t, f in rows:
        _put(c, s, "B%d" % r, t)
        if f:
            _put(c, s, "C%d" % r, f, m)

    # ---------------- Returns ----------------
    s = "Returns"
    _put(c, s, "B2", FUND + " - Returns Summary")
    rows = [
        (6, "CAPITAL", None, None),
        (7, "Purchase price ($)", "='Pro Forma'!C7", m),
        (8, "Total uses ($)", "='Pro Forma'!C12", m),
        (9, "Loan ($)", "='Pro Forma'!C13", m),
        (10, "Equity ($)", "='Pro Forma'!C14", m),
        (11, "Loan-to-value", "=Assumptions!C29", "0.0%"),
        (13, "PROJECT RETURNS (BEFORE PROMOTE)", None, None),
        (14, "Levered IRR", "=IRR('Pro Forma'!C58:H58)", "0.00%"),
        (15, "Equity multiple", "=Waterfall!C10/Waterfall!C11", "0.00x"),
        (16, "Average cash-on-cash, Years 1-5", "=AVERAGE('Pro Forma'!D46:H46)", "0.0%"),
        (17, "Year 1 DSCR", "='Pro Forma'!D42", "0.00x"),
        (18, "Exit value (gross sale price) ($)", "='Pro Forma'!H51", m),
        (20, "LP NET CASH FLOWS (AFTER PROMOTE)", None, None),
        (21, "Year 0 ($)", "=-'Pro Forma'!C14", m),
        (22, "Year 1 ($)", "='Pro Forma'!D45", m),
        (23, "Year 2 ($)", "='Pro Forma'!E45", m),
        (24, "Year 3 ($)", "='Pro Forma'!F45", m),
        (25, "Year 4 ($)", "='Pro Forma'!G45", m),
        (26, "Year 5, incl. sale less promote ($)", "='Pro Forma'!H45+'Pro Forma'!H55-Waterfall!C31", m),
        (27, "LP net IRR", "=IRR(C21:C26)", "0.00%"),
        (28, "LP net equity multiple", "=Waterfall!C30/Waterfall!C11", "0.00x"),
        (30, "SPONSOR", None, None),
        (31, "Fee income ($)", "=Waterfall!C32", m),
        (32, "Promote ($)", "=Waterfall!C31", m),
        (33, "Total ($)", "=Waterfall!C33", m),
    ]
    for r, t, f, fmt in rows:
        _put(c, s, "B%d" % r, t)
        if f:
            _put(c, s, "C%d" % r, f, fmt)
    return c


def formula_cells(spec):
    return [k for k, v in spec.items() if isinstance(v, str) and v.startswith("=")]


def series_rows(spec):
    """Year-by-year blocks: {(sheet, row): [cells left to right]} for rows with
    3+ formula (or typed-in number) cells in the year columns (Pro Forma D:H, Debt Schedule C:G)."""
    rows = {}
    for key, v in spec.items():
        if not (isinstance(v, (int, float)) or (isinstance(v, str) and v.startswith("="))):
            continue
        sheet, addr = key.split("!")
        col, row = addr[0], int(addr[1:])
        if (sheet == "Pro Forma" and col in YCOLS) or (sheet == "Debt Schedule" and col in DCOLS and row <= 13):
            rows.setdefault((sheet, row), []).append(key)
    return {k: sorted(v) for k, v in rows.items() if len(v) >= 3}


def is_series(spec, cell):
    return any(cell in cells for cells in series_rows(spec).values())
