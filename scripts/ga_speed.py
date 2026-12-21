"""Growth accounting by driver speed: which terms of the decomposition rest on slow,
medium-speed and fast drivers.

Writes data/ga_speed.json and data/ga_speed.csv, read by the "Sources of growth by
driver speed" panel on the Growth accounting tab. Inputs: data/growth_accounting.csv
(PWT decomposition, scripts/fetch_pwt.py), data/series.csv (WDI farm employment and
value-added shares) and data/driver_importance.json (speed tiers and out-of-sample
importance, scripts/driver_importance.py). Runs after driver_importance.py in
update-indicators and after potential.py in update-pwt.

Six terms (percentage points a year; they add up exactly to GDP growth):
  labour        alpha * g_L (hours or persons employed)                  slow
  human_capital alpha * g_H (PWT schooling index)                        slow
  capital       (1 - alpha) * g_K (capital deepening)                   medium
  realloc       TFP from moving workers out of farming                   slow
  within        trend TFP within sectors (technology, governance,       medium
                openness, upgrading)
  cycle         cyclical TFP (capacity left idle or stretched)            fast

TFP split (only where the data allow):
  cycle   - the TFP index (cumulated TFP growth) is split into trend and cycle with a
            Hodrick-Prescott filter (lambda = 100, annual data), over each economy's
            whole PWT series. To keep COVID from bending the earlier trend, years up to
            2019 use a filter run on data to 2019 only. The cycle term is the year-on-year change in the cyclical
            gap. Its correlation with the change in the output gap (same filter on real
            GDP) is reported as a check.
  realloc - the shift-share gain used on the Economic potential tab: with sectoral
            productivities held fixed, P = s_a + (1 - s_a) * R, gain = 100 * ln(P_t/P_t-1)
            (s_a farm share of employment, R non-farm/farm output per worker, WDI).
            WDI farm employment starts in 1991, so the split runs from 1991.
  within  - what is left of TFP: TFP - cycle - realloc. The shift-share gain values a
            worker leaving farming at the average, not the marginal, farm productivity,
            so it is an upper bound and "within" can be negative where farm jobs fall fast.

Speed tags come from the drivers that move each term, using the tiers in
driver_importance.json (TERMS below, set by hand). As a check, each term's own
persistence is measured: the variance ratio VR5 = var(5-year sum) / (5 * var(annual)),
the same measure as speed.py (about 1 for noise, above 1 for persistent series, below 1
for series that reverse), and the first-order autocorrelation.

Durability check: economy-decades (1961-70 ... 2011-19, at least 8 years each, PWT
history, TFP not split). The next decade's worst year, volatility and change in average
growth are regressed on this decade's growth and its capital contribution, so the
capital coefficient compares decades with the same growth but more of it from capital.
Errors clustered by economy; leave-one-economy-out range reported. Associations, not
causal estimates.

This is a decomposition: it says where growth came from, not what caused it.
"""
import json
from datetime import date

import numpy as np
import pandas as pd

PERIODS = [(1991, 2000), (2001, 2010), (2011, 2019), (2020, 2023)]
DECADES = [(1961, 1970), (1971, 1980), (1981, 1990), (1991, 2000), (2001, 2010), (2011, 2019)]
HP_LAMBDA = 100
PRE_COVID = 2019
ALPHA_DEFAULT_NOTE = "assumed 0.65"

TERMS = [
    # id, label, tier, drivers (driver_importance ids), what moves it
    ("labour", "Labour (workers and hours)", "slow", ["wa", "flfp", "urb"],
     "Demography and participation: largely set a decade or more ahead."),
    ("human_capital", "Human capital (schooling)", "slow", ["tert"],
     "Years of schooling in the workforce: changes as new cohorts enter."),
    ("realloc", "TFP: moving workers out of farming", "slow", ["agr"],
     "Structural transformation: the farm share of jobs."),
    ("capital", "Capital deepening", "medium", ["credit", "inv", "fdi"],
     "Investment and credit: where policy has most traction within a political cycle, and where booms build."),
    ("within", "TFP within sectors (trend)", "medium", ["gov", "open", "mht", "manf"],
     "Technology, governance, openness and upgrading inside sectors."),
    ("cycle", "TFP: cyclical part", "fast", ["real", "fin", "infl"],
     "Capacity left idle in downturns or stretched in booms, moved by world and financial shocks."),
]
TIER_OF = {t[0]: t[2] for t in TERMS}


def hp(y, lam=HP_LAMBDA):
    n = len(y)
    D = np.zeros((n - 2, n))
    for i in range(n - 2):
        D[i, i:i + 3] = [1, -2, 1]
    return np.linalg.solve(np.eye(n) + lam * D.T @ D, y)


