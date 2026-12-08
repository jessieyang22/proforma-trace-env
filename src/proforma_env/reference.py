"""Independent pure-Python reference calculator.

It computes the deal from the assumptions dict with plain arithmetic. It does
not read the workbook, parse formulas, or use Excel's cached values. Results
are keyed by the workbook address each number should appear in, so the
LibreOffice cross-check can compare cell by cell, plus "metric:<name>" keys.
"""
YCOLS = "DEFGH"
DCOLS = "CDEFG"
N = 5


def pmt(rate, nper, pv):
    """Level payment (positive number) that amortizes pv over nper periods."""
    if rate == 0:
        return pv / nper
    return pv * rate / (1 - (1 + rate) ** -nper)


def npv(rate, cfs):
    return sum(cf / (1 + rate) ** t for t, cf in enumerate(cfs))


def irr(cfs, lo=-0.99, hi=10.0, tol=1e-12):
    """IRR by bisection. Needs one sign change on [lo, hi]; None otherwise."""
    flo, fhi = npv(lo, cfs), npv(hi, cfs)
    if flo * fhi > 0:
        return None
    for _ in range(300):
        mid = (lo + hi) / 2
        fm = npv(mid, cfs)
        if abs(fm) < tol or hi - lo < tol:
            return mid
        if flo * fm < 0:
            hi, fhi = mid, fm
        else:
            lo, flo = mid, fm
    return (lo + hi) / 2


