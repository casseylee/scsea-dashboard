"""Which drivers matter at which horizon: importance by speed of change, persistence,
path dependence and turning-point levers.

Writes data/driver_importance.json, read by the "Which drivers matter, and when" panel on
the Economic potential tab. Builds on turning_points.py (speed tiers, external shocks,
turning points) and uses the same data files. Runs in update-indicators after it.

Five parts:
  1. importance  - how much of the growth that follows over the next h years (1, 2, 3, 5, 7,
                   10) each driver, and each speed tier, can predict. Two outcomes:
                   potential = average growth in GDP per person over the window;
                   resilience = worst-year shortfall in the window (previous 5-year average
                   growth minus the lowest growth in the window).
                   Drivers are measured at the start of the window (so they are known in
                   advance); world shocks are measured over the window (they are external).
                   Scored out of sample: each economy in turn is left out, the regression is
                   fitted on the others and used to predict the one left out (leave-one-
                   economy-out R2, floored at 0). Two versions: "across economies" (levels,
                   so differences between economies count) and "within economies" (each
                   economy's own average removed first).
                   In-sample R2 and the R2 that random series of the same persistence reach
                   are also stored, to show why the in-sample split is not used.
  2. persistence - local projections: GDP per person over the next 1-10 years after a
                   typical (1 SD) one-year change in each driver, economy fixed effects,
                   controls for current and lagged growth and the driver's lagged change,
                   errors clustered by year. Also how much of the driver's own change is
                   still there after 10 years (does the driver itself carry a shock forward).
  3. path        - path dependence: (a) how stable each driver's ranking across economies is
                   over 10 and 20 years (Spearman rank correlation); (b) hysteresis: does
                   GDP per person return to its pre-shock trend after a deep downturn
                   (growth at least 5 points below its previous 5-year average)?
  4. turning     - which levers look different in the 3 years before growth turning points
                   (from turning_points.json), as within-economy z-scores, with a
                   permutation p-value (years shuffled within each economy).
  5. levers      - policy levers sorted into near (1-2 years), medium (3-7) and long term
                   (8+) by where their estimated effect on growth is clearest, combined
                   with how fast the lever itself can be moved (speed tier) and its
                   turning-point and resilience signals.

About nine economies (Timor-Leste and Myanmar left out, as in turning_points.py) and
35 years: exploratory associations, not causal estimates.
"""
import json, math, warnings
from datetime import date

import numpy as np
import pandas as pd
import statsmodels.api as sm

import turning_points as tp

warnings.filterwarnings("ignore")
D = "data/"
EXCL = {"TLS", "MMR"}
START = 1991          # first window start (most structural series begin 1990-91)
HORIZONS = [1, 2, 3, 5, 7, 10]
LP_H = 10
NOISE_REPS = 40
PERM = 2000

