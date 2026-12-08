import os
import random
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from proforma_env import (assumptions, baselines, bugs, formula as F, layout, recalc,  # noqa: E402
                          reference, tasks, trace_to_task, traces, workbook)


def test_pmt_and_irr():
    # 30-year 6% annual-pay loan of 1,000,000
    assert reference.pmt(0.06, 30, 1_000_000) == pytest.approx(72648.91, abs=0.01)
    assert reference.irr([-100, 110]) == pytest.approx(0.10, abs=1e-9)
    assert reference.irr([-100, 0, 0, 0, 0, 161.051]) == pytest.approx(0.10, abs=1e-7)
    assert reference.irr([100, 100]) is None
    assert F._pmt(0.06, 30, 1_000_000) == pytest.approx(-72648.91, abs=0.01)


def test_same_seed_same_deal():
    assert assumptions.sample_assumptions(5) == assumptions.sample_assumptions(5)
    a, _ = assumptions.sample_valid(5)
    assert workbook.content_hash(layout.cells(a)) == workbook.content_hash(layout.cells(a))


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_formula_helper_matches_reference_on_every_cell(seed):
    a, _ = assumptions.sample_valid(seed)
    spec = layout.cells(a)
    ref = reference.compute(a)
    ev = tasks.evaluate_spec(spec)
    for k in layout.formula_cells(spec):
        assert ev.get(k, ref[k]) == pytest.approx(ref[k], rel=1e-9, abs=1e-9), k
    for m in layout.METRIC_CELLS:
        assert ev["metric:" + m] == pytest.approx(ref["metric:" + m], rel=1e-9, abs=1e-9)


@pytest.mark.parametrize("kind", bugs.BUG_TYPES)
@pytest.mark.parametrize("where", ["series", "single"])
def test_bugs_are_real_and_original_fix_passes(kind, where):
    t = tasks.make_findbug(77, random.Random(3), kind, where)
    b = t["bug"]
    assert b["bugged"] != b["original"] and b["where"] == where
    assert tasks.check_hash(t)
    assert tasks.verify(t, {"cell": b["cell"], "fix": b["original"]})["score"] == 1.0
    assert tasks.verify(t, {"cell": b["cell"], "fix": b["bugged"]})["score"] == 0.5
    assert tasks.verify(t, {"cell": "Returns!C99", "fix": b["original"]})["score"] == 0.0


def test_fix_verifier_resists_shortcuts():
    t = tasks.make_findbug(78, random.Random(1), "plug", "series")
    cell = t["bug"]["cell"]
    a, _ = assumptions.sample_valid(t["seed"])
    clean_val = reference.compute(a)[cell]
    addr = cell.split("!")[1]
    # typed-in number with a dummy reference
    r = tasks.verify(t, {"cell": cell, "fix": "=%r+0*Assumptions!C5" % clean_val})
    assert r["fix_ok"] is False and r["fix_note"] == "value differs"
    # self reference
    r = tasks.verify(t, {"cell": cell, "fix": "=" + addr})
    assert r["fix_ok"] is False and r["fix_note"] == "circular reference"
    # a pure number
    assert tasks.verify(t, {"cell": cell, "fix": clean_val})["fix_ok"] is False
    # code injection is refused by the safe evaluator
    assert tasks.verify(t, {"cell": cell, "fix": "=__import__('os').getcwd()+A1"})["fix_ok"] is False


def test_downstream_reference_counts_as_circular():
    # Debt Schedule!D8 equals C11 on clean inputs, so "=D8" would match C11's
    # value, but putting it in C11 makes a loop.
    a, s = assumptions.sample_valid(9)
    spec = layout.cells(a)
    task = {"seed": s, "verifier": {"type": "find_bug", "cell": "Debt Schedule!C11"},
            "bug": {"cell": "Debt Schedule!C11", "bugged": "=C8+C10", "original": spec["Debt Schedule!C11"]}}
    r = tasks.verify(task, {"cell": "Debt Schedule!C11", "fix": "=D8"})
    assert r["fix_ok"] is False and r["fix_note"] == "circular reference"
    assert tasks.verify(task, {"cell": "'debt schedule'!$C$11", "fix": "=C8-C10"})["score"] == 1.0


def test_whatif_moves_past_stale_answer():
    for t in tasks.make_tasks("whatif", 6):
        v = t["verifier"]
        assert abs(v["expected"] - v["stale_value"]) >= tasks.STALE_MARGIN * v["tol"][1]
        assert tasks.verify(t, {"value": v["stale_value"]})["score"] == 0.0
        assert tasks.verify(t, {"value": v["expected"]})["score"] == 1.0


def test_compute_tolerances():
    t = tasks.make_compute(10, random.Random(0), "lp_irr")
    e = t["verifier"]["expected"]
    assert tasks.verify(t, {"value": e + 0.0004})["score"] == 1.0
    assert tasks.verify(t, {"value": e + 0.0006})["score"] == 0.0
    assert tasks.verify(t, {"value": "n/a"})["score"] == 0.0


def test_trace_to_task():
    trs = traces.sample_traces()
    out = {t["trace_id"]: trace_to_task.convert(t) for t in trs}
    assert all(rep["reproducible"] for _, rep in out.values())
    assert out["tr-0008"][0] is None                       # input read-back dropped
    assert out["tr-0002"][0]["metric"] == "lp_irr"          # correction recovered the real target
    assert "Clarified by the user" in out["tr-0002"][0]["instruction"]
    assert out["tr-0003"][0]["family"] == "whatif" and out["tr-0003"][0]["param"] == "exit_cap"
    assert out["tr-0004"][0]["param"] == "ltv"
    assert out["tr-0006"][0]["verifier"]["cell"] == "Pro Forma!G29"
    assert out["tr-0007"][1]["label_agrees"] is False       # user's number disagrees with the reference
    assert sum(1 for t, _ in out.values() if t) == 8
    for t, _ in out.values():
        if t:
            assert tasks.check_hash(t)


def test_pattern_break_finds_interior_sign_flip():
    a, _ = assumptions.sample_valid(4)
    spec = dict(layout.cells(a))
    spec["Pro Forma!F45"] = "=F34+F41"
    ans = baselines.pattern_break(spec)
    assert ans["cell"] == "Pro Forma!F45" and ans["fix"] == "=F34-F41"


def test_label_lookup_reads_right_row():
    a, _ = assumptions.sample_valid(6)
    spec = layout.cells(a)
    ref = reference.compute(a)
    cached = {k: (ref[k] if k in ref else v) for k, v in spec.items()}
    t = tasks.make_compute(6, random.Random(0), "lp_irr")
    assert baselines.label_lookup(t["instruction"], spec, cached)["value"] == ref["Returns!C27"]


@pytest.mark.skipif(recalc.soffice_bin() is None, reason="LibreOffice not installed")
def test_libreoffice_recalc_matches_reference():
    d = tempfile.mkdtemp()
    paths, deals = [], []
    for s in range(3):
        a, _ = assumptions.sample_valid(500 + s)
        p = os.path.join(d, "w%d.xlsx" % s)
        workbook.write_xlsx(layout.cells(a), p)
        paths.append(p)
        deals.append(a)
    for a, o in zip(deals, recalc.recalc(paths, os.path.join(d, "out"))):
        ref = reference.compute(a)
        lo = workbook.read_xlsx(o, data_only=True)
        for k in layout.formula_cells(layout.cells(a)):
            assert lo[k] == pytest.approx(ref[k], rel=1e-6, abs=1e-6), k
