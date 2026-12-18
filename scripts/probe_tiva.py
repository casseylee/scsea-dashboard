"""Temporary probe: list OECD TiVA dataflows and their dimensions (deleted after use)."""
import urllib.request, re
def get(u, acc="application/vnd.sdmx.structure+xml;version=2.1"):
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "seasc-dashboard-bot", "Accept": acc}), timeout=180) as r:
        return r.read().decode("utf-8", "replace")
x = get("https://sdmx.oecd.org/public/rest/dataflow/all/all/latest")
print(len(x))
for m in re.finditer(r"<structure:Dataflow\b.*?</structure:Dataflow>", x, re.S):
    blk = m.group(0)
    if re.search(r"TIVA|ICIO|value added in|trade in value", blk, re.I):
        fid = re.search(r'\bid="([^"]+)"', blk).group(1); ag = re.search(r'agencyID="([^"]+)"', blk).group(1); ver = re.search(r'version="([^"]+)"', blk).group(1)
        nm = re.search(r'<common:Name xml:lang="en">([^<]+)', blk)
        print(ag, fid, ver, "|", nm.group(1) if nm else "")
# dimensions and codes for the main TiVA flow
for ag, fid in [("OECD.STI.PIE", "DSD_TIVA_MAINSH@DF_MAINSH"), ("OECD.STI.PIE", "DSD_TIVA_MAIN@DF_MAIN")]:
    try:
        s = get(f"https://sdmx.oecd.org/public/rest/dataflow/{ag}/{fid}/latest?references=all")
        dims = re.findall(r'<structure:Dimension [^>]*id="([^"]+)"[^>]*position="(\d+)"', s)
        print(fid, "dims", dims)
        for cl in re.finditer(r'<structure:Codelist [^>]*id="([^"]+)".*?</structure:Codelist>', s, re.S):
            codes = re.findall(r'<structure:Code id="([^"]+)"[^>]*>\s*<common:Name xml:lang="en">([^<]+)', cl.group(0))
            if cl.group(1).startswith(("CL_TIVA", "CL_MEASURE", "CL_UNIT", "CL_ACTIVITY")) or len(codes) < 80:
                print(" ", cl.group(1), len(codes), codes[:60])
    except Exception as e:
        print(fid, "error", e)