# key: (label, source id(s), speed-tier id in turning_points speed list, policy lever?, theme)
DRIVERS = {
    "wa":     ("Working-age share", "WPP.POP.1564.ZS", "WPP.POP.1564.ZS", False, "Demography"),
    "urb":    ("Urbanisation", "SP.URB.TOTL.IN.ZS", "SP.URB.TOTL.IN.ZS", False, "Demography"),
    "agr":    ("Farm share of jobs", "SL.AGR.EMPL.ZS", "SL.AGR.EMPL.ZS", False, "Structure"),
    "inc":    ("Income level (catch-up gap)", "NY.GDP.PCAP.PP.KD", "NY.GDP.PCAP.PP.KD", False, "Structure"),
    "gov":    ("Governance (WGI)", None, "WGI.GE", True, "Institutions"),
    "manf":   ("Manufacturing share", "NV.IND.MANF.ZS", "NV.IND.MANF.ZS", True, "Structure"),
    "open":   ("Trade openness", "NE.TRD.GNFS.ZS", "NE.TRD.GNFS.ZS", True, "Trade and GVCs"),
    "mht":    ("Medium/high-tech exports", "TRD.X.MHT", "TRD.X.MHT", True, "Trade and GVCs"),
    "credit": ("Private credit / GDP", "FS.AST.PRVT.GD.ZS", "FS.AST.PRVT.GD.ZS", True, "Finance"),
    "inv":    ("Investment rate", "NE.GDI.TOTL.ZS", "NE.GDI.TOTL.ZS", True, "Investment"),
    "infl":   ("Inflation", "FP.CPI.TOTL.ZG", "FP.CPI.TOTL.ZG", True, "Macro buffers"),
    "rsv":    ("FX reserves (months of imports)", "FI.RES.TOTL.MO", "FI.RES.TOTL.MO", True, "Macro buffers"),
    "ca":     ("Current account balance", "BN.CAB.XOKA.GD.ZS", "BN.CAB.XOKA.GD.ZS", True, "Macro buffers"),
    "fdi":    ("FDI inflows", "BX.KLT.DINV.WD.GD.ZS", "BX.KLT.DINV.WD.GD.ZS", True, "Investment"),
    "real":   ("World demand and commodity shock", None, "W.world_growth", False, "World"),
    "fin":    ("US rate and dollar shock", None, "W.FEDPOL", False, "World"),
}
# not in the importance regressions (shorter or patchier coverage) but tested as levers
EXTRA_LEVERS = {
    "debt":   ("Public debt / GDP", "IMF.GGXWDG_NGDP", "IMF.GGXWDG_NGDP", True, "Macro buffers"),
    "tert":   ("Tertiary enrolment", "SE.TER.ENRR", "SE.TER.ENRR", True, "Human capital"),
    "flfp":   ("Female labour participation", "SL.TLF.CACT.FE.ZS", "SL.TLF.CACT.FE.ZS", True, "Demography"),
}
ALL = {**DRIVERS, **EXTRA_LEVERS}
IMP = list(DRIVERS)
WORLD = ("real", "fin")
NO_LP = {"inc", "wa", "urb"}   # income: its change is growth itself; demography: smooth, so a one-year change is a trend, not a shock


# ---------------------------------------------------------------- data
def panel():
    s = tp.load_panel()
    W = s.pivot_table(index=["country", "year"], columns="indicator", values="value")
    ext = pd.read_csv(D + "tp_external.csv").set_index("year")
    e = pd.read_csv(D + "ext_fin.csv"); e["year"] = e.period.str[:4].astype(int)
    fin = e[e.year < date.today().year].groupby(["series", "year"]).value.mean().unstack(0)
    F = tp.features(W, ext, fin).set_index(["country", "year"])
    X = pd.DataFrame(index=W.index)
    X["g"] = W["NY.GDP.MKTP.KD.ZG"] - np.log(W["SP.POP.TOTL"]).groupby(level=0).diff() * 100
    for k, (_, src, *_r) in ALL.items():
        if src: X[k] = W[src] if src in W else np.nan
    X["inc"] = np.log(X["inc"]) * 100
    X["infl"] = X["infl"].clip(upper=50)
    X["gov"] = W[["WGI.GE", "WGI.RQ", "WGI.RL"]].mean(axis=1, skipna=False)
    X["real"], X["fin"] = F["real"], F["financial"]
    X = X[~X.index.get_level_values(0).isin(EXCL)]
    X = X[X.index.get_level_values(1) >= 1985].copy()
    # fill short gaps: inside gaps linearly; at the ends carry the nearest value up to 6 years
    # for slow and medium drivers (e.g. WGI 1996 back to 1990), 3 years for fast ones
    tiers = speed_tiers()
    for k in ALL:
        if k in WORLD: continue
        lim = 3 if tiers.get(k) == "fast" else 6
        X[k] = X.groupby(level=0)[k].transform(lambda x: x.interpolate(limit_area="inside").ffill(limit=lim).bfill(limit=lim))
    X["y"] = X.g.groupby(level=0).cumsum().where(X.g.notna())   # log GDP per person x 100
    return X


_TIERS = None
def speed_tiers():
    """Speed tier of each driver, as measured on the Speed and turning points panel."""
    global _TIERS
    if _TIERS is None:
        sp = {r["id"]: r for r in json.load(open(D + "turning_points.json"))["speed"]}
        _TIERS = {k: sp[v[2]]["tier"] if v[2] in sp else None for k, v in ALL.items()}
        _TIERS["pace"] = {k: sp[v[2]]["pace"] if v[2] in sp else None for k, v in ALL.items()}
    return _TIERS


