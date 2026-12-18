"""Temporary probe of OECD TiVA 2026 structure (deleted after use)."""
import urllib.request, re
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "seasc-dashboard-bot", "Accept": "application/vnd.sdmx.structure+xml;version=2.1"}), timeout=180) as r:
        return r.read().decode("utf-8", "replace")
for d in ["DSD_TIVA_MAINSH", "DSD_TIVA_EXGRVA", "DSD_TIVA_FDVA"]:
    s = get(f"https://sdmx.oecd.org/public/rest/dataflow/OECD.STI.PIE/{d}@DF_{d.split('_',2)[2]}/latest?references=all")
    dims = []
    for m in re.finditer(r"<structure:(Dimension|TimeDimension)\b([^>]*)>(.*?)</structure:\1>", s, re.S):
        did = re.search(r'\bid="([^"]+)"', m.group(2)).group(1); pos = re.search(r'position="(\d+)"', m.group(2))
        cl = re.search(r'<Ref[^>]*id="(CL_[^"]+)"', m.group(3))
        dims.append((pos.group(1) if pos else "?", did, cl.group(1) if cl else None))
    print("=====", d, dims)
    for m in re.finditer(r'<structure:Codelist\b([^>]*)>(.*?)</structure:Codelist>', s, re.S):
        cid = re.search(r'\bid="([^"]+)"', m.group(1)).group(1)
        codes = re.findall(r'<structure:Code\b[^>]*\bid="([^"]+)"[^>]*>\s*<common:Name xml:lang="en">([^<]+)', m.group(2))
        if "AREA" in cid or "REF" in cid or "COUNTERPART" in cid:
            print(" ", cid, len(codes), [c for c, _ in codes if c in ("IDN","SGP","MYS","THA","VNM","PHL","BRN","KHM","LAO","MMR","TLS","TWN","CHN","USA","W","WLD","EU27_2020","ASEAN")])
        else:
            print(" ", cid, len(codes), codes[:80])
