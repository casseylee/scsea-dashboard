"""Fetch every indicator marked source "WDI" in data/indicators.json from the
World Bank API and rebuild data/series.csv.

Rows for indicators from other sources (Comtrade, V-Dem, IFR, hand-coded ...)
are kept from data/manual_series.csv, which researchers maintain by hand or
through their own scripts. Runs on GitHub Actions; standard library only.
"""
import csv, json, sys, time, urllib.request
from datetime import date

START, END = 2000, date.today().year
API = "https://api.worldbank.org/v2/country/{c}/indicator/{i}?format=json&date={s}:{e}&per_page=20000"

cat = json.load(open("data/indicators.json"))
countries = ";".join(c["code"] for c in cat["countries"])
rows, failed = [], []

for ind in cat["indicators"]:
    if ind.get("source") != "WDI":
        continue
    url = API.format(c=countries, i=ind["id"], s=START, e=END)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=180) as r:
                payload = json.load(r)
            break
        except Exception as exc:  # network hiccup: retry
            print(f"  retry {ind['id']}: {exc}")
            time.sleep(15 * (attempt + 1))
    else:
        failed.append(ind["id"]); continue
    if len(payload) < 2 or payload[1] is None:
        print(f"  no data for {ind['id']}: {payload[0]}")
        failed.append(ind["id"]); continue
    n = 0
    for obs in payload[1]:
        if obs["value"] is None:
            continue
        rows.append([obs["countryiso3code"], ind["id"], int(obs["date"]), round(float(obs["value"]), 4)])
        n += 1
    print(f"{ind['id']}: {n} observations")

# Keep last month's rows for any indicator that failed this time (never for sample data).
try:
    prev_meta = json.load(open("data/meta.json"))
    if failed and not prev_meta.get("sample"):
        with open("data/series.csv") as f:
            kept = [r for r in list(csv.reader(f))[1:] if r[1] in failed]
        rows += [[r[0], r[1], int(r[2]), float(r[3])] for r in kept]
        print(f"kept {len(kept)} previous rows for failed indicators")
except (FileNotFoundError, ValueError):
    pass

try:
    with open("data/manual_series.csv") as f:
        manual = [r for r in csv.reader(f)][1:]
    rows += [[r[0], r[1], int(r[2]), float(r[3])] for r in manual if len(r) >= 4 and r[3] != ""]
    print(f"manual_series.csv: {len(manual)} rows kept")
except FileNotFoundError:
    pass

if not rows:
    sys.exit("No data fetched; leaving series.csv untouched.")

rows.sort(key=lambda r: (r[0], r[1], r[2]))
with open("data/series.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["country", "indicator", "year", "value"]); w.writerows(rows)

json.dump({"sample": False, "updated": date.today().isoformat(),
           "note": "World Bank WDI via API" + (f"; failed: {', '.join(failed)}" if failed else "")},
          open("data/meta.json", "w"), indent=2)
print(f"Wrote {len(rows)} rows. Failed: {failed or 'none'}")