# ---------------------------------------------------------------- 1. importance
def window(X, h):
    g = X.g.groupby(level=0)
    fut = pd.concat([g.shift(-k) for k in range(1, h + 1)], axis=1)
    pre = pd.concat([g.shift(k) for k in range(0, 5)], axis=1).mean(axis=1)
    d = pd.DataFrame({"pot": fut.mean(axis=1, skipna=False), "shk": pre - fut.min(axis=1, skipna=False)})
    for k in IMP:
        d[k] = X[k]
    for k in WORLD:   # external shocks: what actually hit during the window
        d[k] = pd.concat([X[k].groupby(level=0).shift(-j) for j in range(1, h + 1)], axis=1).mean(axis=1, skipna=False)
    return d[d.index.get_level_values(1) >= START].dropna()


def demean(d):
    return d - d.groupby(level=0).transform("mean")


def cv_r2(d, y, cols):
    """Leave-one-economy-out R2 (out of sample)."""
    yy = d[y].values; Z = np.column_stack([np.ones(len(d)), d[cols].values])
    cs = d.index.get_level_values(0); pred = np.full(len(d), np.nan)
    for c in cs.unique():
        f = cs == c
        b = np.linalg.lstsq(Z[~f], yy[~f], rcond=None)[0]; pred[f] = Z[f] @ b
    return 1 - np.sum((yy - pred) ** 2) / np.sum((yy - yy.mean()) ** 2)


def in_r2(d, y, cols):
    yy = d[y].values; Z = np.column_stack([np.ones(len(d)), d[cols].values])
    b = np.linalg.lstsq(Z, yy, rcond=None)[0]
    return 1 - np.sum((yy - Z @ b) ** 2) / np.sum((yy - yy.mean()) ** 2)


def noise_r2(d, y, k, within, rng):
    """In-sample R2 from k random AR(1) series (rho 0.9, like slow-moving drivers)."""
    out = []
    for _ in range(NOISE_REPS):
        dd = d[[y]].copy()
        for j in range(k):
            v = []
            for _, gg in dd.groupby(level=0):
                e = rng.standard_normal(len(gg)); x = np.empty(len(gg)); x[0] = e[0] / math.sqrt(1 - .81)
                for i in range(1, len(gg)): x[i] = .9 * x[i - 1] + e[i]
                v.append(x)
            dd[f"n{j}"] = np.concatenate(v)
        if within: dd = demean(dd)
        out.append(in_r2(dd, y, [f"n{j}" for j in range(k)]))
    return round(float(np.mean(out)), 2), round(float(np.quantile(out, .95)), 2)


def importance(X):
    tiers = speed_tiers(); rng = np.random.default_rng(1)
    T = ("slow", "medium", "fast")
    groups = {t: [k for k in IMP if tiers[k] == t] for t in T}
    out = dict(horizons=HORIZONS, tiers={t: groups[t] for t in T}, potential={}, resilience={})
    for y, key in (("pot", "potential"), ("shk", "resilience")):
        for view in ("across", "within"):
            res = dict(tier={t: [] for t in T}, driver={k: [] for k in IMP}, sign={k: [] for k in IMP}, all_cv=[], all_in=[], noise=[], n=[])
            for h in HORIZONS:
                d = window(X, h)
                if view == "within": d = demean(d)
                for t in T:
                    res["tier"][t].append(round(max(0.0, cv_r2(d, y, groups[t])), 3))
                for k in IMP:
                    res["driver"][k].append(round(max(0.0, cv_r2(d, y, [k])), 3))
                    res["sign"][k].append(int(np.sign(np.corrcoef(d[k], d[y])[0, 1])))
                res["all_cv"].append(round(max(0.0, cv_r2(d, y, IMP)), 3))
                res["all_in"].append(round(in_r2(d, y, IMP), 3))
                res["n"].append(len(d))
                res["noise"].append(noise_r2(d, y, len(IMP), view == "within", rng) if h in (1, 10) else None)
            out[key][view] = res
    out["economies"] = sorted(window(X, 10).index.get_level_values(0).unique().tolist())
    return out


