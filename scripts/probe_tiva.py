"""Temporary probe of OECD TiVA 2026 bulk files (deleted after use)."""
import urllib.request, re, zipfile, io, csv, collections
def get(u, acc="application/vnd.sdmx.structure+xml;version=2.1", raw=False):
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "seasc-dashboard-bot", "Accept": acc}), timeout=600) as r:
        b = r.read(); return b if raw else b.decode("utf-8", "replace")
res = {}
for f in ["DSD_TIVA_MAINSH@DF_MAINSH", "DSD_TIVA_MAINLV@DF_MAINLV", "DSD_TIVA_EXGRVA@DF_EXGRVA", "DSD_TIVA_FDVA@DF_FDVA"]:
    x = get(f"https://sdmx.oecd.org/public/rest/dataflow/OECD.STI.PIE/{f}/latest")
    links = sorted(set(re.findall(r'<common:AnnotationText xml:lang="en">([^|<]+)\|(https://webfs[^<]+)</common:AnnotationText>', x)))
    print(f, len(links)); 
    for n, u in links: print("  ", n, u); res[n] = u
for n in ["EXGR_FVASH-csv-zip", "DEXFVAPSH-csv-zip", "FFD_DVA-csv-zip"]:
    u = res.get(n)
    if not u: continue
    b = get(u, raw=True); z = zipfile.ZipFile(io.BytesIO(b)); print("=====", n, len(b), z.namelist())
    with z.open(z.namelist()[0]) as fh:
        rd = csv.reader(io.TextIOWrapper(fh, "utf-8", errors="replace")); hdr = next(rd); print(hdr)
        rows = [r for _, r in zip(range(400000), rd)]
    for i, h in enumerate(hdr):
        c = collections.Counter(r[i] for r in rows)
        print("  ", h, len(c), list(c)[:25])
    print(rows[:3])
