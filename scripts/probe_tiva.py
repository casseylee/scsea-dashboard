"""Temporary probe of OECD TiVA 2026 (deleted after use)."""
import urllib.request, re
def get(u, acc="application/vnd.sdmx.structure+xml;version=2.1"):
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "seasc-dashboard-bot", "Accept": acc}), timeout=180) as r:
        return r.read().decode("utf-8", "replace")
x = get("https://sdmx.oecd.org/public/rest/dataflow/OECD.STI.PIE/DSD_TIVA_MAINSH@DF_MAINSH/latest")
for m in re.finditer(r'<Ref\b[^>]*>', x): print(m.group(0))
i = x.find("<structure:Dataflow"); print(x[i:i+2500])
# try DSD with refs
for ref in re.findall(r'<Ref [^>]*class="DataStructure"[^>]*>', x):
    ag = re.search(r'agencyID="([^"]+)"', ref).group(1); did = re.search(r'\bid="([^"]+)"', ref).group(1); ver = re.search(r'version="([^"]+)"', ref).group(1)
    s = get(f"https://sdmx.oecd.org/public/rest/datastructure/{ag}/{did}/{ver}?references=children")
    print("DSD", ag, did, ver, len(s))
    for m in re.finditer(r'<structure:(Dimension|TimeDimension)\b(.*?)</structure:\1>', s, re.S):
        dimid = re.search(r'\bid="([^"]+)"', m.group(2)).group(1); pos = re.search(r'position="(\d+)"', m.group(2)); cl = re.search(r'<Ref [^>]*id="(CL_[^"]+)"', m.group(2))
        print(" DIM", pos.group(1) if pos else "", dimid, cl.group(1) if cl else "")
    for m in re.finditer(r'<structure:Codelist\b([^>]*)>(.*?)</structure:Codelist>', s, re.S):
        cid = re.search(r'\bid="([^"]+)"', m.group(1)).group(1)
        codes = re.findall(r'<structure:Code\b[^>]*\bid="([^"]+)"[^>]*>(?:\s*<common:Annotations>.*?</common:Annotations>)?\s*<common:Name xml:lang="en">([^<]+)', m.group(2), re.S)
        if len(codes) > 150: print(" CL", cid, len(codes), [c for c, _ in codes if c in ("IDN","SGP","MYS","THA","VNM","PHL","BRN","KHM","LAO","MMR","TLS","TWN","CHN","USA","W","WXD","EU27_2020","ASEAN","_T","DXD")])
        else: print(" CL", cid, len(codes), codes[:90])
