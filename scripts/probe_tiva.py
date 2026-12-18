"""Temporary probe: list OECD TiVA dataflows and their dimensions (deleted after use)."""
import urllib.request, re, sys
H = {"User-Agent": "seasc-dashboard-bot", "Accept": "application/vnd.sdmx.structure+xml;version=2.1"}
def get(u, acc=None):
    h = dict(H); 
    if acc: h["Accept"] = acc
    with urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=120) as r:
        return r.read().decode("utf-8", "replace")
x = get("https://sdmx.oecd.org/public/rest/dataflow/all/all/latest")
flows = re.findall(r'<structure:Dataflow[^>]*id="([^"]+)"[^>]*agencyID="([^"]+)"[^>]*version="([^"]+)"', x)
flows2 = re.findall(r'id="([^"]+)" agencyID="([^"]+)" version="([^"]+)"', x)
names = re.findall(r'<structure:Dataflow ([^>]*)>\s*<common:Name xml:lang="en">([^<]+)', x)
for attrs, nm in names:
    if re.search(r"TIVA|value added|Value Added|TiVA|ICIO|global value", attrs + nm, re.I):
        print(attrs[:200], "|", nm)
for fid in ["DSD_TIVA_MAINSH@DF_MAINSH", "DSD_TIVA_FDDVA@DF_FDDVA"]:
    pass
