"""Simple solvers with no LLM, to check the tasks are solvable and the
verifiers separate right from wrong.

label_lookup     reads the cached value next to the best-matching row label.
                 For a what-if it ignores the change (answers from the
                 unchanged workbook).
edit_recalc      for a what-if: writes the new input, recalcs in LibreOffice,
                 then does the label lookup. Otherwise same as label_lookup.
pattern_break    find-the-bug: flags typed-in numbers outside the
                 Assumptions sheet, then formulas that break the pattern of
                 their row (like Excel's "inconsistent formula" check), and
                 proposes the neighbor's formula copied across as the fix.
"""
import re

from . import formula as F
from . import layout

STOP = {"the", "what", "is", "would", "be", "of", "this", "using", "workbook", "a", "if",
        "reply", "with", "number", "decimal", "e", "g", "irrs", "as", "decimals", "dollars",
        "unrounded", "instead", "were"}


def _tokens(s):
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP}


def metric_phrase(instruction):
    m = re.search(r"what (?:is|would) the (.+?)(?: be)?\?", instruction)
    return m.group(1) if m else instruction


def label_lookup(instruction, formulas, cached):
    want = _tokens(metric_phrase(instruction))
    best, best_score = None, 0.0
    for key, label in formulas.items():
        sheet, addr = key.split("!")
        if not (addr.startswith("B") and isinstance(label, str)) or label.startswith("="):
            continue
        row = addr[1:]
        val = None
        for col in "CDEFGH":
            x = cached.get("%s!%s%s" % (sheet, col, row))
            if isinstance(x, (int, float)):
                val = x
                break
        if val is None:
            continue
        have = _tokens(label)
        score = len(want & have) / len(want | have) if want | have else 0
        if score > best_score:
            best, best_score = val, score
    return {"value": best}


def _series_rows(formulas):
    """Year-by-year rows, read from the workbook's own formulas."""
    return layout.series_rows(formulas)


def pattern_break(formulas):
    flags = []   # (score, order, cell, fix)
    series = _series_rows(formulas)
    in_series = {c: cells for cells in series.values() for c in cells}
    order = {k: i for i, k in enumerate(formulas)}
    for key, v in formulas.items():
        sheet = key.split("!")[0]
        if sheet != "Assumptions" and isinstance(v, (int, float)):
            fix = None
            cells = in_series.get(key)
            if cells:
                i = cells.index(key)
                for j in (i - 1, i + 1, i - 2, i + 2):
                    if 0 <= j < len(cells) and isinstance(formulas[cells[j]], str):
                        dc = F.parse_cell(key.split("!")[1])[1] - F.parse_cell(cells[j].split("!")[1])[1]
                        fix = F.shift(formulas[cells[j]], sheet, dc)
                        break
            flags.append((3, order[key], key, fix))
    for (sheet, _), cells in series.items():
        forms = [F.relative(formulas[c], c) if isinstance(formulas[c], str) else ("CONST",) for c in cells]
        n = len(cells)
        for i, c in enumerate(cells):
            if 0 < i < n - 1:
                l, r = forms[i - 1], forms[i + 1]
                if l == r and forms[i] != l and isinstance(formulas[cells[i - 1]], str):
                    flags.append((2, order[c], c, F.shift(formulas[cells[i - 1]], sheet, 1)))
            elif n >= 3:
                j, k = (1, 2) if i == 0 else (n - 2, n - 3)
                if forms[j] == forms[k] and forms[i] != forms[j] and isinstance(formulas[cells[j]], str):
                    dc = F.parse_cell(c.split("!")[1])[1] - F.parse_cell(cells[j].split("!")[1])[1]
                    flags.append((1, order[c], c, F.shift(formulas[cells[j]], sheet, dc)))
    if not flags:
        return {"cell": None, "fix": None, "n_flags": 0}
    flags.sort(key=lambda x: (-x[0], x[1]))
    s, _, cell, fix = flags[0]
    return {"cell": cell, "fix": fix, "n_flags": len(flags), "top_score": s}
