"""Recalculate .xlsx files with headless LibreOffice.

A throwaway LibreOffice profile forces "always recalculate on load" for
OOXML files, so the cached values written back are LibreOffice's own.
"""
import os
import shutil
import subprocess
import tempfile

XCU = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="OOXMLRecalcMode" oor:op="fuse"><value>0</value></prop></item>
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="ODFRecalcMode" oor:op="fuse"><value>0</value></prop></item>
</oor:items>
"""


def soffice_bin():
    return shutil.which("soffice") or shutil.which("libreoffice")


def recalc(paths, outdir, batch=40, timeout=600):
    """Recalc each .xlsx in paths; write same-named files into outdir."""
    exe = soffice_bin()
    if not exe:
        raise RuntimeError("LibreOffice (soffice) not found")
    os.makedirs(outdir, exist_ok=True)
    prof = tempfile.mkdtemp(prefix="lo_profile_")
    os.makedirs(os.path.join(prof, "user"), exist_ok=True)
    with open(os.path.join(prof, "user", "registrymodifications.xcu"), "w") as f:
        f.write(XCU)
    try:
        for i in range(0, len(paths), batch):
            chunk = paths[i:i + batch]
            subprocess.run(
                [exe, "-env:UserInstallation=file://" + prof, "--headless", "--norestore",
                 "--calc", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", outdir] + list(chunk),
                check=True, capture_output=True, timeout=timeout)
    finally:
        shutil.rmtree(prof, ignore_errors=True)
    return [os.path.join(outdir, os.path.basename(p)) for p in paths]
