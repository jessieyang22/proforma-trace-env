"""Trace format (JSONL, one session per line) and synthetic sample traces.

A trace is the chronology of a spreadsheet agent working on one request:

{
  "trace_id": "tr-0001",
  "schema": "spreadsheet-agent-trace/v0",
  "source": {"partner": "...", "surface": "excel-add-in"},
  "workbook": {                       # state at session start
    "generator": "proforma_env", "seed": 2001,
    "edits": [{"cell": "Pro Forma!F28", "value": "=..."}],   # on top of the generated file
    "content_hash": "..."            # hash of every cell after edits
  },
  "events": [
    {"i": 0, "role": "user",  "type": "request",   "text": "..."},
    {"i": 1, "role": "agent", "type": "tool_call", "tool": "read_range", "args": {...}, "result": {...}},
    {"i": 2, "role": "agent", "type": "tool_call", "tool": "write_cell", "args": {"cell": "...", "value": ...}},
    {"i": 3, "role": "agent", "type": "tool_call", "tool": "recalc", "args": {}},
    {"i": 4, "role": "agent", "type": "answer",    "text": "...", "value": 0.1234, "cell": null, "fix": null},
    {"i": 5, "role": "user",  "type": "feedback",  "kind": "accept" | "correction", "text": "...", "value": null}
  ]
}

The sample traces below are synthetic. Values in tool results come from
the reference calculator, so they match what the workbook shows.
"""
import json
import random

from . import bugs, layout, reference, workbook
from .assumptions import sample_valid


def _wb(seed, edits=()):
    a, used = sample_valid(seed)
    spec = dict(layout.cells(a))
    for e in edits:
        spec[e["cell"]] = e["value"]
    return a, used, {"generator": "proforma_env", "seed": used, "edits": list(edits),
                     "content_hash": workbook.content_hash(spec)}


def _read(key, ref, spec):
    return {"cell": key, "label": spec.get(key.split("!")[0] + "!B" + key.split("!")[1][1:]),
            "value": ref.get(key)}


class _T:
    def __init__(self, tid, wb):
        self.d = {"trace_id": tid, "schema": "spreadsheet-agent-trace/v0",
                  "source": {"partner": "example-partner", "surface": "excel-add-in"},
                  "workbook": wb, "events": []}

    def ev(self, **kw):
        kw = dict(i=len(self.d["events"]), **kw)
        self.d["events"].append(kw)
        return self


