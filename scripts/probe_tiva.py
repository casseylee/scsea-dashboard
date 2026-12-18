"""Temporary probe (deleted after use): inspect the layout of one ADB MRIO xlsx."""
import urllib.request, openpyxl
req = urllib.request.Request("https://kidb.adb.org/download/mrio-file/482", headers={"User-Agent": "seasc-dashboard-bot"})
with urllib.request.urlopen(req, timeout=600) as r, open("/tmp/m.xlsx", "wb") as f:
    f.write(r.read())
ws = openpyxl.load_workbook("/tmp/m.xlsx", read_only=True).worksheets[0]
rows = list(ws.iter_rows(values_only=True))
h4, h5, h6 = rows[4], rows[5], rows[6]
last = max(i for i, v in enumerate(h6) if v is not None)
print("last header col", last)
for j in range(2170, last + 1):
    if j < 2190 or j > last - 20 or (h6[j] != h6[j-1] and j % 5 == 0 and j < 2200): print(j, h4[j], h5[j], h6[j])
print("distinct FD codes", sorted(set(h6[j] for j in range(2174, last + 1) if h6[j])))
for i in range(2170, len(rows)):
    r = rows[i]
    if any(v is not None for v in r[:4]): print(i, r[:4], r[4:6], "total col", r[last] if last < len(r) else None)
