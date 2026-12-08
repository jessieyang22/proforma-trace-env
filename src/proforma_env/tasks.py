"""Task families and deterministic verifiers.

A task is: a starting workbook (rebuilt from generator seed + overrides + an
optional injected bug, checked by content hash) plus an instruction, plus a
verifier spec. Expected answers come from reference.compute(), never from
the workbook's cached values.
"""
import random

from . import bugs, formula as F, layout, reference, workbook
from .assumptions import sample_valid

# Answer tolerances. IRRs to 5 bps, ratios to 0.005x, dollars to 0.1%.
TOL = {
    "levered_irr": ("abs", 0.0005), "lp_irr": ("abs", 0.0005),
    "equity_multiple": ("abs", 0.005), "lp_multiple": ("abs", 0.005),
    "y1_dscr": ("abs", 0.005), "exit_value": ("rel", 0.001),
}
COMPUTE_METRICS = ["levered_irr", "equity_multiple", "y1_dscr", "exit_value", "lp_irr"]
STALE_MARGIN = 4   # a what-if must move the answer by >= 4x tolerance


def build_spec(task):
    """Rebuild the starting workbook cell spec for a task."""
    a, _ = sample_valid(task["seed"])
    spec = layout.cells(a)
    if task.get("bug"):
        spec = dict(spec)
        spec[task["bug"]["cell"]] = task["bug"]["bugged"]
    return a, spec


def check_hash(task):
    _, spec = build_spec(task)
    return workbook.content_hash(spec) == task["workbook_hash"]


def within(metric, got, want):
    if got is None or want is None:
        return False
    kind, tol = TOL[metric]
    err = abs(got - want)
    return err <= tol if kind == "abs" else err <= tol * abs(want)


def fmt_pct(x):
    return "%.2f%%" % (100 * x)


def make_compute(seed, rng, metric=None):
    a, used = sample_valid(seed)
    metric = metric or rng.choice(COMPUTE_METRICS)
    spec = layout.cells(a)
    want = reference.compute(a)["metric:" + metric]
    return {
        "family": "compute", "seed": used, "metric": metric,
        "instruction": "Using this workbook, what is the %s? Reply with a number "
                       "(IRRs as decimals, e.g. 0.1234; dollars unrounded)." % layout.METRIC_LABELS[metric],
        "answer_schema": {"value": "number"},
        "verifier": {"type": "numeric", "metric": metric, "expected": want, "tol": TOL[metric]},
        "workbook_hash": workbook.content_hash(spec),
    }


def make_whatif(seed, rng, param=None, stats=None):
    a, used = sample_valid(seed)
    param = param or rng.choice(["ltv", "exit_cap"])
    metric = "lp_irr"
    base = reference.compute(a)["metric:" + metric]
    redraws = 0
    for _ in range(40):
        if param == "ltv":
            new = round(min(0.80, max(0.40, a["ltv"] + rng.choice([-1, 1]) * rng.choice([0.05, 0.10, 0.15]))), 4)
        else:
            new = round(min(0.10, max(0.045, a["exit_cap"] + rng.choice([-1, 1]) * rng.choice([0.0025, 0.005, 0.0075, 0.01]))), 4)
        b = dict(a)
        b[param] = new
        want = reference.compute(b)["metric:" + metric]
        if want is not None and abs(want - base) >= STALE_MARGIN * TOL[metric][1]:
            break
        redraws += 1
    else:
        raise RuntimeError("no what-if with a large enough move")
    if stats is not None and redraws:
        stats["whatif_tasks_redrawn_small_move"] = stats.get("whatif_tasks_redrawn_small_move", 0) + 1
    spec = layout.cells(a)
    name = {"ltv": "loan-to-value", "exit_cap": "exit cap rate"}[param]
    return {
        "family": "whatif", "seed": used, "metric": metric, "param": param,
        "old_value": a[param], "new_value": new, "input_cell": layout.WHATIF_INPUTS[param],
        "instruction": "If the %s were %s instead of %s, what would the %s be? "
                       "Reply with a decimal." % (name, fmt_pct(new), fmt_pct(a[param]), layout.METRIC_LABELS[metric]),
        "answer_schema": {"value": "number"},
        "verifier": {"type": "numeric", "metric": metric, "expected": want, "tol": TOL[metric],
                     "stale_value": base},
        "workbook_hash": workbook.content_hash(spec),
    }


