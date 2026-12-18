"""Temporary probe of OECD TiVA 2026 (deleted after use)."""
import urllib.request, csv, io, collections
B = "https://sdmx.oecd.org/public/rest/data/OECD.STI.PIE,{f},1.2/all?startPeriod=2020&endPeriod=2020&format=csvfilewithlabels"
for f, n in [("DSD_TIVA_MAINSH@DF_MAINSH", 3_000_000), ("DSD_TIVA_EXGRVA@DF_EXGRVA", 400_000), ("DSD_TIVA_FDVA@DF_FDVA", 400_000)]:
    try:
        r = urllib.request.urlopen(urllib.request.Request(B.format(f=f), headers={"User-Agent": "seasc-dashboard-bot"}), timeout=300)
        txt = r.read(n).decode("utf-8", "replace")
        rows = list(csv.reader(io.StringIO(txt)))[:-1]
        print("=====", f, "header:", rows[0])
        for row in rows[1:4]: print("  ", row)
        for i, h in enumerate(rows[0]):
            vals = collections.Counter(row[i] for row in rows[1:] if len(row) > i)
            if 1 < len(vals) < 120: print(" ", h, len(vals), list(vals)[:120])
    except Exception as e:
        print(f, "error", e)
