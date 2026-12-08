"""Random deal assumptions for a synthetic small-bay industrial value-add deal.

Every number is drawn from a range I picked to look like a plausible
multi-tenant industrial deal. None of it comes from a real deal.
"""
import random

# name -> (row on the Assumptions sheet, label, number format)
INPUTS = {
    "area_sf":          (5,  "Rentable area (SF)", "#,##0"),
    "suites":           (6,  "Number of suites", "0"),
    "price_psf":        (7,  "Purchase price ($/SF)", "0.00"),
    "closing_pct":      (9,  "Closing costs (% of price)", "0.00%"),
    "capex":            (11, "Value-add capex budget ($)", "#,##0"),
    "rent_y1":          (15, "In-place NNN rent, Year 1 ($/SF/yr)", "0.00"),
    "rent_mkt":         (16, "Market NNN rent, Year 5 ($/SF/yr)", "0.00"),
    "occ_y1":           (17, "Occupancy, Year 1", "0.0%"),
    "occ_stab":         (18, "Stabilized occupancy (Year 3 on)", "0.0%"),
    "recovery":         (19, "NNN expense recovery ratio", "0.0%"),
    "credit_loss":      (20, "Credit loss (% of occupied rent)", "0.0%"),
    "mgmt_pct":         (23, "Property management fee (% of revenue)", "0.0%"),
    "exp_psf":          (24, "Recoverable expense base ($/SF/yr)", "0.00"),
    "ga":               (25, "G&A ($/yr)", "#,##0"),
    "exp_growth":       (26, "Expense growth (per year)", "0.0%"),
    "ltv":              (29, "Loan-to-value", "0.0%"),
    "rate":             (31, "Interest rate", "0.00%"),
    "amort":            (32, "Amortization (years)", "0"),
    "acq_fee_pct":      (37, "Acquisition fee (% of price)", "0.00%"),
    "cm_fee_pct":       (39, "Construction management fee (% of capex)", "0.0%"),
    "am_fee_pct":       (41, "Asset management fee (% of equity per year)", "0.00%"),
    "dispo_fee_pct":    (43, "Disposition fee (% of sale price)", "0.00%"),
    "pref":             (44, "Preferred return (compounding)", "0.0%"),
    "promote1":         (45, "GP promote above pref (tier 2 split)", "0%"),
    "hurdle2":          (46, "Tier 3 hurdle (compounding)", "0.0%"),
    "promote2":         (47, "GP promote above tier 3 hurdle", "0%"),
    "exit_cap":         (50, "Exit cap rate", "0.00%"),
    "sale_cost_pct":    (51, "Cost of sale (% of sale price)", "0.00%"),
    "fwd_growth":       (52, "Year 6 NOI growth (for forward NOI)", "0.0%"),
}

HOLD_YEARS = 5


def _r(rng, lo, hi, step):
    n = int(round((hi - lo) / step))
    return round(lo + step * rng.randint(0, n), 10)


def sample_assumptions(seed):
    """Draw one deal. Same seed, same deal."""
    rng = random.Random(seed)
    a = {}
    a["area_sf"] = _r(rng, 30000, 250000, 2500)
    a["suites"] = max(2, int(round(a["area_sf"] / _r(rng, 3000, 8000, 500))))
    go_in_cap = _r(rng, 0.055, 0.080, 0.0025)   # cap rate on Year 1 in-place rent, sets price
    a["closing_pct"] = _r(rng, 0.010, 0.025, 0.0025)
    a["capex"] = round(a["area_sf"] * _r(rng, 3, 15, 0.5) / 5000) * 5000
    a["rent_y1"] = _r(rng, 5.0, 11.0, 0.05)
    a["rent_mkt"] = round(a["rent_y1"] * _r(rng, 1.10, 1.40, 0.01), 2)
    a["occ_y1"] = _r(rng, 0.70, 0.92, 0.01)
    a["price_psf"] = round(a["rent_y1"] * a["occ_y1"] * 0.85 / go_in_cap * 2) / 2
    a["occ_stab"] = max(round(a["occ_y1"] + 0.02, 2), _r(rng, 0.90, 0.97, 0.01))
    a["recovery"] = _r(rng, 0.85, 0.98, 0.01)
    a["credit_loss"] = _r(rng, 0.01, 0.05, 0.005)
    a["mgmt_pct"] = _r(rng, 0.03, 0.05, 0.0025)
    a["exp_psf"] = _r(rng, 0.80, 2.50, 0.05)
    a["ga"] = _r(rng, 5000, 40000, 500)
    a["exp_growth"] = _r(rng, 0.02, 0.035, 0.0025)
    a["ltv"] = _r(rng, 0.50, 0.75, 0.01)
    a["rate"] = _r(rng, 0.055, 0.080, 0.00125)
    a["amort"] = rng.choice([20, 25, 30])
    a["acq_fee_pct"] = _r(rng, 0.005, 0.02, 0.0025)
    a["cm_fee_pct"] = _r(rng, 0.03, 0.08, 0.005)
    a["am_fee_pct"] = _r(rng, 0.01, 0.025, 0.0025)
    a["dispo_fee_pct"] = _r(rng, 0.0, 0.015, 0.0025)
    a["pref"] = _r(rng, 0.06, 0.10, 0.005)
    a["promote1"] = _r(rng, 0.20, 0.30, 0.05)
    a["hurdle2"] = round(a["pref"] + _r(rng, 0.04, 0.08, 0.01), 4)
    a["promote2"] = _r(rng, 0.30, 0.50, 0.05)
    a["exit_cap"] = min(0.09, max(0.05, round(go_in_cap + _r(rng, -0.005, 0.005, 0.0025), 4)))
    a["sale_cost_pct"] = _r(rng, 0.01, 0.03, 0.0025)
    a["fwd_growth"] = _r(rng, 0.02, 0.04, 0.005)
    return a


def sample_valid(seed):
    """Resample (seed, seed+100000, ...) until Year 1 DSCR >= 1.0 and IRRs exist.

    Returns (assumptions, seed actually used)."""
    from .reference import compute
    s = seed
    for _ in range(50):
        a = sample_assumptions(s)
        r = compute(a)
        if (r["Pro Forma!D42"] >= 1.0 and r["metric:levered_irr"] is not None
                and r["metric:lp_irr"] is not None and r["Pro Forma!H55"] > 0):
            return a, s
        s += 100000
    raise RuntimeError("no valid deal found near seed %d" % seed)
