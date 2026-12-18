"""Temporary probe (deleted after use): ADB MRIO download links and OECD TiVA API alternatives."""
import urllib.request, re
def get(u, acc="*/*"):
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "seasc-dashboard-bot", "Accept": acc}), timeout=120) as r:
        return r.status, r.headers.get("content-type"), r.read()
for u in ["https://kidb.adb.org/globalization/current", "https://kidb.adb.org/globalization"]:
    try:
        st, ct, b = get(u); t = b.decode("utf-8", "replace"); print(u, st, ct, len(t))
        links = sorted(set(re.findall(r'(https?://[^"\'\s>]+\.(?:xlsx|xls|zip|csv)|/[^"\'\s>]+\.(?:xlsx|xls|zip|csv))', t))); print(" files:", links[:40])
        print(" api-ish:", sorted(set(re.findall(r'["\'](/?api/[^"\']+|https?://[^"\']*api[^"\']*)["\']', t)))[:40])
        print(" scripts:", re.findall(r'<script[^>]+src="([^"]+)"', t)[:20])
    except Exception as e: print(u, e)
# OECD: the TiVA principal indicators also exist in the older edition flows on the public API
for f in ["OECD.STI.PIE,DSD_TIVA_MAINSH@DF_MAINSH,1.2/EXGR_FVA_PSH.IDN._T.W.PT_EXGR.A", "OECD.STI.PIE,DSD_TIVA_MAINSH@DF_MAINSH,/EXGR_FVA_PSH.IDN._T.W.PT_EXGR.A"]:
    try:
        st, ct, b = get("https://sdmx.oecd.org/public/rest/data/" + f + "?startPeriod=2019&format=csvfilewithlabels", "text/csv"); print("OK", f, b[:800])
    except Exception as e:
        print("ERR", f, e, getattr(e, "read", lambda: b"")()[:400])