# ---------------------------------------------------------------- 2. persistence
def lp(X, var, outcome="y"):
    """Path of outcome over the next 1..LP_H years after a 1 SD one-year change in var."""
    d = X.copy(); gc = d.groupby(level=0)
    imp = d[var] if var in WORLD else gc[var].diff()
    d["dx"] = imp; d["dx1"] = d.groupby(level=0).dx.shift(1)
    d["g0"] = d.g; d["g1"] = gc.g.shift(1)
    sd = float(d.dx[d.index.get_level_values(1) >= START].std())
    path = []
    for h in range(1, LP_H + 1):
        d["lhs"] = d.groupby(level=0)[outcome].shift(-h) - d[outcome]
        cols = ["dx", "dx1", "g0", "g1"]
        e = d[["lhs"] + cols].dropna(); e = e[e.index.get_level_values(1) >= START]
        e = demean(e)
        m = sm.OLS(e.lhs, e[cols]).fit(cov_type="cluster", cov_kwds={"groups": e.index.get_level_values(1)})
        path.append([round(float(m.params.dx * sd), 3), round(float(m.bse.dx * sd), 3)])
    return sd, path, len(e)


def band(path, a, b):
    """Average effect over years a..b and its t-value (errors treated as perfectly correlated: conservative)."""
    p = path[a - 1:b]
    est = float(np.mean([x[0] for x in p])); se = float(np.mean([x[1] for x in p]))
    return round(est, 2), round(est / se, 1) if se > 0 else 0.0


def persistence(X):
    out = {}
    for k in ALL:
        if k in NO_LP: continue
        sd, path, n = lp(X, k)
        near, mid, long_ = band(path, 1, 2), band(path, 3, 7), band(path, 8, 10)
        own = None
        if k not in WORLD:
            _, op, _ = lp(X, k, outcome=k)
            # share of the driver's own one-year change still there after 10 years (1 = permanent shift)
            own = round(op[-1][0] / sd, 2) if sd else None
        peak = max(path, key=lambda x: abs(x[0]))
        h10 = path[-1]
        lasting = abs(h10[0]) >= 0.5 * abs(peak[0]) and abs(h10[0]) >= 1.65 * h10[1] and np.sign(h10[0]) == np.sign(peak[0])
        out[k] = dict(sd=round(sd, 3), path=path, n=n, near=near, mid=mid, long=long_, own10=own,
                      peak_h=path.index(peak) + 1, lasting=bool(lasting))
    return out


# ---------------------------------------------------------------- 3. path dependence
def rank_stability(X):
    out = {}
    for k in ALL:
        if k in WORLD: continue
        piv = X[k].unstack(0)
        res = {}
        for gap in (10, 20):
            rs = []
            for t in piv.index:
                if t + gap not in piv.index or t < START - 1: continue
                a, b = piv.loc[t], piv.loc[t + gap]; ok = a.notna() & b.notna()
                if ok.sum() >= 6: rs.append(a[ok].rank().corr(b[ok].rank()))
            res[str(gap)] = round(float(np.mean(rs)), 2) if len(rs) >= 3 else None
        out[k] = res
    return out


DEEP = 5.0   # points of growth below the previous 5-year average
def hysteresis(X):
    d = X.copy(); gc = d.groupby(level=0)
    pre = gc.g.transform(lambda x: x.shift(1).rolling(5, min_periods=4).mean())
    deep = (pre - d.g >= DEEP).astype(float).where(pre.notna() & d.g.notna())
    # first year of an episode only (no deep year in the previous 2 years)
    prev = deep.groupby(level=0).shift(1).fillna(0) + deep.groupby(level=0).shift(2).fillna(0)
    d["ev"] = ((deep == 1) & (prev == 0)).astype(float).where(deep.notna())
    d["pre"] = pre; d["g1"] = gc.g.shift(1)
    path = []
    for h in range(0, LP_H + 1):
        # GDP per person relative to its pre-shock trend (pre-shock 5-year average growth extended)
        d["lhs"] = d.groupby(level=0).y.shift(-h) - d.groupby(level=0).y.shift(1) - (h + 1) * d.pre
        e = d[["lhs", "ev", "g1"]].dropna(); e = e[e.index.get_level_values(1) >= 1975]
        e = demean(e)
        m = sm.OLS(e.lhs, e[["ev", "g1"]]).fit(cov_type="cluster", cov_kwds={"groups": e.index.get_level_values(1)})
        path.append([round(float(m.params.ev), 2), round(float(m.bse.ev), 2)])
    ev = d.ev[d.index.get_level_values(1) >= 1975]
    events = [[c, int(y)] for (c, y), v in ev.items() if v == 1]
    # does the growth rate come back? average growth in years 1-5 and 6-10 after, against the pre-shock average
    gc2 = d.groupby(level=0).g
    a = pd.concat([gc2.shift(-k) for k in range(1, 6)], axis=1).mean(axis=1)
    b = pd.concat([gc2.shift(-k) for k in range(6, 11)], axis=1).mean(axis=1)
    E = pd.DataFrame({"pre": d.pre, "a": a, "b": b})[d.ev == 1].dropna()
    rate = dict(pre=round(float(E.pre.mean()), 2), y1_5=round(float(E.a.mean()), 2), y6_10=round(float(E.b.mean()), 2), n=len(E),
                share_back=round(float((E.b >= E.pre - 1).mean()), 2))
    trough = min(path, key=lambda x: x[0])
    rec = round(1 - path[-1][0] / trough[0], 2) if trough[0] < 0 else None
    return dict(threshold=DEEP, path=path, events=events, trough=trough[0], trough_h=path.index(trough),
                gap10=path[-1][0], gap10_se=path[-1][1], recovered=rec, rate=rate)