def sample_traces():
    out = []
    pct = lambda x: "%.1f%%" % (100 * x)

    # 1. compute LP net IRR, right first time
    a, s, wb = _wb(2001)
    r, spec = reference.compute(a), layout.cells(a)
    t = _T("tr-0001", wb)
    t.ev(role="user", type="request", text="What's the LP net IRR on this deal after the GP promote?")
    t.ev(role="agent", type="tool_call", tool="read_cell", args={"cell": "Returns!C27"},
         result=_read("Returns!C27", r, spec))
    t.ev(role="agent", type="answer", text="LP net IRR after promote is %s." % pct(r["metric:lp_irr"]),
         value=round(r["metric:lp_irr"], 4))
    t.ev(role="user", type="feedback", kind="accept", text="thanks")
    out.append(t.d)

    # 2. compute: agent gives the gross IRR, user corrects to net of promote
    a, s, wb = _wb(2002)
    r, spec = reference.compute(a), layout.cells(a)
    t = _T("tr-0002", wb)
    t.ev(role="user", type="request", text="What IRR do our investors get on this one?")
    t.ev(role="agent", type="tool_call", tool="read_cell", args={"cell": "Returns!C14"},
         result=_read("Returns!C14", r, spec))
    t.ev(role="agent", type="answer", text="Levered IRR is %s." % pct(r["metric:levered_irr"]),
         value=round(r["metric:levered_irr"], 4))
    t.ev(role="user", type="feedback", kind="correction",
         text="That's the deal-level number. I need the LP net IRR after the promote.")
    t.ev(role="agent", type="tool_call", tool="read_cell", args={"cell": "Returns!C27"},
         result=_read("Returns!C27", r, spec))
    t.ev(role="agent", type="answer", text="LP net IRR after promote is %s." % pct(r["metric:lp_irr"]),
         value=round(r["metric:lp_irr"], 4))
    t.ev(role="user", type="feedback", kind="accept", text="perfect")
    out.append(t.d)

    # 3. what-if exit cap: agent forgets to recalc, user catches the stale number
    a, s, wb = _wb(2003)
    r = reference.compute(a)
    new = round(a["exit_cap"] + 0.005, 4)
    b = dict(a, exit_cap=new)
    rb = reference.compute(b)
    t = _T("tr-0003", wb)
    t.ev(role="user", type="request",
         text="If we exit at a %.2f%% cap instead, what's the LP net IRR?" % (100 * new))
    t.ev(role="agent", type="tool_call", tool="write_cell", args={"cell": "Assumptions!C50", "value": new})
    t.ev(role="agent", type="tool_call", tool="read_cell", args={"cell": "Returns!C27"},
         result={"cell": "Returns!C27", "value": r["metric:lp_irr"], "note": "cached, not recalculated"})
    t.ev(role="agent", type="answer", text="LP net IRR would be %s." % pct(r["metric:lp_irr"]),
         value=round(r["metric:lp_irr"], 4))
    t.ev(role="user", type="feedback", kind="correction",
         text="That's the same as before. Did it recalc?")
    t.ev(role="agent", type="tool_call", tool="recalc", args={})
    t.ev(role="agent", type="tool_call", tool="read_cell", args={"cell": "Returns!C27"},
         result={"cell": "Returns!C27", "value": rb["metric:lp_irr"]})
    t.ev(role="agent", type="answer", text="After recalculating, LP net IRR is %s." % pct(rb["metric:lp_irr"]),
         value=round(rb["metric:lp_irr"], 4))
    t.ev(role="user", type="feedback", kind="accept", text="ok makes sense")
    out.append(t.d)

    # 4. what-if LTV, right first time
    a, s, wb = _wb(2004)
    new = round(max(0.40, a["ltv"] - 0.10), 4)
    rb = reference.compute(dict(a, ltv=new))
    t = _T("tr-0004", wb)
    t.ev(role="user", type="request",
         text="What happens to the LP net IRR if we drop the loan-to-value to %.0f%%?" % (100 * new))
    t.ev(role="agent", type="tool_call", tool="write_cell", args={"cell": "Assumptions!C29", "value": new})
    t.ev(role="agent", type="tool_call", tool="recalc", args={})
    t.ev(role="agent", type="tool_call", tool="read_cell", args={"cell": "Returns!C27"},
         result={"cell": "Returns!C27", "value": rb["metric:lp_irr"]})
    t.ev(role="agent", type="answer", text="LP net IRR moves to %s." % pct(rb["metric:lp_irr"]),
         value=round(rb["metric:lp_irr"], 4))
    t.ev(role="user", type="feedback", kind="accept", text="great")
    out.append(t.d)

    # 5. find-the-bug, sign flip, found first time
    a0, _ = sample_valid(2005)
    spec0 = layout.cells(a0)
    bugged = spec0["Pro Forma!F20"].replace("=-", "=", 1)
    a, s, wb = _wb(2005, [{"cell": "Pro Forma!F20", "value": bugged}])
    t = _T("tr-0005", wb)
    t.ev(role="user", type="request", text="Year 3 NOI jumps way up and I don't believe it. Can you find the broken formula?")
    t.ev(role="agent", type="tool_call", tool="read_range", args={"range": "Pro Forma!D20:H20"},
         result={"formulas": {c: (bugged if c == "F" else spec0["Pro Forma!%s20" % c]) for c in "DEFGH"}})
    t.ev(role="agent", type="answer", text="Pro Forma!F20 adds vacancy instead of subtracting it.",
         cell="Pro Forma!F20", fix=spec0["Pro Forma!F20"])
    t.ev(role="user", type="feedback", kind="accept", text="yep that was it")
    out.append(t.d)

    # 6. find-the-bug, wrong year in an exponent; agent blames the wrong cell
    a0, _ = sample_valid(2006)
    spec0 = layout.cells(a0)
    orig = spec0["Pro Forma!G29"]
    bugged = orig.replace("^3", "^4")
    a, s, wb = _wb(2006, [{"cell": "Pro Forma!G29", "value": bugged}])
    t = _T("tr-0006", wb)
    t.ev(role="user", type="request", text="G&A looks off in the out years. Is there a formula error somewhere?")
    t.ev(role="agent", type="tool_call", tool="read_range", args={"range": "Pro Forma!D29:H29"},
         result={"formulas": {c: (bugged if c == "G" else spec0["Pro Forma!%s29" % c]) for c in "DEFGH"}})
    t.ev(role="agent", type="answer", text="Pro Forma!H29 should use ^5 for Year 5.",
         cell="Pro Forma!H29", fix=spec0["Pro Forma!H29"].replace("^4", "^5"))
    t.ev(role="user", type="feedback", kind="correction",
         text="No, Year 5 is right since Year 1 has no growth. It's Year 4 that uses the wrong year.")
    t.ev(role="agent", type="answer", text="Pro Forma!G29 uses ^4 where it should be ^3.",
         cell="Pro Forma!G29", fix=orig)
    t.ev(role="user", type="feedback", kind="accept", text="thanks")
    out.append(t.d)

    # 7. compute Year 1 DSCR; user "corrects" with a number that is itself wrong
    a, s, wb = _wb(2007)
    r, spec = reference.compute(a), layout.cells(a)
    t = _T("tr-0007", wb)
    t.ev(role="user", type="request", text="What's the Year 1 DSCR?")
    t.ev(role="agent", type="tool_call", tool="read_cell", args={"cell": "Returns!C17"},
         result=_read("Returns!C17", r, spec))
    t.ev(role="agent", type="answer", text="Year 1 DSCR is %.2fx." % r["metric:y1_dscr"],
         value=round(r["metric:y1_dscr"], 2))
    t.ev(role="user", type="feedback", kind="correction",
         text="Lender's memo says %.2fx, use that." % (r["metric:y1_dscr"] + 0.12),
         value=round(r["metric:y1_dscr"] + 0.12, 2))
    t.ev(role="agent", type="answer", text="Noted, %.2fx." % (r["metric:y1_dscr"] + 0.12),
         value=round(r["metric:y1_dscr"] + 0.12, 2))
    t.ev(role="user", type="feedback", kind="accept", text="ok")
    out.append(t.d)

    # 8. trivial lookup of an input (low training value)
    a, s, wb = _wb(2008)
    r, spec = reference.compute(a), layout.cells(a)
    t = _T("tr-0008", wb)
    t.ev(role="user", type="request", text="What's the purchase price?")
    t.ev(role="agent", type="tool_call", tool="read_cell", args={"cell": "Assumptions!C8"},
         result=_read("Assumptions!C8", r, spec))
    t.ev(role="agent", type="answer", text="$%s" % format(round(r["Assumptions!C8"]), ","),
         value=r["Assumptions!C8"])
    t.ev(role="user", type="feedback", kind="accept", text="ty")
    out.append(t.d)

    # 9. exit value, right first time
    a, s, wb = _wb(2009)
    r, spec = reference.compute(a), layout.cells(a)
    t = _T("tr-0009", wb)
    t.ev(role="user", type="request", text="What's our exit value, gross sale price before costs?")
    t.ev(role="agent", type="tool_call", tool="read_cell", args={"cell": "Pro Forma!H51"},
         result=_read("Pro Forma!H51", r, spec))
    t.ev(role="agent", type="answer", text="About $%s." % format(round(r["metric:exit_value"]), ","),
         value=round(r["metric:exit_value"]))
    t.ev(role="user", type="feedback", kind="accept", text="thanks")
    out.append(t.d)
    return out


def write_jsonl(traces, path):
    with open(path, "w") as f:
        for t in traces:
            f.write(json.dumps(t) + "\n")


def read_jsonl(path):
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]
