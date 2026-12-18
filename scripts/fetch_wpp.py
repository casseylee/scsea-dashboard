"""Population indicators from UN World Population Prospects (WPP 2024).

Source: United Nations, DESA, Population Division (2024). World Population
Prospects 2024, Online Edition. Licence: CC BY 3.0 IGO. Bulk CSV files, no API
token needed.

Writes:
  data/wpp_series.csv       estimates (1950 to last estimate year), long format,
                            merged into data/series.csv by this script and by fetch_wdi.py
  data/wpp_projections.csv  medium-variant projections to 2050 (shown dashed)
  data/wpp_meta.json        release, last estimate year, demographic-window years
"""
import csv, io, json, gzip, os, sys, urllib.parse, urllib.request
import pandas as pd

REL = "WPP2024"
BASE = "https://population.un.org/wpp/assets/Excel Files/1_Indicator (Standard)/CSV_FILES/"
LAST_EST = 2023          # WPP 2024: estimates to 2023, projections from 2024
PROJ_END = 2050
CODES = ["BRN", "KHM", "IDN", "LAO", "MYS", "MMR", "PHL", "SGP", "THA", "TLS", "VNM"]

def get(name):
    url = BASE.replace(" ", "%20").replace("(", "%28").replace(")", "%29") + urllib.parse.quote(name)
    req = urllib.request.Request(url, headers={"User-Agent": "seasc-dashboard-bot"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                raw = r.read()
            print(f"{name}: {len(raw)/1e6:.1f} MB")
            return pd.read_csv(io.BytesIO(raw), compression="gzip", low_memory=False)
        except Exception as e:
            print(f"{name}: attempt {attempt+1} failed: {e}")
    sys.exit(f"could not download {name}")

ind = get(f"{REL}_Demographic_Indicators_Medium.csv.gz")
ind = ind[ind.ISO3_code.isin(CODES) & (ind.Time <= PROJ_END)]
age = get(f"{REL}_PopulationByAge5GroupSex_Medium.csv.gz")
age = age[age.ISO3_code.isin(CODES) & (age.Time <= PROJ_END)]

# age structure from 5-year groups (PopTotal, thousands)
age["band"] = pd.cut(age.AgeGrpStart, [-1, 14, 64, 200], labels=["u15", "wa", "o65"])
a = age.pivot_table(index=["ISO3_code", "Time"], columns="band", values="PopTotal", aggfunc="sum", observed=False)
a["tot"] = a.sum(axis=1)
out = pd.DataFrame(index=a.index)
out["WPP.POP.1564.ZS"] = 100 * a["wa"] / a["tot"]
out["WPP.DEP.CHILD"] = 100 * a["u15"] / a["wa"]
out["WPP.DEP.OLD"] = 100 * a["o65"] / a["wa"]
# first demographic dividend proxy: working-age growth minus total population growth
g = lambda s: 100 * (s / s.groupby(level=0).shift(1) - 1)
out["WPP.DIVIDEND"] = g(a["wa"]) - g(a["tot"])
share_u15, share_o65 = 100 * a["u15"] / a["tot"], 100 * a["o65"] / a["tot"]

d = ind.set_index(["ISO3_code", "Time"])
for col, iid in [("MedianAgePop", "WPP.MEDAGE"), ("TFR", "WPP.TFR"), ("LEx", "WPP.LEX"), ("CNMR", "WPP.NETMIG")]:
    out[iid] = d[col]

long = out.reset_index().melt(id_vars=["ISO3_code", "Time"], var_name="indicator", value_name="value").dropna()
long.columns = ["country", "year", "indicator", "value"]
long = long[["country", "indicator", "year", "value"]]
long["year"] = long.year.astype(int)
long["value"] = long.value.round(3)
est = long[long.year <= LAST_EST].sort_values(["country", "indicator", "year"])
proj = long[long.year > LAST_EST].sort_values(["country", "indicator", "year"])
if est.empty:
    sys.exit("no WPP rows; leaving files untouched")
est.to_csv("data/wpp_series.csv", index=False)
# working-age and total population growth (estimates and projections), for scripts/potential.py
wa = pd.DataFrame({"wa_growth": g(a["wa"]), "pop_growth": g(a["tot"])}).dropna().round(4).reset_index()
wa.columns = ["country", "year", "wa_growth", "pop_growth"]
wa["year"] = wa.year.astype(int)
wa.to_csv("data/wpp_workingage.csv", index=False)
proj.to_csv("data/wpp_projections.csv", index=False)

# merge estimates into series.csv (replace any earlier WPP rows)
with open("data/series.csv") as f:
    rows = [r for r in list(csv.reader(f))[1:] if not r[1].startswith("WPP.")]
rows += est.astype(str).values.tolist()
rows.sort(key=lambda r: (r[0], r[1], int(r[2])))
with open("data/series.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["country", "indicator", "year", "value"]); w.writerows(rows)

# demographic window (UN Population Division definition): under-15 share
# below 30% and 65+ share below 15%
window = {}
for c in CODES:
    try:
        ok = ((share_u15.loc[c] < 30) & (share_o65.loc[c] < 15))
    except KeyError:
        continue
    yrs = [int(y) for y, v in ok.items() if v]
    window[c] = {"start": min(yrs) if yrs else None,
                 "end": max(yrs) if yrs and max(yrs) < PROJ_END else None,
                 "open_in_2050": bool(yrs) and max(yrs) == PROJ_END}
json.dump({"release": "World Population Prospects 2024 (medium variant)", "last_estimate": LAST_EST,
           "projection_end": PROJ_END, "licence": "CC BY 3.0 IGO", "window": window},
          open("data/wpp_meta.json", "w"), indent=1)
for c in CODES:
    print(c, est[est.country == c].shape[0], "estimate rows; window", window.get(c))
