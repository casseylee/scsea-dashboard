"""Demand-side contributions to real GDP growth (standard method).

contribution_k(t) = nominal share of k in GDP at t-1 x real growth of k at t (x 100),
for k = household consumption, government consumption, investment (gross capital
formation), exports and imports (imports enter with a minus sign).
Net exports = exports - imports. The residual is GDP growth minus the sum of the
contributions; it comes from chain-linking and statistical discrepancies.
Where total investment has no constant-price series (e.g. Thailand), gross fixed capital
formation is used instead and inventory changes fall into the residual (flag column).
Real series: WDI constant-price levels (*.KD); nominal shares: WDI % of GDP (*.ZS),
read from data/series.csv after fetch_wdi.py has run. Writes data/demand_contrib.csv.
"""
import csv, json, time, urllib.request
from collections import defaultdict
from datetime import date

API = "https://api.worldbank.org/v2/country/{c}/indicator/{i}?format=json&date=1960:{e}&per_page=20000"
cat = json.load(open("data/indicators.json"))
codes = [c["code"] for c in cat["countries"]]
REAL = {"c": "NE.CON.PRVT.KD", "g": "NE.CON.GOVT.KD", "i": "NE.GDI.TOTL.KD",
        "x": "NE.EXP.GNFS.KD", "m": "NE.IMP.GNFS.KD", "y": "NY.GDP.MKTP.KD",
        "f": "NE.GDI.FTOT.KD"}   # gross fixed capital formation: fallback where total investment has no constant-price series
SHARE = {"c": "NE.CON.PRVT.ZS", "g": "NE.CON.GOVT.ZS", "i": "NE.GDI.TOTL.ZS",
         "x": "NE.EXP.GNFS.ZS", "m": "NE.IMP.GNFS.ZS"}

def get(clist, ind, tries=4):
    url = API.format(c=";".join(clist), i=ind, e=date.today().year)
    for a in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                p = json.load(r)
            return (p[1] or []) if len(p) > 1 else []
        except Exception as e:
            print(f"  retry {ind}: {e}"); time.sleep(10 * (a + 1))
    return None

real = defaultdict(dict)                    # (country, key) -> {year: level}
for k, ind in REAL.items():
    obs = get(codes, ind)
    if obs is None:
        obs = []
        for c in codes:
            obs += get([c], ind, tries=3) or []
    for o in obs:
        if o["value"] is not None:
            real[(o["countryiso3code"], k)][int(o["date"])] = float(o["value"])
    print(ind, sum(1 for o in obs if o["value"] is not None), "observations")

share = defaultdict(dict)
obs = get(codes, "NE.GDI.FTOT.ZS") or []
for o in obs:
    if o["value"] is not None:
        share[(o["countryiso3code"], "f")][int(o["date"])] = float(o["value"])
inv = {v: k for k, v in SHARE.items()}
with open("data/series.csv") as f:
    for c, i, y, v in list(csv.reader(f))[1:]:
        if i in inv:
            share[(c, inv[i])][int(y)] = float(v)

out = []
for c in codes:
    ys = sorted(real[(c, "y")])
    for t in ys:
        try:
            gy = 100 * (real[(c, "y")][t] / real[(c, "y")][t - 1] - 1)
            gf = 0
            def contrib(k):
                return share[(c, k)][t - 1] * (real[(c, k)][t] / real[(c, k)][t - 1] - 1)
            con = {k: contrib(k) for k in "cgxm"}
            try:
                con["i"] = contrib("i")
            except (KeyError, ZeroDivisionError):
                con["i"] = contrib("f"); gf = 1   # fixed investment only; inventories end up in the residual
        except (KeyError, ZeroDivisionError):
            continue
        nx = con["x"] - con["m"]
        resid = gy - (con["c"] + con["g"] + con["i"] + nx)
        out.append([c, t, round(gy, 3)] + [round(con[k], 3) for k in "cgixm"] + [round(nx, 3), round(resid, 3), gf])
with open("data/demand_contrib.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["country", "year", "gdp_growth", "consumption", "government", "investment", "exports", "imports", "net_exports", "residual", "investment_is_fixed_only"])
    w.writerows(out)
for c in codes:
    yrs = [r[1] for r in out if r[0] == c]
    nf = sum(r[-1] for r in out if r[0] == c)
    print(c, f"{min(yrs)}-{max(yrs)} ({len(yrs)} yrs)" if yrs else "no data", f"[fixed investment only in {nf} yrs]" if nf else "")
