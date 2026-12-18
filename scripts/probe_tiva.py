"""Temporary probe of OECD TiVA 2026 (deleted after use)."""
import urllib.request, json, re
def get(u, acc):
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "seasc-dashboard-bot", "Accept": acc}), timeout=180) as r:
        return r.read().decode("utf-8", "replace")
x = get("https://sdmx.oecd.org/public/rest/dataflow/OECD.STI.PIE/DSD_TIVA_MAINSH@DF_MAINSH/latest?references=all", "application/vnd.sdmx.structure+xml;version=2.1")
print(len(x)); 
i = x.find("Dimension"); print(x[i-300:i+1500])
for m in re.finditer(r'<(\w+:)?Dimension\b[^>]*>', x): print(m.group(0)[:200])
for m in re.finditer(r'<(\w+:)?Codelist\b[^>]*\bid="([^"]+)"', x): print("CL", m.group(2))
