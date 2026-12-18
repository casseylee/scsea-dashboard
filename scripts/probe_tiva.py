"""Temporary probe (deleted after use): list ADB MRIO files offered on KIDB."""
import urllib.request, re, html, json
with urllib.request.urlopen(urllib.request.Request("https://kidb.adb.org/globalization/current", headers={"User-Agent": "seasc-dashboard-bot"}), timeout=120) as r:
    t = html.unescape(r.read().decode("utf-8", "replace")).replace("\\/", "/")
items = re.findall(r'"href":"([^"]*mrio-file/\d+)","title":"([^"]*)","filename":"([^"]*)","historical_year":"([^"]*)","file_update_date":"([^"]*)"', t)
cats = re.findall(r'"key":"([^"]+)","title":"([^"]+)","subcategories"', t); print(cats)
print(len(items))
for it in items: print(" | ".join(it))
if not items:
    i = t.find("mrio-file"); print(t[i-1500:i+1500])
# size of one file (HEAD)
if items:
    u = [i for i in items if "2023" in i[3]][0][0] if any("2023" in i[3] for i in items) else items[-1][0]
    u = u if items[-1][0].startswith("http") else "https://kidb.adb.org" + items[-1][0]
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "seasc-dashboard-bot"}, method="HEAD"), timeout=120) as r:
            print("HEAD", r.status, r.headers.get("content-type"), r.headers.get("content-length"), r.headers.get("content-disposition"))
    except Exception as e: print("HEAD fail", e)