def compute(a):
    v = {}
    put = v.__setitem__
    # --- Assumptions (calculated lines) ---
    price = a["area_sf"] * a["price_psf"]
    closing = price * a["closing_pct"]
    total_cap = price + closing + a["capex"]
    loan = price * a["ltv"]
    acq_fee = price * a["acq_fee_pct"]
    cm_fee = a["capex"] * a["cm_fee_pct"]
    equity = total_cap + acq_fee + cm_fee - loan
    am_fee = equity * a["am_fee_pct"]
    for addr, x in [("C8", price), ("C10", closing), ("C12", total_cap), ("C30", loan),
                    ("C34", equity), ("C38", acq_fee), ("C40", cm_fee), ("C42", am_fee)]:
        put("Assumptions!" + addr, x)

    # --- Sources and uses ---
    uses = price + closing + a["capex"] + acq_fee + cm_fee
    for r, x in [(7, price), (8, closing), (9, a["capex"]), (10, acq_fee), (11, cm_fee),
                 (12, uses), (13, loan), (14, uses - loan)]:
        put("Pro Forma!C%d" % r, x)

    # --- Debt: annual amortization, balloon at end of year 5 ---
    ds = pmt(a["rate"], a["amort"], loan)
    bal = loan
    interest, principal, begin, end = [], [], [], []
    for _ in range(N):
        begin.append(bal)
        i = bal * a["rate"]
        p = ds - i
        interest.append(i)
        principal.append(p)
        bal -= p
        end.append(bal)

    # --- Operations ---
    occ = [a["occ_y1"], (a["occ_y1"] + a["occ_stab"]) / 2] + [a["occ_stab"]] * 3
    step = (a["rent_mkt"] - a["rent_y1"]) / 4
    rent = [a["rent_y1"] + step * k for k in range(N)]
    rows = {k: [] for k in (19, 20, 21, 22, 23, 24, 27, 28, 29, 30, 31, 34, 39, 40, 41, 42, 45, 46)}
    eq = uses - loan
    for y in range(N):
        grow = (1 + a["exp_growth"]) ** y
        gpr = a["area_sf"] * rent[y]
        vac = -gpr * (1 - occ[y])
        cl = -gpr * occ[y] * a["credit_loss"]
        egi = gpr + vac + cl
        rec = a["area_sf"] * a["exp_psf"] * grow * occ[y] * a["recovery"]
        rev = egi + rec
        mg = rev * a["mgmt_pct"]
        rexp = a["area_sf"] * a["exp_psf"] * grow
        ga = a["ga"] * grow
        opex = mg + rexp + ga + am_fee
        noi = rev - opex
        dsv = interest[y] + principal[y]
        cf = noi - dsv
        for k, x in [(19, gpr), (20, vac), (21, cl), (22, egi), (23, rec), (24, rev), (27, mg),
                     (28, rexp), (29, ga), (30, am_fee), (31, opex), (34, noi), (39, interest[y]),
                     (40, principal[y]), (41, dsv), (42, noi / dsv), (45, cf), (46, cf / eq)]:
            rows[k].append(x)
        col = YCOLS[y]
        put("Pro Forma!%s17" % col, occ[y])
        put("Pro Forma!%s18" % col, rent[y])
        dc = DCOLS[y]
        for r, x in [(8, begin[y]), (9, interest[y]), (10, principal[y]), (11, end[y]),
                     (12, dsv), (13, noi / dsv)]:
            put("Debt Schedule!%s%d" % (dc, r), x)
    for k, xs in rows.items():
        for y, x in enumerate(xs):
            put("Pro Forma!%s%d" % (YCOLS[y], k), x)
        if k not in (42, 46):
            put("Pro Forma!I%d" % k, sum(xs))
    noi = rows[34]
    put("Pro Forma!D35", noi[0] / price)
    put("Pro Forma!F36", noi[2] / total_cap)
    put("Debt Schedule!C16", loan)
    put("Debt Schedule!C17", a["rate"])
    put("Debt Schedule!C18", a["amort"])
    put("Debt Schedule!C19", a["ltv"])
    put("Debt Schedule!C20", ds)

    # --- Exit ---
    fwd = noi[4] * (1 + a["fwd_growth"])
    sale = fwd / a["exit_cap"]
    sale_cost = -sale * a["sale_cost_pct"]
    dispo = -sale * a["dispo_fee_pct"]
    payoff = -end[4]
    net_sale = sale + sale_cost + dispo + payoff
    for r, x in [(49, noi[4]), (50, fwd), (51, sale), (52, sale_cost), (53, dispo),
                 (54, payoff), (55, net_sale)]:
        put("Pro Forma!H%d" % r, x)
    cfs = [-eq] + rows[45][:4] + [rows[45][4] + net_sale]
    cum = 0
    for y, x in enumerate(cfs):
        col = "C" + YCOLS
        cum += x
        put("Pro Forma!%s58" % col[y], x)
        put("Pro Forma!%s59" % col[y], cum)

    # --- Waterfall (whole-deal basis) ---
    op_total = sum(rows[45])
    dist = op_total + net_sale
    profit = dist - eq
    pref_req = eq * ((1 + a["pref"]) ** N - 1)
    pref_paid = min(max(profit, 0), pref_req)
    t2_cap = eq * ((1 + a["hurdle2"]) ** N - 1) - pref_req
    t2 = min(max(profit - pref_req, 0), t2_cap)
    t3 = max(profit - pref_req - t2, 0)
    gp_promote = t2 * a["promote1"] + t3 * a["promote2"]
    fees = acq_fee + cm_fee + 5 * am_fee + sale * a["dispo_fee_pct"]
    lp_total = dist - gp_promote
    for r, x in [(8, op_total), (9, net_sale), (10, dist), (11, eq), (12, profit), (15, pref_req),
                 (16, pref_paid), (19, t2_cap), (20, t2), (21, t2 * (1 - a["promote1"])),
                 (22, t2 * a["promote1"]), (25, t3), (26, t3 * (1 - a["promote2"])),
                 (27, t3 * a["promote2"]), (30, lp_total), (31, gp_promote), (32, fees),
                 (33, fees + gp_promote)]:
        put("Waterfall!C%d" % r, x)

    # --- Returns ---
    lp_cfs = cfs[:5] + [cfs[5] - gp_promote]
    lev_irr = irr(cfs)
    lp_irr = irr(lp_cfs)
    for r, x in [(7, price), (8, uses), (9, loan), (10, eq), (11, a["ltv"]), (14, lev_irr),
                 (15, dist / eq), (16, sum(rows[46]) / N), (17, noi[0] / rows[41][0]), (18, sale)]:
        put("Returns!C%d" % r, x)
    for y, x in enumerate(lp_cfs):
        put("Returns!C%d" % (21 + y), x)
    for r, x in [(27, lp_irr), (28, lp_total / eq), (31, fees), (32, gp_promote),
                 (33, fees + gp_promote)]:
        put("Returns!C%d" % r, x)

    v["metric:levered_irr"] = lev_irr
    v["metric:equity_multiple"] = dist / eq
    v["metric:y1_dscr"] = noi[0] / rows[41][0]
    v["metric:exit_value"] = sale
    v["metric:lp_irr"] = lp_irr
    v["metric:lp_multiple"] = lp_total / eq
    return v
