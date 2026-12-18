"""Temporary probe of the OECD TiVA 2026 SDMX structure (deleted after use)."""
import urllib.request, re
H = {"User-Agent": "seasc-dashboard-bot", "Accept": "application/vnd.sdmx.structure+xml;version=2.1"}
def get(u, h=H):
    with urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=300) as r:
        return r.read().decode("utf-8", "replace")
for u in ["https://sdmx.oecd.org/sti-public/rest/dataflow/OECD.STI.PIE/DSD_TIVA_MAINSH@DF_MAINSH/1.2?references=all"]:
    try:
        s = get(u); print("URL", u, len(s))
        for m in re.finditer(r"<structure:(Dimension|TimeDimension)\b(.*?)</structure:\1>", s, re.S):
            did = re.search(r'\bid="([^"]+)"', m.group(2)).group(1); pos = re.search(r'position="(\d+)"', m.group(2)); cl = re.search(r'<Ref [^>]*id="(CL_[^"]+)"', m.group(2))
            print(" DIM", pos.group(1) if pos else "", did, cl.group(1) if cl else "")
        for m in re.finditer(r'<structure:Codelist\b([^>]*)>(.*?)</structure:Codelist>', s, re.S):
            cid = re.search(r'\bid="([^"]+)"', m.group(1)).group(1)
            codes = re.findall(r'<structure:Code\b[^>]*\bid="([^"]+)"', m.group(2))
            print(" CL", cid, len(codes), codes[:100])
    except Exception as e: print(u, e)
for k in ["IDN.W.EXGR_FVASH._T.PT_EXGR_T.A", "A.IDN.W.EXGR_FVASH._T"]:
    for host in ["sti-public", "public"]:
        try:
            t = get(f"https://sdmx.oecd.org/{host}/rest/data/OECD.STI.PIE,DSD_TIVA_MAINSH@DF_MAINSH,1.2/{k}?startPeriod=2018&format=csvfilewithlabels", {"User-Agent": "seasc-dashboard-bot", "Accept": "text/csv"})
            print("DATA OK", host, k); print(t[:1200])
        except Exception as e: print("data", host, k, e)
