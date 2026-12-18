"""Illustrative potential-growth scenarios, 5 and 10 years ahead (supply side). The
windows roll forward with the data: they start the year after the latest GDP data.

Builds on the growth-accounting decomposition (Penn World Table) and UN population
projections:

  g_Y = (1 - alpha) * g_K + alpha * (g_L + g_H) + g_TFP          (log points x 100)

  g_K   capital: K grows by investment minus depreciation, g_K = s / (K/Y) - delta,
        and K/Y evolves with the projection. s = average investment rate
        (gross capital formation, % of GDP, WDI) over the last 10 years. The starting
        K/Y is calibrated so that the formula reproduces 2011-19 capital growth (PWT),
        because nominal investment rates and constant-price capital stocks differ in
        relative prices.
  g_L   labour: growth of the working-age population (UN WPP 2024 medium variant),
        plus a participation effect in the reform and downside scenarios.
  g_H   human capital: last-10-year PWT growth, fading by 3% a year.
  g_TFP productivity: 2011-2019 average TFP growth (pre-COVID), minus the part that
        came from moving workers out of agriculture over the same years, plus the
        projected reallocation gain, which fades as the farm share of jobs shrinks.

Reallocation gain: with sectoral productivities held fixed, aggregate labour
productivity P = s_a + (1 - s_a) * R, where s_a is agriculture's share of employment
and R the ratio of non-farm to farm output per worker (from WDI value-added and
employment shares). The gain is 100 * ln(P_t / P_t-1). s_a is projected to keep
falling at its last-10-year pace, to a floor of 2%.

Scenarios: baseline as above; reform (TFP +0.5 pp, investment +3 pp of GDP,
participation +0.2 pp a year for 20 years, human capital growth x1.25); downside
(TFP -0.5 pp, investment -2 pp, participation -0.1 pp a year, human capital x0.75).
Ageing enters every scenario through the UN working-age projections.

These are illustrative projections, not forecasts. Writes data/potential.csv and
data/potential_meta.json.
"""
import csv, json, math
from collections import defaultdict

SCEN = {
    "baseline": dict(dtfp=0.0, ds=0.0, dlfp=0.0, hmul=1.0),
    "reform":   dict(dtfp=0.5, ds=3.0, dlfp=0.2, hmul=1.25),
    "downside": dict(dtfp=-0.5, ds=-2.0, dlfp=-0.1, hmul=0.75),
}

def read(path):
    with open(path) as f:
        return list(csv.DictReader(f))

ga = defaultdict(dict)
for r in read("data/growth_accounting.csv"):
    ga[r["country"]][int(r["year"])] = {k: float(r[k]) for k in ("gdp_growth", "capital", "labour_hours", "human_capital", "tfp")}
gmeta = json.load(open("data/growth_accounting_meta.json"))["economies"]
ser = defaultdict(dict)
for r in read("data/series.csv"):
    if r["indicator"] in ("NE.GDI.TOTL.ZS", "SL.AGR.EMPL.ZS", "NV.AGR.TOTL.ZS", "SL.TLF.CACT.ZS", "NY.GDP.MKTP.KD.ZG"):
        ser[(r["country"], r["indicator"])][int(r["year"])] = float(r["value"])
# Rolling windows: the next 5 and 10 years start the year after the latest actual GDP
# data, so they move forward automatically as the data are refreshed. The projection
# itself starts the year after the last growth-accounting year (PWT).
last_gdp = max((y for (c, i), d in ser.items() if i == "NY.GDP.MKTP.KD.ZG" for y in d), default=2025)
W0 = last_gdp + 1
START = max(y for d in ga.values() for y in d) + 1
END = W0 + 9
wa = defaultdict(dict)
try:
    for r in read("data/wpp_workingage.csv"):
        wa[r["country"]][int(r["year"])] = (float(r["wa_growth"]), float(r["pop_growth"]))
except FileNotFoundError:
    pass

def avg(d, y0, y1):
    v = [d[y] for y in range(y0, y1 + 1) if y in d]
    return sum(v) / len(v) if v else None

def ratio_R(c, y):
    a, e = ser[(c, "NV.AGR.TOTL.ZS")].get(y), ser[(c, "SL.AGR.EMPL.ZS")].get(y)
    if a is None or e is None or e <= 0 or e >= 100 or a <= 0:
        return None
    return ((100 - a) / (100 - e)) / (a / e)

def P(sa, R):
    return sa + (1 - sa) * R

