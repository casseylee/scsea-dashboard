"""Do growth expectations lead investment? IMF forecast upgrades against domestic investment and FDI.

Writes data/expectations_investment.json (read by the "Do growth expectations lead investment?" panel on the
Structural breaks tab). Runs in update-indicators after expectations.py, which keeps data/weo_vintages.csv up to date.

Expectations are the IMF's autumn growth forecasts, one edition a year.
  upgrade   average change, from last autumn's edition to this one, in forecast growth for the next four years
  surprise  this autumn's estimate of current-year growth minus last autumn's forecast of it
Test 1. Outcome after the upgrade ~ upgrade + current growth + surprise + the outcome's own past, within economies.
  domestic  growth of real fixed investment next year (log change x 100)
  fdi       FDI net inflows, % of GDP: average of the next two years minus average of this year and last
  Ranges are 95%, from the larger of the standard errors clustered by economy and by year (t, economies - 1 d.f.).
  p-values: wild cluster bootstrap, null imposed, Webb weights, by year and by economy; the larger is reported.
Test 2. Five-year change in the investment share (or FDI) ~ later forecast error, given its starting level, within economies.
  p-values: the errors are rotated in time by a random number of years within each economy.
Sample, fixed before looking at robustness: Brunei and Timor-Leste are left out of the main estimates because single oil and
gas projects dominate their investment; adding them back is reported. Myanmar has no investment data in WDI (FDI only).
The Philippines uses total instead of fixed investment (the fixed series starts in 2000).
"""
import csv, json, sys, time, urllib.request
from datetime import date

import numpy as np
import pandas as pd
from scipy.stats import t as tdist

OUT = "data/expectations_investment.json"
CORE = ["IDN", "KHM", "LAO", "MYS", "PHL", "SGP", "THA", "VNM"]
OIL = ["BRN", "TLS"]
CRISIS = [1997, 1998, 1999, 2008, 2009, 2020, 2021]        # editions left out of the "calm" estimate
ASIAN = [1997, 1998]
BOOM = (1992, 1997)                                        # editions left out of the test 2 check
B = 1999


# ------------------------------------------------ data
def wdi(ind, codes, tries=4):
    url = f"https://api.worldbank.org/v2/country/{';'.join(codes)}/indicator/{ind}?format=json&date=1980:{date.today().year}&per_page=20000"
    for a in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=120) as r: p = json.load(r)
            if len(p) > 1 and p[1]:
                return {(o["countryiso3code"], int(o["date"])): float(o["value"]) for o in p[1] if o["value"] is not None}
        except Exception as e: print(f"  retry {ind}: {e}")
        time.sleep(5 * (a + 1))
    sys.exit(f"no data for {ind}")                         # the workflow keeps the previous output


v = pd.read_csv("data/weo_vintages.csv")
v = v[(v.indicator == "growth") & (v.season == "F")]
F = v.set_index(["country", "edition_year", "horizon"]).value.to_dict()
codes = sorted(v.country.unique())
s = pd.read_csv("data/series.csv")
own = {k: s[s.indicator == i].set_index(["country", "year"]).value.to_dict() for k, i in (("g", "NY.GDP.MKTP.KD.ZG"), ("fdi", "BX.KLT.DINV.WD.GD.ZS"), ("tot", "NE.GDI.TOTL.ZS"))}
fixK, totK, fixS = (wdi(i, codes) for i in ("NE.GDI.FTOT.KD", "NE.GDI.TOTL.KD", "NE.GDI.FTOT.ZS"))
nan = float("nan")
rows = []
for c in codes:
    f = lambda e, h: F.get((c, e, h), nan)
    K, S = (totK, own["tot"]) if c == "PHL" else (fixK, fixS)
    for t in range(1989, int(v.edition_year.max()) + 1):
        a, b = K.get((c, t - 1), nan), K.get((c, t), nan)
        past = [f(t, 0), f(t, -1)] + [own["g"].get((c, y), nan) for y in range(t - 9, t - 1)]
        rows.append(dict(country=c, year=t, now=f(t, 0), surprise=f(t, 0) - f(t - 1, 1),
                         up=np.mean([f(t, h) - f(t - 1, h + 1) for h in range(1, 5)]),
                         five=np.mean([f(t, h) for h in range(1, 6)]), later=np.mean([f(t + k + 1, -1) for k in range(1, 6)]),
                         past=np.nanmean(past) if np.isfinite(past).sum() >= 8 else nan,
                         dinv=100 * np.log(b / a) if a > 0 and b > 0 else nan, inv=S.get((c, t), nan), fdi=own["fdi"].get((c, t), nan)))
d = pd.DataFrame(rows).sort_values(["country", "year"]).reset_index(drop=True)
G = d.groupby("country")
d["dinv1"] = G.dinv.shift(-1); d["dinv12"] = d.dinv1 + G.dinv.shift(-2)
d["dfdi"] = (G.fdi.shift(-1) + G.fdi.shift(-2)) / 2 - (d.fdi + G.fdi.shift(1)) / 2
d["miss"] = d.five - d.later                               # positive = growth was over-predicted
for k in ("inv", "fdi"): d[k + "5"] = G[k].shift(-5) - d[k]


