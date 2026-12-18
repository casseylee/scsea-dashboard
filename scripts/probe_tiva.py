"""Temporary probe (deleted after use): list ADB MRIO files offered on KIDB."""
import urllib.request, re, html, json
with urllib.request.urlopen(urllib.request.Request("https://kidb.adb.org/globalization/current", headers={"User-Agent": "seasc-dashboard-bot"}), timeout=120) as r:
    t = html.unescape(r.read().decode("utf-8", "replace")).replace("\\/", "/")
items = re.findall(r'"url":"([^"]*mrio-file/\d+)","title":"([^"]*)","filename":"([^"]*)"', t)
print(len(items))
for u, ti, fn in items: print(u, "|", ti, "|", fn)
if not items:
    i = t.find("mrio-file"); print(t[i-1500:i+1500])
# size of one file (HEAD)
if items:
    u = items[-1][0] if items[-1][0].startswith("http") else "https://kidb.adb.org" + items[-1][0]
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "seasc-dashboard-bot"}, method="HEAD"), timeout=120) as r:
            print("HEAD", r.status, r.headers.get("content-type"), r.headers.get("content-length"), r.headers.get("content-disposition"))
    except Exception as e: print("HEAD fail", e)