def hp_change(growth):
    """Year-on-year change in the HP cyclical gap of the level index built from annual
    log growth. Two passes so that COVID does not bend the pre-2020 trend: the gap up to
    PRE_COVID comes from a filter run on data to PRE_COVID only, later years from the
    filter on the whole series."""
    lvl = growth.cumsum()
    full = lvl.values - hp(lvl.values)
    gap = pd.Series(full, index=lvl.index)
    pre = lvl[lvl.index <= PRE_COVID]
    if len(pre) >= 15 and lvl.index.max() > PRE_COVID:
        gap.loc[pre.index] = pre.values - hp(pre.values)
    return gap.diff()


def ols_cluster(y, X, cl):
    X = np.column_stack([np.ones(len(X)), X])
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    e = y - X @ b
    XtXi = np.linalg.inv(X.T @ X)
    M = np.zeros((X.shape[1],) * 2)
    for k in np.unique(cl):
        s = (X[cl == k] * e[cl == k, None]).sum(0)
        M += np.outer(s, s)
    G, (n, p) = len(np.unique(cl)), X.shape
    V = XtXi @ M @ XtXi * G / (G - 1) * (n - 1) / (n - p)
    return b, b / np.sqrt(np.diag(V))


def r3(v):
    return None if v is None or pd.isna(v) else round(float(v), 3)


ga = pd.read_csv("data/growth_accounting.csv")
meta = json.load(open("data/growth_accounting_meta.json")).get("economies", {})
ser = pd.read_csv("data/series.csv")
ser = ser[ser.indicator.isin(["SL.AGR.EMPL.ZS", "NV.AGR.TOTL.ZS"])]
W = ser.pivot_table(index=["country", "year"], columns="indicator", values="value")
try:
    DI = json.load(open("data/driver_importance.json"))
except FileNotFoundError:
    DI = {}
drivers = DI.get("drivers", {})


def realloc_gain(c, y):
    try:
        e0 = W.loc[(c, y - 1), "SL.AGR.EMPL.ZS"]
        e1, a1 = W.loc[(c, y), "SL.AGR.EMPL.ZS"], W.loc[(c, y), "NV.AGR.TOTL.ZS"]
    except KeyError:
        return np.nan
    if any(pd.isna(v) for v in (e0, e1, a1)) or not (0 < e1 < 100 and 0 < e0 < 100 and 0 < a1 < 100):
        return np.nan
    R = ((100 - a1) / (100 - e1)) / (a1 / e1)
    P = lambda sa: sa + (1 - sa) * R
    return 100 * np.log(P(e1 / 100) / P(e0 / 100))


frames = []
for c, g in ga.groupby("country"):
    g = g.set_index("year").sort_index()
    # HP needs a gap-free series; keep the longest run of consecutive years ending last
    yrs = g.index.values
    brk = np.where(np.diff(yrs) != 1)[0]
    if len(brk):
        g = g.loc[yrs[brk[-1] + 1]:]
    if len(g) < 15:
        continue
    g["cycle"] = hp_change(g.tfp)
    g["d_gap"] = hp_change(g.gdp_growth)
    g["realloc"] = [realloc_gain(c, y) for y in g.index]
    g["within"] = g.tfp - g.cycle - g.realloc
    g["country"] = c
    frames.append(g.reset_index())
d = pd.concat(frames, ignore_index=True).rename(columns={"labour_hours": "labour"})

# ---- persistence of each term (pooled over economies, 1991 on for the TFP split) ----
def persistence(col):
    vrs, acs, n = [], [], 0
    for c, g in d.groupby("country"):
        x = g[col].dropna().values
        if len(x) < 15:
            continue
        s5 = np.convolve(x, np.ones(5), "valid")
        if np.var(x) > 0:
            vrs.append(np.var(s5) / (5 * np.var(x)))
            acs.append(pd.Series(x).autocorr())
            n += len(x)
    return {"vr5": r3(np.median(vrs)), "ar1": r3(np.median(acs)), "economies": len(vrs), "obs": n}


pers = {t[0]: persistence(t[0]) for t in TERMS}
pers["tfp"] = persistence("tfp")
pers["gdp_growth"] = persistence("gdp_growth")
ok = d[["cycle", "d_gap"]].dropna()
cycle_check = {"corr_output_gap": r3(np.corrcoef(ok.cycle, ok.d_gap)[0, 1]), "obs": int(len(ok))}

# ---- period averages ----
cols = ["gdp_growth"] + [t[0] for t in TERMS] + ["tfp"]
econ = {}
for c, g in d.groupby("country"):
    rows = {}
    for a, b in PERIODS:
        x = g[g.year.between(a, b)]
        if len(x) < min(3, b - a + 1):
            continue
        r = {k: r3(x[k].mean()) for k in cols}
        # reallocation needs WDI farm shares for both years; allow a missing year or two
        # (e.g. 1991 needs 1990) and let "within" take the rest so the terms still add up
        if x.realloc.notna().sum() >= 0.7 * len(x):
            r["realloc"] = r3(x.realloc.mean())
            r["within"] = r3(r["tfp"] - r["cycle"] - r["realloc"])
        else:
            r["realloc"] = r["within"] = None
        r.update(n=int(len(x)), first=int(x.year.min()), last=int(x.year.max()))
        for tier in ("slow", "medium", "fast"):
            vals = [r[t[0]] for t in TERMS if t[2] == tier]
            r[tier] = None if any(v is None for v in vals) else r3(sum(vals))
        rows[f"{a}"] = r
    m = meta.get(c, {})
    econ[c] = {"periods": rows, "labour_share": m.get("labour_share"), "labour": m.get("labour"),
               "alpha_assumed": str(m.get("labour_share", "")).startswith("assumed")}

