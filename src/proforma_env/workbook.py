"""Write a cell spec to .xlsx with live formulas, and hash its contents."""
import hashlib
import json

import openpyxl
from openpyxl.styles import Font
from openpyxl.utils.cell import coordinate_from_string, column_index_from_string

from . import layout

BLUE = Font(color="0000FF")
BOLD = Font(bold=True)


def split(key):
    sheet, addr = key.split("!")
    return sheet, addr


def write_xlsx(spec, path):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    ws = {name: wb.create_sheet(name) for name in layout.SHEETS}
    for key, v in spec.items():
        sheet, addr = split(key)
        cell = ws[sheet][addr]
        cell.value = v
        fmt = layout.FORMATS.get(key)
        if fmt:
            cell.number_format = fmt
        if sheet == "Assumptions" and addr.startswith("C") and not (isinstance(v, str) and v.startswith("=")):
            cell.font = BLUE
        if isinstance(v, str) and not v.startswith("=") and v.isupper():
            cell.font = BOLD
    for w in ws.values():
        w.column_dimensions["B"].width = 44
        for col in "CDEFGHI":
            w.column_dimensions[col].width = 14
    wb.save(path)


def content_hash(spec):
    """Hash of every cell's address and value/formula. Stable across saves,
    unlike the .xlsx zip bytes, which carry timestamps."""
    items = sorted((k, repr(v)) for k, v in spec.items())
    return hashlib.sha256(json.dumps(items).encode()).hexdigest()[:16]


def read_xlsx(path, data_only=False):
    """Read a workbook back into {"Sheet!A1": value} (formulas or cached values)."""
    wb = openpyxl.load_workbook(path, data_only=data_only)
    out = {}
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if c.value is not None:
                    out["%s!%s" % (ws.title, c.coordinate)] = c.value
    return out


def addr_rc(addr):
    col, row = coordinate_from_string(addr.replace("$", ""))
    return row, column_index_from_string(col)
