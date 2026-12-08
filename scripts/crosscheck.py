"""Cross-check the pure-Python reference against a LibreOffice headless recalc.

1. Clean workbooks: every formula cell, LibreOffice value vs reference value.
2. Bugged workbooks (one injected error each): headline metrics from the
   formula helper (used for "does this bug move a metric") vs LibreOffice.

Usage: python3 scripts/crosscheck.py [n_clean] [n_bugged]
Writes results/crosscheck.json.
"""
import json
import os
import random
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))

from proforma_env import assumptions, bugs, layout, recalc, reference, tasks, workbook  # noqa: E402

REL = 1e-6


def close(x, y):
    if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
        return False
    return abs(x - y) <= REL * max(1.0, abs(y))


def main(n_clean=200, n_bug=100):
    work = tempfile.mkdtemp(prefix="pf_xc_")
    clean, paths = [], []
    for i in range(n_clean):
        a, s = assumptions.sample_valid(10000 + i)
        spec = layout.cells(a)
        p = os.path.join(work, "c%04d.xlsx" % i)
        workbook.write_xlsx(spec, p)
        clean.append((a, spec))
        paths.append(p)
    rng = random.Random(11)
    bugged, bpaths = [], []
    for i in range(n_bug):
        t = tasks.make_findbug(20000 + i, rng, bugs.BUG_TYPES[i % 4], ["series", "single"][(i // 4) % 2])
        _, spec = tasks.build_spec(t)
        p = os.path.join(work, "b%04d.xlsx" % i)
        workbook.write_xlsx(spec, p)
        bugged.append((t, spec))
        bpaths.append(p)
    out_c = recalc.recalc(paths, os.path.join(work, "rc"))
    out_b = recalc.recalc(bpaths, os.path.join(work, "rb"))

    cells_total = cells_match = wb_all = 0
    misses = []
    for (a, spec), o in zip(clean, out_c):
        ref = reference.compute(a)
        lo = workbook.read_xlsx(o, data_only=True)
        ok_all = True
        for k in layout.formula_cells(spec):
            cells_total += 1
            if close(lo.get(k), ref[k]):
                cells_match += 1
            else:
                ok_all = False
                misses.append((k, lo.get(k), ref[k]))
        wb_all += ok_all
    metric_total = metric_match = 0
    bmisses = []
    for (t, spec), o in zip(bugged, out_b):
        lo = workbook.read_xlsx(o, data_only=True)
        ev = tasks.evaluate_spec(spec)
        for m, cell in layout.METRIC_CELLS.items():
            metric_total += 1
            lo_v, ev_v = lo.get(cell), ev["metric:" + m]
            both_error = ev_v is None and not isinstance(lo_v, (int, float))
            if close(lo_v, ev_v) or both_error:
                metric_match += 1
            else:
                bmisses.append({"task_bug": t["bug"], "metric": m, "libreoffice": lo.get(cell),
                                "helper": ev["metric:" + m]})
    shutil.rmtree(work, ignore_errors=True)
    res = {"clean_workbooks": n_clean, "formula_cells_checked": cells_total, "cells_matched": cells_match,
           "cell_match_rate": round(cells_match / cells_total, 6), "workbooks_fully_matched": wb_all,
           "bugged_workbooks": n_bug, "bugged_metrics_checked": metric_total, "bugged_metrics_matched": metric_match,
           "relative_tolerance": REL, "first_misses": misses[:10], "bugged_misses": bmisses}
    with open(os.path.join(ROOT, "results", "crosscheck.json"), "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    args = [int(x) for x in sys.argv[1:]]
    main(*args)
