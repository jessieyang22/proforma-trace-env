"""Small helpers for the Excel formula subset this workbook uses.

- evaluate(): evaluates one formula given values for the cells it references.
  The find-the-bug verifier uses it to check a proposed fix. Supports + - * / ^,
  parentheses, SUM, MIN, MAX, AVERAGE, PMT. Note: Python's ** binds tighter
  than unary minus, the reverse of Excel, so "-x^2" differs. The workbook
  never writes that pattern.
- relative(): rewrites a formula in R1C1-style relative form, for the
  pattern-break baseline.
- shift(): copies a formula across columns (like Excel fill right).
"""
import ast
import re

from openpyxl.utils.cell import column_index_from_string, get_column_letter

REF = re.compile(
    r"(?:(?:'(?P<qs>[^']+)'|(?P<us>[A-Za-z_][A-Za-z0-9_]*))!)?"
    r"(?P<a>\$?[A-Z]{1,3}\$?\d+)(?::(?P<b>\$?[A-Z]{1,3}\$?\d+))?(?![A-Za-z0-9_(])")
CELL = re.compile(r"(\$?)([A-Z]{1,3})(\$?)(\d+)")


def parse_cell(s):
    m = CELL.fullmatch(s)
    return m.group(1) == "$", column_index_from_string(m.group(2)), m.group(3) == "$", int(m.group(4))


def fmt_cell(cabs, col, rabs, row):
    return "%s%s%s%d" % ("$" if cabs else "", get_column_letter(col), "$" if rabs else "", row)


def refs(formula, host_sheet):
    """List of (sheet, start, end_or_None, match span)."""
    out = []
    for m in REF.finditer(formula):
        sheet = m.group("qs") or m.group("us") or host_sheet
        out.append((sheet, m.group("a"), m.group("b"), m.span()))
    return out


def _expand(a, b):
    _, c1, _, r1 = parse_cell(a)
    _, c2, _, r2 = parse_cell(b)
    return ["%s%d" % (get_column_letter(c), r) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]


def _flat(args):
    out = []
    for x in args:
        if isinstance(x, list):
            out.extend(_flat(x))
        else:
            out.append(x)
    return out


def _pmt(rate, nper, pv, fv=0, typ=0):
    if rate == 0:
        return -(pv + fv) / nper
    f = (1 + rate) ** nper
    return -(rate * (pv * f + fv)) / ((1 + rate * typ) * (f - 1))


FUNCS = {
    "SUM": lambda *a: sum(x for x in _flat(a) if isinstance(x, (int, float))),
    "MIN": lambda *a: min(_flat(a)),
    "MAX": lambda *a: max(_flat(a)),
    "AVERAGE": lambda *a: (lambda xs: sum(xs) / len(xs))([x for x in _flat(a) if isinstance(x, (int, float))]),
    "PMT": _pmt,
}


def evaluate(formula, host_sheet, values):
    """values: {"Sheet!A1": number}. Missing cells count as 0 (as in Excel)."""
    if not (isinstance(formula, str) and formula.startswith("=")):
        return formula
    body = formula[1:]
    parts, last = [], 0
    env = dict(FUNCS)
    for i, (sheet, a, b, (s, e)) in enumerate(refs(body, host_sheet)):
        parts.append(body[last:s])
        name = "_r%d" % i
        if b:
            env[name] = [_num(values.get("%s!%s" % (sheet, k))) for k in _expand(a.replace("$", ""), b.replace("$", ""))]
        else:
            env[name] = _num(values.get("%s!%s" % (sheet, a.replace("$", ""))))
        parts.append(name)
        last = e
    parts.append(body[last:])
    expr = "".join(parts).replace("^", "**")
    return _safe_eval(expr, env, formula)


_BIN = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b, ast.Pow: lambda a, b: _pow(a, b)}


def _pow(a, b):
    if abs(b) > 100:
        raise ValueError("exponent too large")
    return a ** b


def _safe_eval(expr, env, original):
    """Walk the AST and allow only numbers, known names, + - * / **, and FUNCS.
    Agent-supplied fixes are untrusted, so nothing else is ever executed."""
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        raise ValueError("unsupported formula: " + original)

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.Name) and n.id in env and n.id not in FUNCS:
            return env[n.id]
        if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
            return _BIN[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            x = ev(n.operand)
            return -x if isinstance(n.op, ast.USub) else x
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCS
                and not n.keywords):
            return FUNCS[n.func.id](*[ev(a) for a in n.args])
        raise ValueError("unsupported formula: " + original)

    return ev(tree)


def _num(x):
    return x if isinstance(x, (int, float)) else 0.0


def relative(formula, host):
    """'=D24-D31' at D34 -> '=R[-10]C[0]-R[-3]C[0]'; $-anchored parts stay absolute."""
    if not (isinstance(formula, str) and formula.startswith("=")):
        return ("CONST",)
    hsheet, haddr = host.split("!")
    _, hc, _, hr = parse_cell(haddr)

    def one(cell):
        cabs, c, rabs, r = parse_cell(cell)
        rs = "R%d" % r if rabs else "R[%d]" % (r - hr)
        cs = "C%d" % c if cabs else "C[%d]" % (c - hc)
        return rs + cs

    out, last = [], 0
    body = formula
    for sheet, a, b, (s, e) in refs(body, hsheet):
        out.append(body[last:s])
        txt = ("%s!" % sheet if sheet != hsheet else "") + one(a) + (":" + one(b) if b else "")
        out.append(txt)
        last = e
    out.append(body[last:])
    return "".join(out)


def shift(formula, host_sheet, dcol, drow=0):
    """Move non-$ references by dcol columns and drow rows."""
    def one(cell):
        cabs, c, rabs, r = parse_cell(cell)
        return fmt_cell(cabs, c if cabs else c + dcol, rabs, r if rabs else r + drow)

    out, last = [], 0
    for m in REF.finditer(formula):
        out.append(formula[last:m.start()])
        pre = ""
        if m.group("qs"):
            pre = "'%s'!" % m.group("qs")
        elif m.group("us"):
            pre = "%s!" % m.group("us")
        out.append(pre + one(m.group("a")) + (":" + one(m.group("b")) if m.group("b") else ""))
        last = m.end()
    out.append(formula[last:])
    return "".join(out)


def norm_cell(s):
    """'pro forma'!$e$28 / Pro Forma!E28 -> 'Pro Forma!E28' (sheet case kept from known names)."""
    if not s:
        return None
    s = s.strip().replace("$", "").replace("'", "")
    if "!" not in s:
        return None
    sheet, addr = s.rsplit("!", 1)
    from .layout import SHEETS
    for name in SHEETS:
        if name.lower() == sheet.strip().lower():
            sheet = name
    return "%s!%s" % (sheet.strip(), addr.strip().upper())
