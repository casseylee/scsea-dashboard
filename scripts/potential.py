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
Targeted reform (per economy): only the reform levers linked to the economy's binding
constraint on the Growth diagnostics tab (data/diagnostics.json "target"), each at its
reform size; the other levers stay at baseline. Lever map: finance and macro risks ->
investment; human capital -> human capital growth and participation; infrastructure and
appropriability -> investment and TFP; coordination and external exposure -> TFP; demand
side -> TFP and participation. Under growth diagnostics, most of the gain from a broad
package should come from the binding lever, so the gap between this line and the full
reform line is the part of the package that the diagnosis says may not pay off.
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

def simulate(c, origin, end, calib, gh=None, ky_fallback=None, scens=SCEN, strict=True):
    """Project potential growth for years origin+1..end using only data up to `origin`
    (plus UN working-age growth for the projection years). `calib` is the window used
    for capital growth, TFP and reallocation. strict=False lets the live projection use
    the latest farm-employment and participation data, which run past the last PWT year.
    Returns (rows, assumptions) or None."""
    cut = origin if strict else 9999
    hist = {y: v for y, v in ga[c].items() if y <= origin}
    m = gmeta.get(c, {})
    if not wa.get(c) or not m.get("alpha") or not hist:
        return None
    alpha = m["alpha"]
    delta = m.get("delta") or 0.05
    ky0 = ky_fallback
    s_inv = avg({y: v for y, v in ser[(c, "NE.GDI.TOTL.ZS")].items() if y <= origin}, origin - 9, origin)
    if s_inv is None:
        return None
    # Investment rates are nominal while PWT capital is at constant prices, so the
    # starting capital-output ratio is calibrated to reproduce capital growth over the
    # calibration window: K/Y = s / (g_K + delta). It then evolves with the projection.
    capc_hist = avg({y: v["capital"] for y, v in hist.items()}, *calib)
    if capc_hist is not None:
        gk_hist = capc_hist / (1 - alpha) / 100
        if gk_hist + delta > 0.01:
            ky0 = (s_inv / 100) / (gk_hist + delta)
    if not ky0:
        return None
    tfp_hist = avg({y: v["tfp"] for y, v in hist.items()}, *calib)
    gy_hist = avg({y: v["gdp_growth"] for y, v in hist.items()}, *calib)
    if gh is None:
        hc = avg({y: v["human_capital"] for y, v in hist.items()}, origin - 9, origin)
        gh = (hc / alpha) if hc is not None else 0.0
    # reallocation: history over the calibration window and projection
    E = {y: v for y, v in ser[(c, "SL.AGR.EMPL.ZS")].items() if y <= cut}
    ly = max(E) if E else None
    re_hist, lam, R0, sa0 = 0.0, 0.0, None, None
    if ly and ly - 10 in E:
        sa0 = E[ly] / 100
        lam = max(0.0, -math.log(E[ly] / E[ly - 10]) / 10)
        R0 = ratio_R(c, ly) or ratio_R(c, ly - 1)
        b = []
        for y in range(calib[0], calib[1] + 1):
            Ry = ratio_R(c, y)
            if Ry and y in E and y - 1 in E:
                b.append(100 * math.log(P(E[y] / 100, Ry) / P(E[y - 1] / 100, Ry)))
        re_hist = sum(b) / len(b) if b else 0.0
    if tfp_hist is None:
        return None
    within = max(-0.5, min(2.0, tfp_hist - re_hist))
    lf = {y: v for y, v in ser[(c, "SL.TLF.CACT.ZS")].items() if y <= cut}
    lfpr0 = lf[max(lf)] if lf else 65.0
    info = {"alpha": alpha, "delta": round(delta, 4), "k_y_start": round(ky0, 2), "k_y_pwt": m.get("k_y"), "investment_rate": round(s_inv, 2),
            "tfp_2011_19": round(tfp_hist, 3), "realloc_2011_19": round(re_hist, 3), "tfp_within": round(within, 3),
            "g_h": round(gh, 3), "agri_emp_share": None if sa0 is None else round(100 * sa0, 2),
            "agri_decline_rate": round(lam, 4), "nonfarm_farm_productivity_ratio": None if R0 is None else round(R0, 2),
            "lfpr": round(lfpr0, 1), "gdp_growth_2011_19": None if gy_hist is None else round(gy_hist, 2),
            "labour_share_source": m.get("labour_share")}
    out = []
    for name, sc in scens.items():
        ky, sa = ky0, sa0
        for n, y in enumerate(range(origin + 1, end + 1)):
            wag, popg = wa[c].get(y, (None, None))
            if wag is None:
                continue
            s = max(5.0, s_inv + sc["ds"]) / 100
            gk = 100 * (s / ky - delta)
            lfp = sc["dlfp"] if n < 20 else 0.0
            gl = wag + 100 * math.log(1 + lfp / lfpr0)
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
            out.append([c, name, y, round(gyp, 3), round(capc, 3), round(labc, 3), round(humc, 3),
                        round(tfp - bonus, 3), round(bonus, 3), round(gyp - (popg or 0), 3)])
    return out, info


