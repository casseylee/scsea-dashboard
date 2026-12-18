"""Temporary probe of OECD TiVA 2026 (deleted after use)."""
import urllib.request, re, collections
def get(u, acc="application/vnd.sdmx.structure+xml;version=2.1"):
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "seasc-dashboard-bot", "Accept": acc}), timeout=180) as r:
        return r.read().decode("utf-8", "replace")
for u in ["https://sdmx.oecd.org/public/rest/dataflow/OECD.STI.PIE/DSD_TIVA_MAINSH@DF_MAINSH/latest?references=all",
          "https://sdmx.oecd.org/public/rest/datastructure/OECD.STI.PIE/DSD_TIVA_MAINSH/latest"]:
    try:
        x = get(u); print("URL", u, len(x))
        print(collections.Counter(re.findall(r"<([\w:]+)", x)).most_common(40))
        for m in re.finditer(r'<[\w:]*Dimension\b[^>]*>', x): print(m.group(0)[:200])
        for m in re.finditer(r'<[\w:]*Codelist\b[^>]*', x): print(m.group(0)[:160])
    except Exception as e: print(u, e)
# small data test: guess key with dots
for key in ["IDN..", "IDN...", "IDN....", "IDN.....", "IDN......"]:
    try:
        t = get(f"https://sdmx.oecd.org/public/rest/data/OECD.STI.PIE,DSD_TIVA_MAINSH@DF_MAINSH,1.2/{key}?startPeriod=2020&endPeriod=2020&format=csvfilewithlabels", "text/csv")
        print("KEY OK", key); print(t[:3000]); break
    except Exception as e: print("key", key, e)