# region: simple average across economies with data for the period
region = {}
for a, b in PERIODS:
    rr = [e["periods"].get(f"{a}") for e in econ.values()]
    rr = [r for r in rr if r and r.get("slow") is not None]
    if rr:
        region[f"{a}"] = {k: r3(np.mean([r[k] for r in rr])) for k in ["gdp_growth", "slow", "medium", "fast"] + [t[0] for t in TERMS]}
        region[f"{a}"]["economies"] = len(rr)

# ---- durability: does growth from capital hold up worse? ----
rows = []
for c, g in d.groupby("country"):
    for i, (a, b) in enumerate(DECADES[:-1]):
        x, nx = g[g.year.between(a, b)], g[g.year.between(*DECADES[i + 1])]
        if len(x) < 8 or len(nx) < 8:
            continue
        rows.append(dict(c=c, p=a, g=x.gdp_growth.mean(), k=x.capital.mean(), t=x.tfp.mean(),
                         slow=(x.labour + x.human_capital).mean(),
                         worst=nx.gdp_growth.min(), sd=nx.gdp_growth.std(), dg=nx.gdp_growth.mean() - x.gdp_growth.mean()))
dec = pd.DataFrame(rows)
durability = {"obs": int(len(dec)), "economies": int(dec.c.nunique()) if len(dec) else 0, "outcomes": {}}
OUT_LABEL = {"worst": "Worst year's growth in the next decade (%)",
             "sd": "Volatility of growth in the next decade (SD, pp)",
             "dg": "Change in average growth, next decade vs this one (pp)"}
if len(dec) >= 20 and dec.c.nunique() >= 5:
    for yv in ["worst", "sd", "dg"]:
        b, t = ols_cluster(dec[yv].values, dec[["g", "k"]].values, dec.c.values)
        loo = []
        for c in dec.c.unique():
            s = dec[dec.c != c]
            loo.append(ols_cluster(s[yv].values, s[["g", "k"]].values, s.c.values)[0][2])
        b2, t2 = ols_cluster(dec[yv].values, dec[["k", "slow", "t"]].values, dec.c.values)
        durability["outcomes"][yv] = {
            "label": OUT_LABEL[yv],
            "capital_given_growth": {"coef": r3(b[2]), "t": r3(t[2]), "loo": [r3(min(loo)), r3(max(loo))],
                                     "same_sign_all_loo": bool(all(np.sign(v) == np.sign(b[2]) for v in loo))},
            "growth": {"coef": r3(b[1]), "t": r3(t[1])},
            "by_term": {"capital": [r3(b2[1]), r3(t2[1])], "labour_human_capital": [r3(b2[2]), r3(t2[2])], "tfp": [r3(b2[3]), r3(t2[3])]},
        }

# ---- links to driver importance ----
imp = DI.get("importance", {})
hz = imp.get("horizons", [])
link = {"horizons": hz}
for out in ("potential", "resilience"):
    a = imp.get(out, {}).get("across", {})
    link[out] = {"tier": a.get("tier", {}), "driver": a.get("driver", {})}
terms = []
for tid, lab, tier, drv, why in TERMS:
    terms.append({"id": tid, "label": lab, "tier": tier, "why": why,
                  "drivers": [{"id": k, "label": drivers.get(k, {}).get("label", k), "tier": drivers.get(k, {}).get("tier"),
                               "pace": drivers.get(k, {}).get("pace")} for k in drv],
                  "persistence": pers[tid]})

out = {
    "generated": date.today().isoformat(),
    "note": "A decomposition, not a causal estimate: it shows where growth came from. Speed tags come from the drivers behind each term.",
    "hp_lambda": HP_LAMBDA,
    "periods": [list(p) for p in PERIODS],
    "terms": terms,
    "persistence_tfp": pers["tfp"], "persistence_gdp": pers["gdp_growth"],
    "cycle_check": cycle_check,
    "economies": econ,
    "region": region,
    "durability": durability,
    "importance": link,
}
json.dump(out, open("data/ga_speed.json", "w"), indent=1)
csv_cols = ["country", "year", "gdp_growth", "labour", "human_capital", "realloc", "capital", "within", "cycle", "tfp"]
d[d.year >= 1991][csv_cols].round(3).to_csv("data/ga_speed.csv", index=False)
print("persistence:", json.dumps(pers))
print("cycle check:", cycle_check)
print("region:", json.dumps(region))
print("durability:", json.dumps(durability, indent=1))
