"""Temporary probe (deleted after use): inspect the layout of one ADB MRIO xlsx."""
import urllib.request, openpyxl, time
u = "https://kidb.adb.org/download/mrio-file/482"
t = time.time()
urllib.request.urlretrieve(u, "/tmp/m.xlsx") if False else None
req = urllib.request.Request(u, headers={"User-Agent": "seasc-dashboard-bot"})
with urllib.request.urlopen(req, timeout=600) as r, open("/tmp/m.xlsx", "wb") as f:
    f.write(r.read())
print("download s", round(time.time() - t))
t = time.time()
wb = openpyxl.load_workbook("/tmp/m.xlsx", read_only=True)
print(wb.sheetnames)
for ws in wb.worksheets:
    print("SHEET", ws.title, ws.max_row, ws.max_column)
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i < 9: print(i, row[:8], "...", row[-12:])
        elif i < 2400 and row[0] is None and row[1] is None: pass
        if i in (9, 10, 40, 41): print(i, row[:6])
        last = (i, row[:6])
        if i > 0 and isinstance(row[0], str) and i > 9 and row[0] not in ("c1",) and i % 1 == 0 and i > 3000: pass
    print("last", last)
    # print distinct col0/col1 values after row 6 (sample)
print("read s", round(time.time() - t))
ws = wb.worksheets[0]
labs = []
for i, row in enumerate(ws.iter_rows(min_row=1, max_col=4, values_only=True)):
    labs.append(row)
print(len(labs))
for i, r in enumerate(labs):
    if i < 12 or i > len(labs) - 25 or i % 35 == 6: print(i, r)
