# proforma-trace-env

A small traces-to-RL-environment pipeline for spreadsheet agents doing financial modeling. It turns a recorded spreadsheet agent session (a trace) into a reproducible task with a deterministic verifier, using synthetic commercial real estate pro forma workbooks.

It is an independent side project built around the pipeline San Francisco Data describes. It is not affiliated with SF Data. Everything in it is synthetic: no real deal, no real traces, no paid APIs, no logins.

## What SF Data does

San Francisco Data ([sfdata.com](https://sfdata.com), Kearny Street, Financial District, San Francisco) turns production traces into training data for frontier models. Its essay "Production traces and the future of data" (October 1, 2026, by Brandon Guo and Faiz Siddiqi) defines a production trace as "the chronology of AI working on a real task," which "includes the user's request, the context available to the model, its tool calls, and subsequent feedback."

The essay lays out the work as a sequence. First, find the sessions worth learning from. Then turn them into reproducible tasks, which means recovering what the user wanted, "including requirements added through later corrections." Then attach a verifier that "must capture the behavior the user actually needed and resist attempts to exploit the evaluation." The resulting environments are licensed to frontier labs, and the source company can "share in the proceeds." SF Data is starting with coding agents. The essay names "building a financial model" as an example of the work AI is moving toward.

Sources: [sfdata.com](https://sfdata.com) (essay) and [sfdata.com/careers](https://sfdata.com/careers).

## The problem

Coding traces come with natural verifiers like tests and compilers. Spreadsheet traces do not. If a partner's spreadsheet agent answers "the LP IRR is 14.2%," the trace alone can't say whether that's right, and the user's thumbs up is a weak label. Users accept wrong numbers, and they correct right ones.

This repo tries the same trace to task to verifier pipeline on one financial modeling domain, a value-add industrial real estate pro forma, and measures where verification is easy and where it is hard.

## What I built

Code is in `src/proforma_env/`.

1. **Workbook generator** (`assumptions.py`, `layout.py`, `workbook.py`). Writes a five-sheet `.xlsx` with live Excel formulas, built on a common small-bay industrial value-add layout:
   - Assumptions (29 inputs plus calculated lines)
   - 5-year Pro Forma (sources and uses, income, expenses, NOI, debt service, DSCR, cash-on-cash, exit)
   - Debt Schedule (annual amortization, balloon at exit, `PMT`)
   - Waterfall (return of capital, compounding pref, two promote tiers)
   - Returns (levered IRR, equity multiple, LP net cash flows and LP net IRR with `IRR`)

   Each workbook has 227 formula cells. Inputs are drawn from ranges I picked (price is set from a 5.5% to 8% going-in cap, exit cap within 50 bps of it, LTV 50% to 75%, rate 5.5% to 8%, pref 6% to 10%, and so on). Deals with Year 1 DSCR under 1.0x are redrawn. The fund name is "Sample Industrial Fund." No number comes from a real deal.
2. **Reference calculator** (`reference.py`). The whole model again in plain Python, computed from the assumptions with no formula parsing and no cached values. It has its own `PMT` and a bisection `IRR`. Every verifier gets its expected answer from here.
3. **Trace format** (`traces.py`). JSONL, one session per line. The starting workbook state (generator, seed, edits, content hash), then the events in order: request, tool calls (`read_cell`, `read_range`, `write_cell`, `recalc`) with results, answers, and user feedback (`accept` or `correction`). `data/sample_traces/traces.jsonl` has 9 synthetic sessions. Some are right the first time. Some are wrong and corrected: the agent gives the gross IRR when the user meant net of promote, the agent answers a what-if without recalculating, and the agent blames the wrong cell for a bug. In one the user's "correction" is itself wrong, and one is a trivial read-back of an input.
4. **trace_to_task** (`trace_to_task.py`). For each trace it:
   - rebuilds the starting workbook and checks the content hash (drops the trace if it doesn't match),
   - recovers the objective from the request plus every correction (so "What IRR do our investors get?" plus "I need the LP net IRR after the promote" becomes an LP net IRR task),
   - maps it to a family and target, and drops sessions with no verifiable target,
   - attaches a verifier whose answer comes from the reference calculator,
   - audits the trace's own label by checking the answer the user accepted against the reference.
5. **Task families and verifiers** (`tasks.py`, `bugs.py`, `formula.py`):
   - **compute**: levered IRR, equity multiple, Year 1 DSCR, exit value, or LP net IRR. Tolerances are 5 bps on IRRs, 0.005x on ratios, and 0.1% on dollars.
   - **what-if**: change LTV or exit cap and report the new LP net IRR. The starting workbook is unchanged, so the agent has to edit and recalculate. A change is kept only if it moves the answer by at least 4x the tolerance, so repeating the old number can never pass.
   - **find-the-bug**: one injected error, from four types. An off-by-one row reference, a sign flip, a typed-in plug 3% to 10% off, or a wrong year in a growth exponent. Half are put in year-by-year rows and half in single cells. The verifier gives 0.5 for the right cell and 1.0 for the right cell plus a working fix.
6. **Fix verifier hardening.** A proposed fix passes only if it is a formula with references, it doesn't create a circular reference when put back (this stops `=D8` as the "fix" for `Debt Schedule!C11`, since D8 already equals C11), and it matches the original formula on the clean inputs and on 3 randomly perturbed input sets (this stops a typed-in number dressed up as `=6401900+0*C5`). Fixes are evaluated by a small AST-walking evaluator that only allows numbers, cell references, arithmetic, and SUM/MIN/MAX/AVERAGE/PMT, so no agent-supplied text is ever executed.
7. **Baselines** (`baselines.py`). No LLM:
   - `label_lookup` reads the cached value next to the best-matching row label.
   - `edit_recalc` writes the new input, recalculates in LibreOffice, then looks up the label.
   - `pattern_break` flags typed-in numbers outside the Assumptions sheet and formulas that break their row's pattern, like Excel's "inconsistent formula" warning. It proposes the neighbor's formula as the fix.

## How to run

```bash
python3 -m pytest -q tests                  # 21 tests, one uses LibreOffice if installed
python3 scripts/crosscheck.py 200 200       # reference vs LibreOffice headless recalc
python3 scripts/run_sample.py 100           # 100 tasks per family + trace tasks, baselines, scores
python3 scripts/make_examples.py            # example workbooks and tasks in data/examples/
```

`run.sh` runs all four. Python 3 with `openpyxl` and `pytest`. LibreOffice (`soffice`) is used for recalculation. Each recalc uses a throwaway profile set to "always recalculate on load."

## Results

### The reference calculator matches LibreOffice

| Check | Result |
|---|---|
| Clean workbooks, every formula cell | 45,400 of 45,400 cells match (200 workbooks x 227 cells, relative tolerance 1e-6) |
| Bugged workbooks, six headline metrics | 1,196 of 1,200 match (200 workbooks) |

All 4 misses are IRRs in 2 bugged workbooks where the cash flows have a root near -87% or -57%. My bisection finds the root, but LibreOffice's IRR, which starts from a 10% guess, returns `#N/A`. When the bug made a circular reference or a divide by zero, both sides return an error, which I count as a match. Details are in `results/crosscheck.json`.

### Baselines, 100 generated tasks per family

| Family | Solver | Mean score |
|---|---|---|
| compute | label_lookup | 1.00 |
| what-if | label_lookup (ignores the change) | 0.00 |
| what-if | edit_recalc | 1.00 |
| find-the-bug | pattern_break | 0.36 |

Compute is easy on these workbooks because every metric has a clearly labeled row and the file carries cached values. It is a sanity check, not a hard task. What-if separates cleanly. A solver that skips the recalc scores zero, and one that recalcs scores everything. One deal was skipped because no LTV change tried (5 to 15 points) moved its LP net IRR by 20 bps.

### Find-the-bug by type and location

| Bug type | Year-by-year row: cell found / fixed | Single cell: cell found / fixed | Moves no headline metric past tolerance |
|---|---|---|---|
| Off-by-one row | 9 / 9 of 13 | 0 / 0 of 12 | 9 of 25 |
| Sign flip | 9 / 9 of 13 | 0 / 0 of 12 | 5 of 25 |
| Typed-in plug | 13 / 13 of 13 | 10 / 0 of 12 | 13 of 25 |
| Wrong year in exponent | 0 / 0 of 13 | 0 / 0 of 12 | 18 of 25 |
| **All** | **31 / 31 of 52** | **10 / 0 of 48** | **45 of 100** |

The main finding is in the last column. **45 of 100 injected bugs leave all six headline numbers (levered IRR, LP IRR, both multiples, Year 1 DSCR, exit value) within tolerance.** That includes 18 of 25 wrong-year exponent bugs. Those land on small expense lines (G&A, or recoverable expenses that tenants mostly pay back) or on a waterfall hurdle that only matters when profit reaches that tier. A verifier that only checks the final IRR can't tell the broken workbook from the fixed one almost half the time. Grading the cell and an equivalence-checked fix is what makes this family verifiable.

The pattern-break baseline also shows which bugs are easy. It finds typed-in numbers anywhere, and breaks in rows where the other years agree. It finds nothing in single cells (where there's no row to compare against), and nothing in growth rows, because each year's exponent differs on purpose. It also can't propose a fix for a single-cell plug. These are the bugs that need actual model reasoning.

### Traces to tasks

| | Count |
|---|---|
| Sample traces | 9 |
| Workbook rebuilt, hash matches | 9 of 9 |
| Converted to tasks | 8 (4 compute, 2 what-if, 2 find-the-bug) |
| Dropped, no verifiable target ("What's the purchase price?") | 1 |
| Sessions with a user correction | 4 |
| Accepted answer disagrees with the reference | 1 (the user's "lender's memo" DSCR, 1.37x vs 1.25x from the model) |

The correction in `tr-0002` is what turns a vague request into the right target. The `tr-0007` disagreement is the case for verifying against a reference instead of trusting the accepted answer. On the 8 trace tasks, both lookup solvers missed one what-if because the request was phrased "What happens to the LP net IRR if we drop the loan-to-value to 65%?" and they matched the LTV row. Natural phrasing is harder than generated phrasing, even for lookup. `pattern_break` found the sign flip in `tr-0005` and missed the wrong-year bug in `tr-0006`, the same one the traced agent first got wrong.

## What makes a task hard to verify

- **Circular references.** An off-by-one in a balance roll-forward (`=E8-E11` in E11) creates a loop. Excel and LibreOffice show an error, and a naive Python evaluator converges to a number. The evaluator detects cycles and treats those cells as errors. The same check stops fixes that only work by pointing at a downstream cell.
- **Tolerance choice.** Too tight and harmless rounding fails. Too loose and stale answers pass. I used 5 bps on IRR and required every what-if to move the answer by 20 bps or more.
- **Silent bugs.** As above, 45% of real formula errors don't move the headline outputs. Output-only grading under-counts them, so the bug family is graded on the cell and the fix.
- **IRR is not one function.** Different solvers (bisection vs Newton from a 10% guess) disagree when cash flows have several sign changes or a deeply negative root. I report these instead of hiding them.
- **Equivalent fixes.** `=G19+G20+G21` and `=SUM(G19:G21)` are both right. String matching would fail one of them. Evaluating on perturbed inputs accepts both and rejects a disguised constant.
- **Objective drift.** The user's real requirement often shows up only in the correction (net vs gross, recalculated vs cached). A task built from the first request alone grades the wrong thing.

## How it could plug into SF Data's pipeline

- **Ingest.** A partner's spreadsheet-agent traces go into `trace_to_task` in this JSONL shape: a workbook snapshot or reference, then requests, tool calls, answers, and feedback.
- **Select.** Sessions with corrections are tagged high value, and read-backs of inputs are dropped.
- **Reproduce.** The starting workbook is rebuilt and hash-checked, so a task is the same task every time it is served.
- **Verify.** Numeric answers are checked against an independent reference model. Bug fixes are checked for location, equivalence, and loops. For real partner workbooks without a generator, the same verifier shape works with a recalc engine as the reference and the user-accepted final workbook as a cross-check.
- **Audit labels.** Accepted answers that disagree with the reference are flagged before anything is licensed.

Financial modeling looks like a natural next domain after coding because the verifiers can be built the same way as unit tests, as long as the reference model is independent of the workbook being graded.

## Limits

- **Synthetic everything.** The workbooks, traces, and corrections are generated. Real partner traces would bring messier workbooks, many more layouts, and requests that don't map cleanly to one metric.
- **One template family.** Real pro formas vary a lot. A reference calculator per layout doesn't scale on its own. For partner workbooks, the reference would need to be a recalc engine plus invariants (sources equal uses, the balance rolls forward, the waterfall sums to total distributions).
- **The waterfall is simplified.** It works on a whole-deal basis with compounding hurdles. LPs get all operating cash flow, and the promote comes out at exit. Real waterfalls track year-by-year hurdles and GP co-invest.
- **The baselines are deliberately simple.** They show the tasks are solvable and the verifiers separate right from wrong. They are not a measure of any model.
- **The intent parser is rule-based.** It handles the sample phrasings and will miss others.

## Layout

```
src/proforma_env/assumptions.py   random deal inputs (seeded)
src/proforma_env/layout.py        cell-by-cell workbook spec with Excel formulas
src/proforma_env/workbook.py      write/read .xlsx, content hash
src/proforma_env/reference.py     independent pure-Python model (PMT, IRR, waterfall)
src/proforma_env/formula.py       safe formula evaluator, relative forms, fill-right
src/proforma_env/bugs.py          bug injection (4 types)
src/proforma_env/tasks.py         task families, verifiers, fix equivalence
src/proforma_env/traces.py        trace format + 9 sample traces
src/proforma_env/trace_to_task.py trace -> task conversion and label audit
src/proforma_env/baselines.py     label_lookup, pattern_break
src/proforma_env/recalc.py        LibreOffice headless recalc
scripts/                          crosscheck, sample run, examples
data/sample_traces/               traces.jsonl, tasks_from_traces.jsonl
data/examples/                    sample workbooks (clean and bugged), example tasks
results/                          crosscheck.json, sample_run.json, sample_run_tasks.csv
```

MIT licensed.
