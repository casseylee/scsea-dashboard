"""Temporary probe of OECD TiVA 2026 data queries (deleted after use)."""
import urllib.request
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "seasc-dashboard-bot", "Accept": "text/csv"}), timeout=300) as r:
        return r.read().decode("utf-8", "replace")
tests = [("DSD_TIVA_MAINSH@DF_MAINSH", "EXGR_FVA_PSH.IDN+SGP._T.W.."), ("DSD_TIVA_MAINSH@DF_MAINSH", "EXGR_FVA_PSH+FEXGR_DVA_PSH+EXGR_DVA_PSH.IDN._T.W.."),
         ("DSD_TIVA_MAINSH@DF_MAINSH", ".IDN._T.W.."), ("DSD_TIVA_MAINLV@DF_MAINLV", "FFD_DVA.IDN._T.CHN+USA+JPN.."), ("DSD_TIVA_MAINLV@DF_MAINLV", "FFD_DVA.IDN._T..USD_EXC.")]
for f, k in tests:
    try:
        t = get(f"https://sdmx.oecd.org/public/rest/data/OECD.STI.PIE,{f},1.2/{k}?startPeriod=2019&endPeriod=2020&dimensionAtObservation=AllDimensions&format=csvfilewithlabels")
        lines = t.splitlines(); print("OK", f, k, len(lines)); print("\n".join(lines[:6])[:2500])
        if k.startswith(".IDN"):
            import csv, io, collections
            rd = list(csv.DictReader(io.StringIO(t))); print(collections.Counter((r["MEASURE"], r.get("Measure", ""), r["UNIT_MEASURE"]) for r in rd))
    except Exception as e: print("ERR", f, k, e)
