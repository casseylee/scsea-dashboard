"""Temporary probe: which classifications return data for which years."""
import json, os, time, urllib.parse, urllib.request
KEY = os.environ["COMTRADE_API_KEY"].strip()
def n(cl, **q):
    q = {"partner2Code": 0, "customsCode": "C00", "motCode": 0, "includeDesc": "false", **q}
    url = f"https://comtradeapi.un.org/data/v1/get/C/A/{cl}?" + urllib.parse.urlencode(q)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Ocp-Apim-Subscription-Key": KEY}), timeout=120) as r:
            js = json.load(r)
        d = js.get("data") or []
        time.sleep(1.5)
        return f"{len(d)} rows; years {sorted({x['period'] for x in d})}; sample {d[0] if d else js.get('error')}"
    except Exception as e:
        return repr(e)
for cl in ("S2", "S3", "S4", "HS", "B4", "B5"):
    print(cl, n(cl, reporterCode=458, period="1999,2005,2015,2023", partnerCode=0, flowCode="X", cmdCode="AG2" if cl in ("HS",) else "TOTAL")[:600])
print("S3 AG3 2015", n("S3", reporterCode=458, period="2015", partnerCode=0, flowCode="X", cmdCode="AG3")[:300])
print("S4 AG3 2015", n("S4", reporterCode=458, period="2015", partnerCode=0, flowCode="X", cmdCode="AG3")[:300])
print("HS AG6 2015", n("HS", reporterCode=458, period="2015", partnerCode=0, flowCode="X", cmdCode="AG6")[:300])
print("B4 ALL 2015", n("B4", reporterCode=458, period="2015", partnerCode=0, flowCode="X", cmdCode="ALL")[:300])
print("HS TOTAL partners 2015", n("HS", reporterCode=458, period="2015", flowCode="X", cmdCode="TOTAL")[:300])