# ---------------------------------------------------------------- 4. turning points
def turning(X):
    tpj = json.load(open(D + "turning_points.json"))["turning"]
    Z = (X - X.groupby(level=0).transform("mean")) / X.groupby(level=0).transform("std")
    yrs = Z.index.get_level_values(1); Z = Z[yrs >= START - 3]
    rng = np.random.default_rng(2)
    out = {}
    for typ in ("down", "up"):
        flag = pd.Series(0.0, index=Z.index)
        n = 0
        for r in tpj:
            if r["type"] != typ or r["country"] in EXCL: continue
            for lag in (1, 2, 3):
                key = (r["country"], r["year"] - lag)
                if key in flag.index: flag[key] = 1; n += lag == 1
        res = {}
        for k in ALL:
            if k in WORLD: continue
            z = Z[k]; ok = z.notna()
            zz, ff = z[ok], flag[ok]
            if ff.sum() < 6: continue
            obs = zz[ff == 1].mean() - zz[ff == 0].mean()
            # permutation: shuffle the flags within each economy
            cs = zz.index.get_level_values(0).values
            sims = np.empty(PERM)
            for i in range(PERM):
                f2 = ff.values.copy()
                for c in np.unique(cs):
                    m = cs == c; f2[m] = rng.permutation(f2[m])
                sims[i] = zz.values[f2 == 1].mean() - zz.values[f2 == 0].mean()
            p = float(np.mean(np.abs(sims) >= abs(obs)))
            res[k] = dict(diff=round(float(obs), 2), p=round(p, 3), years=int(ff.sum()))
        out[typ] = dict(n=n, by=res)
    return out


# ---------------------------------------------------------------- 5. levers
SIG = 1.65      # |t| for a local-projection band to count
CV_MIN = 0.05   # out-of-sample R2 for a driver to count as predictive
BANDS = {"near": (1, 2), "medium": (3, 5, 7), "long": (10,)}
OWN_BAND = {"fast": "near", "medium": "medium", "slow": "long"}
# Coded policy history (Policy horizons tab, data/policy_measures.csv): which measure codes act on which lever.
# SEASC codes plus IMF tracker groups used on that tab.
LEVER_CODES = {"inv": ["PINV"], "tert": ["HCAP"], "mht": ["DIGI"], "manf": ["DIGI"], "gov": ["SREF"], "open": ["SREF"],
               "credit": ["BKRS", "NBD", "EQTY"], "debt": ["DPEP", "AFPI", "AOPI", "WTI", "BTR", "OFS"],
               "rsv": ["CFM"], "ca": ["CFM"], "infl": ["PRC", "PRH", "PRI", "RRR"]}
# lever horizon -> Policy horizons tab groups
HORIZON_GROUPS = {"near": ["relief", "stab"], "medium": ["adjust", "reform"], "long": ["build", "reform"]}


