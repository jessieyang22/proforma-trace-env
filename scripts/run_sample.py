"""Sample run: N tasks per family, baseline solvers, verifier scores.

Writes results/sample_run.json, results/sample_run_tasks.csv and prints a summary.
Also converts data/sample_traces/traces.jsonl into tasks.

Usage: python3 scripts/run_sample.py [N]   (needs LibreOffice for recalcs)
"""
import collections
import csv
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))

import openpyxl  # noqa: E402

from proforma_env import baselines, layout, recalc, tasks, trace_to_task, traces, workbook  # noqa: E402


def main(n):
    work = tempfile.mkdtemp(prefix="pf_run_")
    stats = {}
    all_tasks = []
    for fam in ["compute", "whatif", "find_bug"]:
        all_tasks += tasks.make_tasks(fam, n, start_seed={"compute": 1000, "whatif": 3000, "find_bug": 5000}[fam],
                                      stats=stats)

    # traces -> tasks
    tr_path = os.path.join(ROOT, "data", "sample_traces", "traces.jsonl")
    trs = traces.sample_traces()
    traces.write_jsonl(trs, tr_path)
    trace_reports, trace_tasks = [], []
    for t in traces.read_jsonl(tr_path):
        task, rep = trace_to_task.convert(t)
        trace_reports.append(rep)
        if task:
            trace_tasks.append(task)
    with open(os.path.join(ROOT, "data", "sample_traces", "tasks_from_traces.jsonl"), "w") as f:
        for t in trace_tasks:
            f.write(json.dumps(t) + "\n")
    all_tasks += trace_tasks

    # materialize starting workbooks, recalc in LibreOffice so they carry cached values
    src = []
    for t in all_tasks:
        _, spec = tasks.build_spec(t)
        assert workbook.content_hash(spec) == t["workbook_hash"]
        p = os.path.join(work, "in", t["task_id"] + ".xlsx")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        workbook.write_xlsx(spec, p)
        src.append(p)
    rec = dict(zip([t["task_id"] for t in all_tasks], recalc.recalc(src, os.path.join(work, "rc"))))

    # edit + recalc for what-if tasks
    edits = []
    for t in all_tasks:
        if t["family"] == "whatif":
            wb = openpyxl.load_workbook(os.path.join(work, "in", t["task_id"] + ".xlsx"))
            sh, addr = t["input_cell"].split("!")
            wb[sh][addr] = t["new_value"]
            p = os.path.join(work, "ed", t["task_id"] + ".xlsx")
            os.makedirs(os.path.dirname(p), exist_ok=True)
            wb.save(p)
            edits.append(p)
    ed = dict(zip([os.path.basename(p)[:-5] for p in edits], recalc.recalc(edits, os.path.join(work, "edrc"))))

    rows = []
    for t in all_tasks:
        formulas = workbook.read_xlsx(rec[t["task_id"]])
        cached = workbook.read_xlsx(rec[t["task_id"]], data_only=True)
        row = {"task_id": t["task_id"], "family": t["family"], "source": "trace" if "source_trace" in t else "generated"}
        if t["family"] == "find_bug":
            ans = baselines.pattern_break(formulas)
            v = tasks.verify(t, ans)
            row.update({"solver": "pattern_break", "score": v["score"], "cell_ok": v["cell_ok"],
                        "fix_ok": v["fix_ok"], "bug_type": t["bug"]["type"], "bug_cell": t["bug"]["cell"],
                        "answer_cell": ans["cell"],
                        "series_cell": t["bug"].get("where", "series" if layout.is_series(formulas, t["bug"]["cell"]) else "single") == "series",
                        "moves_headline": len(tasks.headline_moves(t)) > 0})
            rows.append(row)
        else:
            ans = baselines.label_lookup(t["instruction"], formulas, cached)
            v = tasks.verify(t, ans)
            rows.append(dict(row, solver="label_lookup", score=v["score"], stale=v.get("stale"),
                             metric=t["metric"], answer=ans["value"], expected=t["verifier"]["expected"]))
            if t["family"] == "whatif":
                c2 = workbook.read_xlsx(ed[t["task_id"]], data_only=True)
                ans2 = baselines.label_lookup(t["instruction"], formulas, c2)
                v2 = tasks.verify(t, ans2)
                rows.append(dict(row, solver="edit_recalc", score=v2["score"], stale=v2.get("stale"),
                                 metric=t["metric"], answer=ans2["value"], expected=t["verifier"]["expected"]))
            # Oracle check: the verifier must accept the reference answer itself
            assert tasks.verify(t, {"value": t["verifier"]["expected"]})["score"] == 1.0

    shutil.rmtree(work, ignore_errors=True)
    summ = collections.defaultdict(lambda: [0, 0.0])
    for r in rows:
        k = (r["source"], r["family"], r["solver"])
        summ[k][0] += 1
        summ[k][1] += r["score"]
    out = {"n_per_family": n, "stats": stats,
           "summary": [{"source": k[0], "family": k[1], "solver": k[2], "n": c, "mean_score": round(s / c, 3)}
                       for k, (c, s) in sorted(summ.items())],
           "trace_reports": trace_reports}

    fb = [r for r in rows if r["family"] == "find_bug" and r["source"] == "generated"]
    by = collections.defaultdict(lambda: [0, 0, 0, 0])
    for r in fb:
        for key in (r["bug_type"], "series" if r["series_cell"] else "single"):
            by[key][0] += 1
            by[key][1] += r["cell_ok"]
            by[key][2] += r["fix_ok"]
            by[key][3] += r["moves_headline"]
    out["find_bug_breakdown"] = {k: {"n": v[0], "cell_found": v[1], "fix_ok": v[2], "moves_headline_metric": v[3]}
                                 for k, v in sorted(by.items())}
    with open(os.path.join(ROOT, "results", "sample_run.json"), "w") as f:
        json.dump(out, f, indent=2)
    keys = sorted({k for r in rows for k in r})
    with open(os.path.join(ROOT, "results", "sample_run_tasks.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, keys)
        w.writeheader()
        w.writerows(rows)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 60)