try:
    DIAG = json.load(open("data/diagnostics.json"))["economies"]
except (OSError, ValueError, KeyError):
    DIAG = {}


def targeted(c):
    t = (DIAG.get(c) or {}).get("target") or {}
    if not t.get("levers"):
        return None, None
    sc = dict(SCEN["baseline"])
    for k in t["levers"]:
        sc[k] = SCEN["reform"][k]
    return sc, {"branches": t["branches"], "basis": t["basis"], "levers": t["levers"]}


rows, meta = [], {}
for c in sorted(ga):
    m = gmeta.get(c, {})
    scens = dict(SCEN)
    tsc, tinfo = targeted(c)
    if tsc:
        scens["targeted"] = tsc
    # live projection: pre-COVID 2011-19 calibration window, PWT 10-year human capital growth
    r = simulate(c, START - 1, END, (2011, 2019), gh=m.get("g_h_10y") or 0.0, ky_fallback=m.get("k_y"), scens=scens, strict=False)
    if r:
        rows += r[0]; meta[c] = r[1]
        if tinfo:
            meta[c]["target"] = tinfo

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

# ---- Backtest: re-run the method from past origins, using only data up to each
# origin (except UN working-age growth, which is taken as it turned out), and compare
# the baseline with actual GDP growth (PWT, same log-point units) and with a naive
# benchmark: the previous 10 years' average growth. The calibration window is the
# 9 years to the origin, mirroring the live 2011-19 window.
LAST_GA = START - 1
ORIGINS = {5: [1995, 2000, 2005, 2010, 2015, LAST_GA - 5], 10: [1995, 2000, 2005, 2010, LAST_GA - 10]}
bt = []
for c in sorted(ga):
    for h, origins in ORIGINS.items():
        for T in sorted(set(origins)):
            act = avg({y: v["gdp_growth"] for y, v in ga[c].items()}, T + 1, T + h)
            n_act = sum(1 for y in range(T + 1, T + h + 1) if y in ga[c])
            naive = avg({y: v["gdp_growth"] for y, v in ga[c].items() if y <= T}, T - 9, T)
            if act is None or n_act < h or naive is None:
                continue
            r = simulate(c, T, T + h, (T - 8, T))
            if not r:
                continue
            res = {}
            for sc in SCEN:
                v = [q[3] for q in r[0] if q[1] == sc]
                res[sc] = sum(v) / len(v) if len(v) == h else None
            if res["baseline"] is None:
                continue
            bt.append([c, T, h, T + 1, T + h, round(res["baseline"], 2), round(res["downside"], 2), round(res["reform"], 2),
                       round(naive, 2), round(act, 2), 1 if r[1]["agri_emp_share"] is not None else 0])
with open("data/potential_backtest.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["country", "origin", "horizon", "start", "end", "baseline", "downside", "reform", "naive", "actual", "reallocation"])
    w.writerows(bt)
for h in (5, 10):
    sub = [b for b in bt if b[2] == h]
    if sub:
        mae = sum(abs(b[5] - b[9]) for b in sub) / len(sub); mn = sum(abs(b[8] - b[9]) for b in sub) / len(sub)
        bias = sum(b[5] - b[9] for b in sub) / len(sub); inb = sum(1 for b in sub if b[6] <= b[9] <= b[7]) / len(sub)
        print(f"backtest h={h}: n={len(sub)} MAE model {mae:.2f} naive {mn:.2f} bias {bias:+.2f} in band {100*inb:.0f}%")
