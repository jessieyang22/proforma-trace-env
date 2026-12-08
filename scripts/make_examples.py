"""Write example files: one recalculated sample workbook, one bugged workbook,
and 5 example tasks per family (data/examples/)."""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))

from proforma_env import recalc, tasks, workbook  # noqa: E402


def main():
    out = os.path.join(ROOT, "data", "examples")
    os.makedirs(out, exist_ok=True)
    ex = []
    for fam, start in [("compute", 1000), ("whatif", 3000), ("find_bug", 5000)]:
        ex += tasks.make_tasks(fam, 5, start_seed=start)
    with open(os.path.join(out, "example_tasks.jsonl"), "w") as f:
        for t in ex:
            f.write(json.dumps(t) + "\n")
    tmp = tempfile.mkdtemp()
    picks = {"sample_deal.xlsx": ex[0], "sample_deal_with_bug.xlsx": ex[10]}
    paths = []
    for name, t in picks.items():
        _, spec = tasks.build_spec(t)
        p = os.path.join(tmp, name)
        workbook.write_xlsx(spec, p)
        paths.append(p)
    for p in recalc.recalc(paths, out):
        print("wrote", os.path.relpath(p, ROOT))
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