def evidence(k, p, imp, turn):
    """Which horizons the lever shows up at, and through which test."""
    ev = {b: [] for b in BANDS}
    for b, key in (("near", "near"), ("medium", "mid"), ("long", "long")):
        if p and abs(p[key][1]) >= SIG: ev[b].append(["lp", p[key][0], p[key][1]])
    H = imp["horizons"]
    for o in ("potential", "resilience"):
        for vw in ("across", "within"):
            r = imp[o][vw]
            if k not in r["driver"]: continue
            for b, hs in BANDS.items():
                best = max((r["driver"][k][H.index(h)], r["sign"][k][H.index(h)]) for h in hs)
                if best[0] >= CV_MIN: ev[b].append(["cv", o, vw, best[0], best[1]])
    # only downturns count as near-term evidence: what differs in the 3 years before them is a warning
    # a lever can act on. What differs before upturns is mostly the starting position (low income,
    # few graduates, little credit: room to catch up), so it is reported separately, not as a horizon.
    t = turn["down"]["by"].get(k)
    if t and t["p"] < .1: ev["near"].append(["tp", "down", t["diff"], t["p"]])
    return ev


def policy_link():
    try:
        m = pd.read_csv(D + "policy_measures.csv")
    except FileNotFoundError:
        return None
    by_group = m.horizon.value_counts().to_dict()
    return dict(n=len(m), by_group={k: int(v) for k, v in by_group.items()},
                by_lever={k: int(m.code.isin(v).sum()) for k, v in LEVER_CODES.items()}, codes=LEVER_CODES, groups=HORIZON_GROUPS)


def levers(pers, imp, turn, ranks, pol):
    tiers = speed_tiers(); rows = []
    for k, (label, _, _, is_lever, theme) in ALL.items():
        if not is_lever: continue
        p = pers.get(k)
        ev = evidence(k, p, imp, turn)
        speed = tiers.get(k)
        score = {b: len(v) for b, v in ev.items()}
        # a lever cannot be moved faster than its own speed: a slow lever is not a near-term tool even if it
        # signals trouble early. So the horizon is chosen among bands at or beyond the lever's own speed;
        # evidence only at faster bands makes it a warning signal, placed at its own speed.
        names = list(BANDS); own = OWN_BAND.get(speed, "near")
        allowed = names[names.index(own):]
        top = max(score[b] for b in allowed)
        signal_only = False
        if top > 0:
            horizon = next(b for b in allowed if score[b] == top)
        elif any(score.values()):
            horizon, signal_only = own, True
        else:
            horizon = None
        rows.append(dict(id=k, label=label, theme=theme, speed=speed, pace=tiers["pace"].get(k), horizon=horizon, signal_only=signal_only,
                         acts=[b for b in BANDS if score[b]], evidence=ev,
                         lp={b: p[key] for b, key in (("near", "near"), ("medium", "mid"), ("long", "long"))} if p else None,
                         lasting=p["lasting"] if p else None, own10=p["own10"] if p else None,
                         before_up=(lambda t: [t['diff'], t['p']] if t and t['p'] < .1 else None)(turn['up']['by'].get(k)),
                         rank20=ranks.get(k, {}).get("20"), coded_measures=(pol or {}).get("by_lever", {}).get(k)))
    order = {"near": 0, "medium": 1, "long": 2, None: 3}
    return sorted(rows, key=lambda r: (order[r["horizon"]], -sum(len(v) for v in r["evidence"].values())))


def main():
    X = panel()
    imp = importance(X)
    pers = persistence(X)
    ranks = rank_stability(X)
    hyst = hysteresis(X)
    turn = turning(X)
    pol = policy_link()
    lev = levers(pers, imp, turn, ranks, pol)
    tiers = speed_tiers()
    out = dict(generated=str(date.today()),
               note="Exploratory: about nine economies, annual data since 1991, many tests. Associations, not causal estimates.",
               drivers={k: dict(label=v[0], tier=tiers.get(k), pace=tiers["pace"].get(k), lever=v[3], theme=v[4], in_importance=k in DRIVERS)
                        for k, v in ALL.items()},
               importance=imp, persistence=pers, ranks=ranks, hysteresis=hyst, turning=turn, levers=lev, policy=pol)
    json.dump(out, open(D + "driver_importance.json", "w"), separators=(",", ":"), allow_nan=False)
    p = imp["potential"]["across"]
    print("potential, across, out-of-sample R2 by tier at", HORIZONS, {t: v for t, v in p["tier"].items()})
    print("levers:", [(r["id"], r["horizon"]) for r in lev])
    print("hysteresis: trough", hyst["trough"], "gap at 10", hyst["gap10"], "events", len(hyst["events"]))


if __name__ == "__main__":
    main()
