"""Inject one realistic formula error into a clean workbook spec.

Bug types:
  off_by_one  one reference points one row up or down
  sign_flip   one + becomes - (or the reverse), or a leading minus is dropped
  plug        the formula is replaced by a typed-in number a few percent off
  wrong_year  a growth exponent uses the wrong year (^3 where ^2 belongs)

A candidate is kept only if it moves the bugged cell itself by more than
MIN_CELL_MOVE (relative), so every injected bug is a real error.
"""
import random
import re

from . import formula as F
from .layout import formula_cells

BUG_TYPES = ["off_by_one", "sign_flip", "plug", "wrong_year"]
MIN_CELL_MOVE = 0.001
SKIP = {"Returns!C14", "Returns!C27"}   # IRR cells: fixes are verified via cash flows instead


def clean_values(spec, ref):
    vals = {k: v for k, v in spec.items() if isinstance(v, (int, float))}
    vals.update({k: v for k, v in ref.items() if not k.startswith("metric:")})
    return vals


def _moves(new_formula, cell, vals):
    try:
        x = F.evaluate(new_formula, cell.split("!")[0], vals) if isinstance(new_formula, str) else new_formula
    except (ValueError, ZeroDivisionError, TypeError):
        return False
    base = vals[cell]
    return abs(x - base) > MIN_CELL_MOVE * max(abs(base), 1.0)


def candidates(spec, vals, kind):
    """All (cell, bugged_formula) pairs of one bug type."""
    out = []
    for cell in formula_cells(spec):
        if cell in SKIP:
            continue
        f = spec[cell]
        sheet = cell.split("!")[0]
        if kind == "off_by_one":
            for (_, a, b, (s, e)) in F.refs(f, sheet):
                if b:
                    continue
                for d in (-1, 1):
                    cabs, c, rabs, r = F.parse_cell(a)
                    if r + d < 1:
                        continue
                    new_a = F.fmt_cell(cabs, c, rabs, r + d)
                    seg = f[s:e]
                    new = f[:s] + seg[: len(seg) - len(a)] + new_a + f[e:]
                    out.append((cell, new))
        elif kind == "sign_flip":
            if f.startswith("=-"):
                out.append((cell, "=" + f[2:]))
            for m in re.finditer(r"(?<=[A-Z0-9)$])([+-])", f):
                i = m.start()
                out.append((cell, f[:i] + ("-" if f[i] == "+" else "+") + f[i + 1:]))
        elif kind == "wrong_year":
            for m in re.finditer(r"\^(\d+)", f):
                k = int(m.group(1))
                for k2 in (k - 1, k + 1):
                    if k2 >= 1:
                        out.append((cell, f[:m.start()] + "^%d" % k2 + f[m.end():]))
            m = re.search(r"\(1\+Assumptions!\$C\$26\)(?!\^)", f)
            if m:
                out.append((cell, f[:m.end()] + "^2" + f[m.end():]))
    return [(c, n) for c, n in out if n != spec[c] and _moves(n, c, vals)]


def inject(spec, ref, rng, kind=None, where=None):
    """Return (bugged_spec, bug_record). bug_record has the original formula.
    where: "series" (a year-by-year row), "single" (any other cell), or None."""
    from .layout import is_series
    vals = clean_values(spec, ref)
    ok = lambda c: where is None or (is_series(spec, c) == (where == "series"))
    kind = kind or rng.choice(BUG_TYPES)
    if kind == "plug":
        cells = [c for c in formula_cells(spec) if c not in SKIP and abs(vals[c]) > 1e-9 and ok(c)]
        cell = rng.choice(sorted(cells))
        u = rng.choice([-1, 1]) * rng.uniform(0.03, 0.10)
        x = vals[cell] * (1 + u)
        bugged = round(x, 4) if abs(x) < 50 else float(round(x, -2))
    else:
        cands = [x for x in candidates(spec, vals, kind) if ok(x[0])]
        cell, bugged = rng.choice(sorted(cands))
    new = dict(spec)
    new[cell] = bugged
    rec = {"type": kind, "cell": cell, "original": spec[cell], "bugged": bugged,
           "where": "series" if is_series(spec, cell) else "single"}
    return new, rec
