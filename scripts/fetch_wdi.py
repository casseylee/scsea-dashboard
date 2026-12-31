"""Fetch every indicator marked source "WDI" in data/indicators.json from the
World Bank API and rebuild data/series.csv.

Rows for indicators from other sources (Comtrade, V-Dem, IFR, hand-coded ...)
are kept from data/manual_series.csv, which researchers maintain by hand or
through their own scripts. Runs on GitHub Actions; standard library only.
"""
import csv, json, sys, time, urllib.request
from datetime import date

START, END = 1960, date.today().year  # earliest year WDI offers
API = "https://api.worldbank.org/v2/country/{c}/indicator/{i}?format=json&date={s}:{e}&per_page=20000"

cat = json.load(open("data/indicators.json"))
codes = [c["code"] for c in cat["countries"]]
rows, failed = [], []


def get(country_list, ind_id, tries=4):
    """One API call with retries; returns the list of observations or None."""
    url = API.format(c=";".join(country_list), i=ind_id, s=START, e=END)
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                payload = json.load(r)
            if len(payload) < 2:
                print(f"  API message for {ind_id}: {payload[0]}")
                return None
            return payload[1] or []
        except Exception as exc:  # network hiccup or 5xx: retry
            print(f"  retry {ind_id} {','.join(country_list) if len(country_list) < 3 else 'all'}: {exc}")
            time.sleep(10 * (attempt + 1))
    return None


for ind in cat["indicators"]:
    if not str(ind.get("source", "")).startswith("WDI"):
        continue
    obs_list = get(codes, ind["id"])
    if obs_list is None:  # the big request keeps failing: try one economy at a time
        obs_list = []
        for c in codes:
            part = get([c], ind["id"], tries=3)
            if part is None:
                failed.append(ind["id"])
                break
            obs_list += part
        else:
            print(f"  {ind['id']}: recovered one economy at a time")
        if ind["id"] in failed:
            continue
    n = 0
    for obs in obs_list:
        if obs["value"] is None:
            continue
        rows.append([obs["countryiso3code"], ind["id"], int(obs["date"]), round(float(obs["value"]) * ind.get("scale", 1), 4)])  # optional "scale", e.g. 1e-9 for billions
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

# Series from other pipelines: UN WPP (fetch_wpp.py), UN Comtrade (fetch_comtrade.py),
# climate exposure from ND-GAIN and INFORM (fetch_external.py), the Worldwide
# Governance Indicators (fetch_wgi.py), the Corruption Perceptions Index (fetch_cpi.py)
# IMF WEO government debt (fetch_imf_debt.py) and Penn World Table labour shares (fetch_pwt.py)
for extra in ("data/wpp_series.csv", "data/trade_series.csv", "data/climate_series.csv", "data/wgi_series.csv", "data/cpi_series.csv",
              "data/imf_series.csv", "data/tech_series.csv", "data/pwt_series.csv"):
    try:
        with open(extra) as f:
            ext = [r for r in csv.reader(f)][1:]
        rows += [[r[0], r[1], int(r[2]), float(r[3])] for r in ext if len(r) >= 4 and r[3] != ""]
        print(f"{extra}: {len(ext)} rows kept")
    except FileNotFoundError:
        pass

if not rows:
    sys.exit("No data fetched; leaving series.csv untouched.")

# SEASC calculations from the WDI series above (source "SEASC calculation from WDI"):
# relative labour productivity = sector share of value added / sector share of
# employment (1 = economy-wide average), and resident patent applications per
# million people.
rows = [r for r in rows if not str(r[1]).startswith("SCT.")]
val = {(r[0], r[1], r[2]): r[3] for r in rows}
derived = []
for (c, i, y), v in list(val.items()):
    for va, emp, out in (("NV.AGR.TOTL.ZS", "SL.AGR.EMPL.ZS", "SCT.RLP.AGR"),
                         ("NV.IND.TOTL.ZS", "SL.IND.EMPL.ZS", "SCT.RLP.IND"),
                         ("NV.SRV.TOTL.ZS", "SL.SRV.EMPL.ZS", "SCT.RLP.SRV")):
        if i == va and val.get((c, emp, y)):
            derived.append([c, out, y, round(v / val[(c, emp, y)], 4)])
    if i == "IP.PAT.RESD" and val.get((c, "SP.POP.TOTL", y)):
        derived.append([c, "SCT.PAT.PM", y, round(v / val[(c, "SP.POP.TOTL", y)] * 1e6, 4)])
rows += derived
print(f"SEASC calculations: {len(derived)} rows")

rows.sort(key=lambda r: (r[0], r[1], r[2]))
with open("data/series.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["country", "indicator", "year", "value"]); w.writerows(rows)

json.dump({"sample": False, "updated": date.today().isoformat(),
           "note": "World Bank WDI via API" + (f"; failed: {', '.join(failed)}" if failed else "")},
          open("data/meta.json", "w"), indent=2)
print(f"Wrote {len(rows)} rows. Failed: {failed or 'none'}")