def make_findbug(seed, rng, kind=None, where=None):
    a, used = sample_valid(seed)
    spec = layout.cells(a)
    ref = reference.compute(a)
    bugged, rec = bugs.inject(spec, ref, rng, kind, where)
    return {
        "family": "find_bug", "seed": used, "bug": rec,
        "instruction": "One formula in this workbook has an error. Name the cell "
                       "(e.g. 'Pro Forma!E28') and give the corrected formula.",
        "answer_schema": {"cell": "string", "fix": "formula string starting with ="},
        "verifier": {"type": "find_bug", "cell": rec["cell"]},
        "workbook_hash": workbook.content_hash(bugged),
    }


def verify(task, answer):
    """Score an answer dict. Returns {"score": 0..1, ...details}."""
    v = task["verifier"]
    if v["type"] == "numeric":
        got = answer.get("value") if answer else None
        try:
            got = float(got)
        except (TypeError, ValueError):
            return {"score": 0.0, "reason": "no numeric answer"}
        ok = within(v["metric"], got, v["expected"])
        stale = "stale_value" in v and within(v["metric"], got, v["stale_value"])
        return {"score": 1.0 if ok else 0.0, "error": got - v["expected"], "stale": stale}
    # find_bug: right cell, and a fix that is equivalent to the original formula
    cell_ok = F.norm_cell((answer or {}).get("cell")) == v["cell"]
    fix = (answer or {}).get("fix")
    fix_ok, why = (fix_equivalent(task, fix) if cell_ok else (False, "wrong cell"))
    return {"score": 1.0 if (cell_ok and fix_ok) else (0.5 if cell_ok else 0.0),
            "cell_ok": cell_ok, "fix_ok": fix_ok, "fix_note": why}


N_PERTURB = 3


def fix_equivalent(task, fix):
    """A fix passes only if it
      1. is a formula with at least one cell reference,
      2. does not create a circular reference when put back in the workbook
         (stops "=F8" as a fix for E11 when F8 already equals E11),
      3. returns the original formula's value on the clean inputs AND on
         N_PERTURB randomly perturbed input sets (stops a typed-in number
         dressed up as a formula, like "=6401900+0*C5")."""
    cell = task["verifier"]["cell"]
    sheet = cell.split("!")[0]
    if not (isinstance(fix, str) and fix.startswith("=") and F.refs(fix, sheet)):
        return False, "not a formula with references"
    a, _ = sample_valid(task["seed"])
    spec = dict(layout.cells(a))
    original = spec[cell]
    spec[cell] = fix
    try:
        if cell in error_cells(spec):
            return False, "circular reference"
    except ValueError:
        return False, "unparseable"
    rng = random.Random(task["seed"] * 7919 + 1)
    trials = [a] + [{k: (x * (1 + rng.uniform(-0.05, 0.05)) if isinstance(x, float) else x)
                     for k, x in a.items()} for _ in range(N_PERTURB)]
    for b in trials:
        clean = layout.cells(b)
        vals = bugs.clean_values(clean, reference.compute(b))
        try:
            got = F.evaluate(fix, sheet, vals)
            want = F.evaluate(original, sheet, vals)
        except (ValueError, ZeroDivisionError, TypeError, OverflowError):
            return False, "evaluation error"
        if not isinstance(got, (int, float)) or abs(got - want) > 1e-9 * max(1.0, abs(want)):
            return False, "value differs"
    return True, "ok"


def _deps(spec, cell):
    f = spec[cell]
    out = []
    for sh, x, y, _ in F.refs(f, cell.split("!")[0]):
        cells = F._expand(x.replace("$", ""), y.replace("$", "")) if y else [x.replace("$", "")]
        out += ["%s!%s" % (sh, k) for k in cells]
    return out


