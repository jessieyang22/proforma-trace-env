"""Turn a spreadsheet-agent trace into a reproducible, verifiable task.

Steps for each trace:
 1. Rebuild the starting workbook (generator + seed + edits) and check its
    content hash. A trace whose workbook can't be rebuilt is dropped.
 2. Recover the objective from the request plus every user correction
    (corrections often add the real requirement, e.g. "net of promote").
 3. Map the objective to a task family and target (metric, what-if input,
    or the edited cell for find-the-bug). Sessions with no verifiable
    target (e.g. reading an input back) are dropped as low value.
 4. Attach the verifier. Its expected answer comes from the reference
    calculator, not from the trace.
 5. Audit the trace's own label: does the answer the user accepted agree
    with the reference? Disagreements are flagged, not trusted.
"""
import re

from . import layout, reference, tasks, workbook
from .assumptions import sample_valid

METRIC_PATTERNS = [   # first match wins, checked against request + corrections
    ("lp_irr", r"\b(lp|investor)s?\b.*\b(net|after (the )?promote)\b|\bnet\b.*\birr\b|\blp net irr\b"),
    ("lp_multiple", r"\blp\b.*\bmultiple\b"),
    ("levered_irr", r"\birr\b"),
    ("equity_multiple", r"\b(equity )?multiple\b|\bmoic\b"),
    ("y1_dscr", r"\bdscr\b|debt service coverage"),
    ("exit_value", r"\bexit value\b|\bgross sale price\b|\bsale price\b"),
]
WHATIF_PATTERNS = {
    "ltv": r"(?:loan[- ]to[- ]value|\bltv\b)\D{0,30}?(\d+(?:\.\d+)?)\s*%",
    "exit_cap": r"(?:exit\D{0,15}?)(\d+(?:\.\d+)?)\s*%\s*cap|exit cap(?: rate)?\D{0,30}?(\d+(?:\.\d+)?)\s*%",
}
BUG_WORDS = r"\b(broken|bug|error|wrong formula|formula error|off)\b"


def objective_text(trace):
    req = [e["text"] for e in trace["events"] if e["type"] == "request"]
    cor = [e["text"] for e in trace["events"] if e["type"] == "feedback" and e.get("kind") == "correction"]
    return req[0] if req else "", cor


def parse_metric(text):
    t = text.lower()
    for name, pat in METRIC_PATTERNS:
        if re.search(pat, t):
            return name
    return None


def parse_whatif(text):
    t = text.lower()
    for param, pat in WHATIF_PATTERNS.items():
        m = re.search(pat, t)
        if m:
            val = next(g for g in m.groups() if g)
            return param, round(float(val) / 100, 6)
    return None, None


def final_answer(trace):
    ans = [e for e in trace["events"] if e["type"] == "answer"]
    return ans[-1] if ans else None


def convert(trace):
    """Returns (task or None, report dict)."""
    rep = {"trace_id": trace["trace_id"]}
    wb = trace["workbook"]
    a, used = sample_valid(wb["seed"])
    spec = dict(layout.cells(a))
    for e in wb["edits"]:
        spec[e["cell"]] = e["value"]
    rep["reproducible"] = workbook.content_hash(spec) == wb["content_hash"]
    if not rep["reproducible"]:
        rep["dropped"] = "workbook hash mismatch"
        return None, rep

    req, corrections = objective_text(trace)
    full = " ".join([req] + corrections)
    rep["corrections"] = len(corrections)
    clean = layout.cells(a)
    changed = [e["cell"] for e in wb["edits"] if clean.get(e["cell"]) != e["value"]]

    if re.search(BUG_WORDS, full.lower()) and len(changed) == 1:
        cell = changed[0]
        bug = {"type": "from_trace", "cell": cell, "original": clean[cell], "bugged": spec[cell]}
        task = {"family": "find_bug", "seed": used, "bug": bug,
                "instruction": req + " Name the cell and give the corrected formula.",
                "answer_schema": {"cell": "string", "fix": "formula string starting with ="},
                "verifier": {"type": "find_bug", "cell": cell},
                "workbook_hash": workbook.content_hash(spec)}
        fa = final_answer(trace)
        rep["label_agrees"] = bool(fa) and tasks.verify(task, {"cell": fa.get("cell"), "fix": fa.get("fix")})["score"] == 1.0
    else:
        param, new = parse_whatif(full)
        metric = parse_metric(full)
        if metric is None:
            rep["dropped"] = "no verifiable target (not a model output)"
            return None, rep
        if param:
            want = reference.compute(dict(a, **{param: new}))["metric:" + metric]
            task = {"family": "whatif", "seed": used, "metric": metric, "param": param,
                    "old_value": a[param], "new_value": new, "input_cell": layout.WHATIF_INPUTS[param],
                    "verifier": {"type": "numeric", "metric": metric, "expected": want,
                                 "tol": tasks.TOL[metric],
                                 "stale_value": reference.compute(a)["metric:" + metric]}}
        else:
            want = reference.compute(a)["metric:" + metric]
            task = {"family": "compute", "seed": used, "metric": metric,
                    "verifier": {"type": "numeric", "metric": metric, "expected": want,
                                 "tol": tasks.TOL[metric]}}
        instr = req
        if corrections:
            instr += " (Clarified by the user: " + " ".join(corrections) + ")"
        task.update({"instruction": instr + " Reply with a number; IRRs as decimals.",
                     "answer_schema": {"value": "number"},
                     "workbook_hash": workbook.content_hash(spec)})
        fa = final_answer(trace)
        rep["label_agrees"] = bool(fa) and tasks.within(metric, fa.get("value"), want)
        if not rep["label_agrees"] and fa is not None:
            rep["label_note"] = "accepted answer %.4f vs reference %.4f" % (fa.get("value"), want)
    task["task_id"] = "from-" + trace["trace_id"]
    task["source_trace"] = trace["trace_id"]
    rep["family"] = task["family"]
    rep["target"] = task.get("metric") or task["bug"]["cell"]
    # training value: corrected sessions carry the most signal
    rep["value_tier"] = "high" if corrections else "normal"
    return task, rep
