"""Temporary probe of OECD TiVA 2026 structure (deleted after use)."""
import urllib.request, re
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "seasc-dashboard-bot", "Accept": "application/vnd.sdmx.structure+json;version=1.0"}), timeout=180) as r:
        return r.read().decode("utf-8", "replace")
import json
for f in ["DSD_TIVA_MAINSH@DF_MAINSH", "DSD_TIVA_EXGRVA@DF_EXGRVA"]:
    s = json.loads(get(f"https://sdmx.oecd.org/public/rest/dataflow/OECD.STI.PIE/{f}/latest?references=all"))
    data = s.get("data", s)
    dsds = data.get("dataStructures", [])
    cls = {c["id"]: c for c in data.get("codelists", [])}
    for d in dsds:
        dl = d["dataStructureComponents"]["dimensionList"]
        for dim in dl.get("dimensions", []):
            ref = dim.get("localRepresentation", {}).get("enumeration", "")
            cid = ref.split("(")[0].split(":")[-1] if ref else ""
            cl = cls.get(cid, {})
            codes = [(c["id"], (c.get("names") or {}).get("en", c.get("name", ""))) for c in cl.get("codes", [])]
            sea = [c for c, _ in codes if c in ("IDN","SGP","MYS","THA","VNM","PHL","BRN","KHM","LAO","MMR","TLS","TWN","CHN","USA","WXD","W","EU27_2020","ASEAN","DXD")]
            print(f, dim.get("position"), dim["id"], cid, len(codes), sea if sea else codes[:70])