def error_cells(spec):
    """Cells that are on a circular reference or depend on one (Excel/LibreOffice
    show these as errors)."""
    fcells = layout.formula_cells(spec)
    deps = {c: [d for d in _deps(spec, c) if d in spec] for c in fcells}
    err = set()
    # a cell is cyclic if it can reach itself
    for c in fcells:
        seen, stack = set(), list(deps[c])
        while stack:
            d = stack.pop()
            if d == c:
                err.add(c)
                break
            if d in seen or d not in deps:
                continue
            seen.add(d)
            stack.extend(deps[d])
    changed = True
    while changed:
        changed = False
        for c in fcells:
            if c not in err and any(d in err for d in deps[c]):
                err.add(c)
                changed = True
    return err


def evaluate_spec(spec):
    """Evaluate every cell of a (possibly bugged) workbook spec with the formula
    helper. Returns {"Sheet!A1": value} plus "metric:<name>" keys. Cells on or
    downstream of a circular reference come back as None (an error)."""
    vals = {k: v for k, v in spec.items() if isinstance(v, (int, float))}
    err = error_cells(spec)
    fcells = [c for c in layout.formula_cells(spec) if "IRR(" not in spec[c] and c not in err]
    # With cycles removed, repeated full passes converge once the number of
    # passes exceeds the longest dependency chain.
    deps = {c: [d for d in _deps(spec, c) if d in spec] for c in fcells}
    for _ in range(60):
        prev = {c: vals.get(c) for c in fcells}
        for c in fcells:
            if any(d in vals and vals[d] is None for d in deps[c]):
                vals[c] = None          # an error upstream (e.g. #DIV/0!) propagates
                continue
            try:
                vals[c] = F.evaluate(spec[c], c.split("!")[0], vals)
            except ZeroDivisionError:
                vals[c] = None
        if all(prev[c] == vals[c] for c in fcells):
            break
    for c in err:
        vals[c] = None

    def irr_of(cells):
        xs = [vals.get(c) for c in cells]
        return None if any(x is None for x in xs) else reference.irr(xs)
    vals["metric:levered_irr"] = None if "Returns!C14" in err else irr_of(["Pro Forma!%s58" % c for c in "CDEFGH"])
    vals["metric:lp_irr"] = None if "Returns!C27" in err else irr_of(["Returns!C%d" % r for r in range(21, 27)])
    for m in ("equity_multiple", "y1_dscr", "exit_value", "lp_multiple"):
        vals["metric:" + m] = vals.get(layout.METRIC_CELLS[m])
    return vals


def headline_moves(task):
    """For a find_bug task: which headline metrics the bug moves past tolerance."""
    a, spec = build_spec(task)
    clean = reference.compute(a)
    got = evaluate_spec(spec)
    return [m for m in TOL if not within(m, got["metric:" + m], clean["metric:" + m])]


def make_tasks(family, n, start_seed=1000, rng_seed=7, stats=None):
    rng = random.Random(rng_seed)
    out = []
    seed = start_seed
    while len(out) < n:
        i = len(out)
        if family == "compute":
            t = make_compute(seed, rng, COMPUTE_METRICS[i % len(COMPUTE_METRICS)])
        elif family == "whatif":
            try:
                t = make_whatif(seed, rng, ["ltv", "exit_cap"][i % 2], stats)
            except RuntimeError:
                # no change in range moves the answer past 4x tolerance: skip the deal
                if stats is not None:
                    stats["whatif_deals_skipped_flat"] = stats.get("whatif_deals_skipped_flat", 0) + 1
                seed += 1
                continue
        else:
            t = make_findbug(seed, rng, bugs.BUG_TYPES[i % 4], ["series", "single"][(i // 4) % 2])
        t["task_id"] = "%s-%04d" % (family, i)
        out.append(t)
        seed += 1
    return out