rows, meta = [], {}
for c, hist in sorted(ga.items()):
    m = gmeta.get(c, {})
    if not wa.get(c) or not m.get("alpha"):
        continue
    alpha = m["alpha"]
    delta = m.get("delta") or 0.05
    ky0 = m.get("k_y")
    s_inv = avg(ser[(c, "NE.GDI.TOTL.ZS")], START - 10, START - 1)
    if not ky0 or s_inv is None:
        continue
    # Investment rates are nominal while PWT capital is at constant prices, so the
    # starting capital-output ratio is calibrated to reproduce 2011-19 capital growth:
    # K/Y = s / (g_K + delta). It then evolves with the projection.
    capc_hist = avg({y: v["capital"] for y, v in hist.items()}, 2011, 2019)
    if capc_hist is not None:
        gk_hist = capc_hist / (1 - alpha) / 100
        if gk_hist + delta > 0.01:
            ky0 = (s_inv / 100) / (gk_hist + delta)
    tfp_hist = avg({y: v["tfp"] for y, v in hist.items()}, 2011, 2019)
    gy_hist = avg({y: v["gdp_growth"] for y, v in hist.items()}, 2011, 2019)
    gh = m.get("g_h_10y") or 0.0
    # reallocation: history 2011-2019 and projection
    E = ser[(c, "SL.AGR.EMPL.ZS")]
    ly = max(E) if E else None
    re_hist, lam, R0, sa0 = 0.0, 0.0, None, None
    if ly and ly - 10 in E:
        sa0 = E[ly] / 100
        lam = max(0.0, -math.log(E[ly] / E[ly - 10]) / 10)
        R0 = ratio_R(c, ly) or ratio_R(c, ly - 1)
        b = []
        for y in range(2011, 2020):
            Ry = ratio_R(c, y)
            if Ry and y in E and y - 1 in E:
                b.append(100 * math.log(P(E[y] / 100, Ry) / P(E[y - 1] / 100, Ry)))
        re_hist = sum(b) / len(b) if b else 0.0
    if tfp_hist is None:
        continue
    within = max(-0.5, min(2.0, tfp_hist - re_hist))
    lfpr0 = ser[(c, "SL.TLF.CACT.ZS")]
    lfpr0 = lfpr0[max(lfpr0)] if lfpr0 else 65.0
    meta[c] = {"alpha": alpha, "delta": round(delta, 4), "k_y_start": round(ky0, 2), "k_y_pwt": m.get("k_y"), "investment_rate": round(s_inv, 2),
               "tfp_2011_19": round(tfp_hist, 3), "realloc_2011_19": round(re_hist, 3), "tfp_within": round(within, 3),
               "g_h": round(gh, 3), "agri_emp_share": None if sa0 is None else round(100 * sa0, 2),
               "agri_decline_rate": round(lam, 4), "nonfarm_farm_productivity_ratio": None if R0 is None else round(R0, 2),
               "lfpr": round(lfpr0, 1), "gdp_growth_2011_19": None if gy_hist is None else round(gy_hist, 2),
               "labour_share_source": m.get("labour_share")}
    for name, sc in SCEN.items():
        ky, sa = ky0, sa0
        for n, y in enumerate(range(START, END + 1)):
            wag, popg = wa[c].get(y, (None, None))
            if wag is None:
                continue
            s = max(5.0, s_inv + sc["ds"]) / 100
            gk = 100 * (s / ky - delta)
            lf = sc["dlfp"] if n < 20 else 0.0
            gl = wag + 100 * math.log(1 + lf / lfpr0)
            ghy = gh * sc["hmul"] * (0.97 ** n)
            bonus = 0.0
            if sa is not None and R0:
                sa_new = max(0.02, sa * math.exp(-lam))
                bonus = 100 * math.log(P(sa_new, R0) / P(sa, R0))
                sa = sa_new
            tfp = within + sc["dtfp"] + bonus
            capc, labc, humc = (1 - alpha) * gk, alpha * gl, alpha * ghy
            gyp = capc + labc + humc + tfp
            ky = ky * math.exp((gk - gyp) / 100)
            rows.append([c, name, y, round(gyp, 3), round(capc, 3), round(labc, 3), round(humc, 3),
                         round(tfp - bonus, 3), round(bonus, 3), round(gyp - (popg or 0), 3)])

with open("data/potential.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["country", "scenario", "year", "potential_growth", "capital", "labour", "human_capital", "tfp", "reallocation", "per_capita_growth"])
    w.writerows(rows)
json.dump({"start": START, "end": END, "window_start": W0, "next5": [W0, W0 + 4], "next10": [W0, W0 + 9], "scenarios": SCEN, "economies": meta,
           "note": "Illustrative supply-side scenarios, not forecasts. See the Methods & sources tab."},
          open("data/potential_meta.json", "w"), indent=1)
for c, v in meta.items():
    b = [r[3] for r in rows if r[0] == c and r[1] == "baseline" and W0 <= r[2] <= END]
    print(c, f"baseline {W0}-{END} avg", round(sum(b) / len(b), 2) if b else None, v)