# ------------------------------------------------ test 1
def demean(M, ids):
    M = M.copy()
    for _ in range(500):
        m0 = M.copy()
        for i in ids:
            n = np.bincount(i)
            for j in range(M.shape[1]): M[:, j] -= (np.bincount(i, M[:, j]) / n)[i]
        if len(ids) == 1 or np.abs(M - m0).max() < 1e-9: return M
    return M


def est(z, y, lag, year_effects=False):
    rng = np.random.default_rng(7)
    ctl = ["now", "surprise", lag]
    z = z[["country", "year", y, "up"] + ctl].dropna()
    ci, yi = pd.factorize(z.country)[0], pd.factorize(z.year)[0]
    M = demean(z[[y, "up"] + ctl].values.astype(float), [ci, yi] if year_effects else [ci])
    Y, X = M[:, 0], M[:, 1:]; H = np.linalg.pinv(X.T @ X); A = H @ X.T
    R = X[:, 1:]; fit = R @ (np.linalg.pinv(R) @ Y); res = Y - fit
    webb = np.array([-1.5 ** .5, -1, -.5 ** .5, .5 ** .5, 1, 1.5 ** .5])

    def tstat(Ys, g):                                      # columns of Ys = samples
        b = A @ Ys; e = Ys - X @ b; w = A[0]; n = g.max() + 1
        sc = np.zeros((n, Ys.shape[1])); np.add.at(sc, g, w[:, None] * e)
        return b[0], np.sqrt((sc ** 2).sum(0) * n / (n - 1))
    se, p = [], []
    for g in (yi, ci):
        b, s0 = tstat(Y[:, None], g); W = rng.choice(webb, (g.max() + 1, B))
        bb, ss = tstat(fit[:, None] + res[:, None] * W[g], g)
        se.append(s0[0]); p.append((1 + (np.abs(bb / ss) >= abs(b[0] / s0[0])).sum()) / (B + 1))
    q = tdist.ppf(.975, ci.max()) * max(se)
    return dict(effect=b[0], lo=b[0] - q, hi=b[0] + q, p=max(p), n=len(z), economies=int(ci.max()) + 1, first=int(z.year.min()), last=int(z.year.max()))


core, fd = d[d.country.isin(CORE)], d[d.country.isin(CORE + ["MMR"])]
T1 = []
for out, z, y, lag in (("domestic", core, "dinv1", "dinv"), ("fdi", fd, "dfdi", "fdi")):
    S = [("main", z, False), ("no_asian", z[~z.year.isin(ASIAN)], False), ("calm", z[~z.year.isin(CRISIS)], False), ("since2000", z[z.year >= 2000], False),
         ("same_year", z, True), ("with_oil", d[d.country.isin(z.country.unique()) | d.country.isin(OIL)], False)]
    if out == "fdi": S.append(("no_sgp", z[z.country != "SGP"], False))
    for k, q, ye in S: T1.append(dict(outcome=out, sample=k, **est(q, y, lag, ye)))
two = est(core, "dinv12", "dinv")


# ------------------------------------------------ test 2
def rot(z, k):
    rng = np.random.default_rng(3)
    z = z[["country", "year", k + "5", "miss", k]].dropna(); ci = pd.factorize(z.country)[0]; n = np.bincount(ci)
    dm = lambda a: a - (np.bincount(ci, a) / n)[ci]
    lv = dm(z[k].values); out = lambda a: a - lv * (lv @ a) / (lv @ lv)
    Y = out(dm(z[k + "5"].values)); x = dm(z.miss.values); est1 = lambda a: (lambda r: r @ Y / (r @ r))(out(a))
    grp = [np.flatnonzero(ci == i) for i in range(len(n))]; b = est1(x); bs = []
    for _ in range(B):
        q = x.copy()
        for ix in grp:
            if len(ix) > 1: q[ix] = np.roll(x[ix], rng.integers(1, len(ix)))
        bs.append(est1(q))
    return dict(effect=b, p=(1 + (np.abs(bs) >= abs(b)).sum()) / (B + 1), n=len(z), economies=len(n), first=int(z.year.min()), last=int(z.year.max()))


T2 = [dict(outcome=o, sample=k, **rot(q, c)) for o, c, z in (("domestic", "inv", core), ("fdi", "fdi", fd)) for k, q in (("main", z), ("no_boom", z[~z.year.between(*BOOM)]))]
th = d[(d.country == "THA") & d.year.between(1993, 1996)]
iv = d[d.country == "THA"].set_index("year").inv
thai = dict(forecast=[th.five.min(), th.five.max()], past=[th.past.min(), th.past.max()], actual=[th.later.min(), th.later.max()], inv_1996=iv[1996], inv_1999=iv[1999])


def clean(x):
    if isinstance(x, dict): return {k: clean(a) for k, a in x.items()}
    if isinstance(x, list): return [clean(a) for a in x]
    if isinstance(x, (float, np.floating)): return round(float(x), 4)
    return x


json.dump(clean(dict(generated=date.today().isoformat(), crisis_editions=CRISIS, upgrades=T1, two_years=two, overestimates=T2, thailand=thai)), open(OUT, "w"), indent=1, allow_nan=False)
for r in T1 + [dict(outcome="domestic, 2 years", sample="main", **two)] + T2: print({k: round(a, 3) if isinstance(a, float) else a for k, a in r.items()})
print(thai)
