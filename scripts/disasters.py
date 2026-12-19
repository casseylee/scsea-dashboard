"""Natural disasters as shocks: how hard and how long? (Natural disasters tab)

Reads
  data/disasters.csv               hand-coded catalogue of major disasters 1990-2025 (floods, storms, drought,
                                   haze, earthquakes, tsunamis, volcanoes); one row per economy hit, onset month,
                                   severity 1 (major) or 2 (national scale: damage of about 1% of GDP or more, or
                                   about 1,000 deaths or more). AI-assisted draft with sources; edit by hand.
  data/series.csv                  real GDP growth, sector shares of output and jobs, investment, exports, inflation,
                                   output per worker (World Bank WDI).
  data/policy_horizons_panel.csv   public investment, subsidies and transfers, spending, primary balance.
  data/hf_q.csv                    quarterly seasonally adjusted real GDP, exports, imports and consumer prices
                                   (scripts/hf_breaks.py), for the quarterly local projections.
Writes
  data/disasters.json              catalogue, local-projection paths, verdicts, event-by-event changes.

Method: local projections (Jorda 2005), the standard tool in the disaster literature (e.g. Noy 2009; Cavallo et
al. 2013; Felbermayr and Groeschl 2014; IMF 2017 WEO ch. 3). For each horizon h = 0..6 years:

    y[i,t+h] - y[i,t-1] = b_h * D[i,t] + c1*dy[i,t-1] + c2*dy[i,t-2] + d1*D[i,t-1] + d2*D[i,t-2]
                          + banking-crisis control + economy effects + year effects + e

D is the disaster shock in year t: each event counts (13 - onset month)/12 in its onset year and the rest in the
next year (Noy 2009), so a December storm falls mostly on the following year. Year effects absorb shocks common to
the region (oil prices, the GFC, COVID-19); a dummy for the 1997 systemic banking crises (Laeven and Valencia 2018)
keeps the Asian Financial Crisis out of the 1997-98 drought and haze. y is 100 x log real GDP (so b_h is the % gap
in the level of GDP h years on), or the level of a share or rate in percentage points. Standard errors are
Driscoll-Kraay (robust to cross-economy correlation and serial correlation, bandwidth h + 1). 90% bands.

Duration verdict for each path: "no clear effect" if no horizon is significant at 10%; "fades" if the effect is
significant at some horizons but no longer at the last two (5 and 6); "lasting" if still significant at 5 and 6.
Quarterly local projections (within-year dynamics). The same regression on quarterly seasonally adjusted data,
h = 0..8 quarters: y is 100 x log level; the shock counts the share of the onset quarter left (onset month
included) in that quarter and the rest in the next; two lags of the quarterly change and of the shock; economy
and quarter fixed effects (quarter effects absorb the AFC, GFC and COVID-19 region-wide); the 1997 banking-crisis
dummy covers 1997-Q3 to 1998-Q4. Driscoll-Kraay errors, bandwidth h + 1. Quarterly real GDP exists for only six
economies (IMF QNEA), so trade and prices, which cover all eleven monthly, carry most of the quarterly evidence.
Standard library plus numpy and pandas.
"""
import csv, json, os
from datetime import date

import numpy as np
import pandas as pd

ROOT = os.path.join(os.path.dirname(__file__), "..")
D = lambda f: os.path.join(ROOT, "data", f)
H = 6                       # horizons 0..H
FIRST, LAST = 1990, None    # shock years from FIRST; LAST = latest data year
Z90 = 1.645
EXCL_GDP = {"TLS"}          # oil output dominates GDP (as on the Crises and Speed pages)
BANKING_1997 = ["IDN", "MYS", "PHL", "THA", "VNM"]   # Laeven and Valencia (2018)
GROUPS = {"hydro": ("Storms and floods", {"storm", "flood"}),
          "geo": ("Earthquakes, tsunamis and volcanoes", {"earthquake", "volcano"}),
          "clim": ("Drought and haze", {"drought", "haze"})}

# outcome key: (label, source, indicator, transform, unit, group)
#   transform "log" = 100 x log level built from a growth rate or a level; "lvl" = level in points
OUTCOMES = [
    ("gdp", "Real GDP", "NY.GDP.MKTP.KD.ZG", "cumgrowth", "% of GDP level", "Output"),
    ("prod", "Output per worker", "SL.GDP.PCAP.EM.KD", "log", "% level", "Output"),
    ("inv", "Investment, % of GDP", "NE.GDI.TOTL.ZS", "lvl", "points", "Output"),
    ("exp", "Exports, % of GDP", "NE.EXP.GNFS.ZS", "lvl", "points", "Output"),
    ("cpi", "Inflation", "FP.CPI.TOTL.ZG", "lvl", "points", "Output"),
    ("agr_va", "Agriculture, % of GDP", "NV.AGR.TOTL.ZS", "lvl", "points", "Structural change"),
    ("ind_va", "Industry, % of GDP", "NV.IND.TOTL.ZS", "lvl", "points", "Structural change"),
    ("mfg_va", "Manufacturing, % of GDP", "NV.IND.MANF.ZS", "lvl", "points", "Structural change"),
    ("srv_va", "Services, % of GDP", "NV.SRV.TOTL.ZS", "lvl", "points", "Structural change"),
    ("agr_emp", "Farm jobs, % of employment", "SL.AGR.EMPL.ZS", "lvl", "points", "Structural change"),
    ("ind_emp", "Industry jobs, % of employment", "SL.IND.EMPL.ZS", "lvl", "points", "Structural change"),
    ("srv_emp", "Service jobs, % of employment", "SL.SRV.EMPL.ZS", "lvl", "points", "Structural change"),
    ("pubinv", "Public investment, % of GDP", "pubinv", "lvl", "points", "Policy"),
    ("trft", "Subsidies and transfers, % of GDP", "trft", "lvl", "points", "Policy"),
    ("ggx", "Government spending, % of GDP", "ggx", "lvl", "points", "Policy"),
    ("pb", "Primary balance, % of GDP", "pb", "lvl", "points", "Policy"),
]


def load():
    s = pd.read_csv(D("series.csv"))
    s = s[s.country.str.len() == 3]
    wide = s.pivot_table(index=["country", "year"], columns="indicator", values="value").reset_index()
    p = pd.read_csv(D("policy_horizons_panel.csv"))
    wide = wide.merge(p[["country", "year", "pubinv", "trft", "ggx", "pb"]], on=["country", "year"], how="outer")
    wide = wide.sort_values(["country", "year"]).reset_index(drop=True)
    cat = list(csv.DictReader(open(D("disasters.csv"), encoding="utf-8")))
    for r in cat:
        r["severity"] = int(r["severity"]); r["year"] = int(r["start"][:4]); r["month"] = int(r["start"][5:7])
    return wide, cat


def shock_series(cat, keep):
    """Noy (2009) onset weighting: share of the onset year left, rest to the next year."""
    out = {}
    for r in cat:
        if not keep(r):
            continue
        w0 = (13 - r["month"]) / 12
        for yr, w in ((r["year"], w0), (r["year"] + 1, 1 - w0)):
            if w > 0:
                out[(r["country"], yr)] = out.get((r["country"], yr), 0) + w
    return out


def build_y(df, ind, tr):
    g = df.groupby("country")
    if tr == "cumgrowth":
        x = 100 * np.log1p(df[ind] / 100)
        y = x.groupby(df.country).cumsum()
        y[df[ind].isna()] = np.nan
        return y
    if tr == "log":
        return 100 * np.log(df[ind].where(df[ind] > 0))
    return df[ind]


def dk_se(X, e, t_index, L):
    """Driscoll-Kraay covariance."""
    n, k = X.shape
    XtX_inv = np.linalg.pinv(X.T @ X)
    ts = np.unique(t_index)
    hmat = np.vstack([(X[t_index == t] * e[t_index == t, None]).sum(0) for t in ts])
    S = hmat.T @ hmat
    for l in range(1, L + 1):
        w = 1 - l / (L + 1)
        G = hmat[l:].T @ hmat[:-l]
        S += w * (G + G.T)
    T = len(ts)
    V = XtX_inv @ S @ XtX_inv * (n - 1) / (n - k) * T / (T - 1)
    return np.sqrt(np.clip(np.diag(V), 0, None))


def lp(df, ykey, shocks, h, exclude=(), drop_years=(), state=None):
    """One horizon. shocks: list of column names in df entering jointly. state: column (0/1) for interaction."""
    d = df.copy()
    gy = d.groupby("country")[ykey]
    d["lead"] = gy.shift(-h)
    d["base"] = gy.shift(1)
    d["dy1"] = d["base"] - gy.shift(2)
    d["dy2"] = gy.shift(2) - gy.shift(3)
    d["dep"] = d["lead"] - d["base"]
    regs = []
    for s in shocks:
        d[s + "_l1"] = d.groupby("country")[s].shift(1).fillna(0)
        d[s + "_l2"] = d.groupby("country")[s].shift(2).fillna(0)
    main = list(shocks)
    if state:
        for s in shocks:
            d[s + "_x"] = d[s] * d[state]
        main = [s + "_x" for s in shocks] + [s + "_nx" for s in shocks]
        for s in shocks:
            d[s + "_nx"] = d[s] * (1 - d[state])
        regs = main + [state]
    else:
        regs = list(shocks)
    regs += [s + "_l1" for s in shocks] + [s + "_l2" for s in shocks] + ["dy1", "dy2", "bank", "bank_l1"]
    m = d["year"].between(FIRST, LAST) & ~d.country.isin(exclude) & ~d["year"].isin(drop_years)
    d = d[m].dropna(subset=["dep", "dy1", "dy2"] + ([state] if state else []))
    if len(d) < 60 or d.country.nunique() < 4:
        return None
    X = d[regs].to_numpy(float)
    cd = pd.get_dummies(d.country, drop_first=True).to_numpy(float)
    yd = pd.get_dummies(d.year, drop_first=True).to_numpy(float)
    X = np.hstack([X, cd, yd, np.ones((len(d), 1))])
    keepc = X.std(0) > 0
    keepc[-1] = True
    X = X[:, keepc]
    y = d["dep"].to_numpy(float)
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    e = y - X @ b
    se = dk_se(X, e, d["year"].to_numpy(), h + 1)
    names = [r for r, k in zip(regs, keepc[:len(regs)]) if k]
    res = {}
    for nm in (main if state else shocks):
        if nm in names:
            j = names.index(nm)
            res[nm] = (float(b[j]), float(se[j]))
    return res, len(d), d.country.nunique()


def path(df, ykey, shocks, **kw):
    out = {s: [] for s in shocks} if not kw.get("state") else None
    paths, nobs = {}, None
    for h in range(H + 1):
        r = lp(df, ykey, shocks, h, **kw)
        if r is None:
            return None
        res, n, ne = r
        if h == 0:
            nobs = (n, ne)
        for k, (b, se) in res.items():
            paths.setdefault(k, []).append({"h": h, "b": round(b, 3), "se": round(se, 3)})
    return {"paths": paths, "n": nobs[0], "n_econ": nobs[1]}


def verdict(p):
    sig = [abs(x["b"]) > Z90 * x["se"] for x in p]
    if not any(sig):
        return "none"
    return "lasting" if sig[-1] and sig[-2] else "fades"


def summarise(p):
    sig = [abs(x["b"]) > Z90 * x["se"] for x in p]
    pk = max(p, key=lambda x: abs(x["b"]))
    last_sig = max([x["h"] for x, s in zip(p, sig) if s], default=None)
    return {"verdict": verdict(p), "peak_b": pk["b"], "peak_h": pk["h"], "last_sig_h": last_sig,
            "sig": [int(s) for s in sig]}


QH = 8                      # quarterly horizons 0..QH
Q_OUTCOMES = [("gdp", "Real GDP", "% of level"), ("exports", "Merchandise exports", "% of level"),
              ("imports", "Merchandise imports", "% of level"), ("cpi", "Consumer prices", "% of level")]
Q_EXCL = {"exports": {"TLS", "BRN"}, "imports": set(), "cpi": set(), "gdp": {"BRN"}}   # oil and gas dominate


def qidx(p):
    return int(p[:4]) * 4 + int(p[-1]) - 1


def quarterly(cat):
    """Quarterly local projections on seasonally adjusted series from hf_q.csv."""
    try:
        q = pd.read_csv(D("hf_q.csv"))
    except FileNotFoundError:
        return None
    q["t"] = q.quarter.map(qidx)
    lv = q.pivot_table(index=["country", "t"], columns="series", values="level").reset_index()
    econ = sorted(lv.country.unique())
    full = pd.DataFrame([(c, t) for c in econ for t in range(int(lv.t.min()), int(lv.t.max()) + 1)], columns=["country", "t"])
    df = full.merge(lv, on=["country", "t"], how="left").sort_values(["country", "t"]).reset_index(drop=True)
    specs = {"all": lambda r: True, "sev": lambda r: r["severity"] == 2, "minor": lambda r: r["severity"] == 1}
    for g, (_, types) in GROUPS.items():
        specs[g] = (lambda types: lambda r: r["type"] in types)(types)
    for k, f in specs.items():
        sh = {}
        for r in cat:
            if not f(r):
                continue
            t0 = r["year"] * 4 + (r["month"] - 1) // 3
            w0 = (3 - (r["month"] - 1) % 3) / 3
            for t, w in ((t0, w0), (t0 + 1, 1 - w0)):
                if w > 0:
                    sh[(r["country"], t)] = sh.get((r["country"], t), 0) + w
        df["D_" + k] = [sh.get((c, t), 0.0) for c, t in zip(df.country, df.t)]
    b0, b1 = 1997 * 4 + 2, 1998 * 4 + 3
    df["bank"] = [1.0 if (c in BANKING_1997 and b0 <= t <= b1) else 0.0 for c, t in zip(df.country, df.t)]
    t_first, t_last = FIRST * 4, int(df.t.max())

    def lpq(y, shocks, h, exclude, drop=None):
        d = df[["country", "t", "bank"] + shocks].copy()
        d["y"] = df[y]
        g = d.groupby("country")["y"]
        d["dep"] = g.shift(-h) - g.shift(1)
        d["dy1"] = g.shift(1) - g.shift(2)
        d["dy2"] = g.shift(2) - g.shift(3)
        for s_ in shocks:
            d[s_ + "_l1"] = d.groupby("country")[s_].shift(1).fillna(0)
            d[s_ + "_l2"] = d.groupby("country")[s_].shift(2).fillna(0)
        regs = shocks + [s_ + "_l1" for s_ in shocks] + [s_ + "_l2" for s_ in shocks] + ["dy1", "dy2", "bank"]
        m = d.t.between(t_first, t_last) & ~d.country.isin(exclude)
        if drop:
            m &= ~d.t.between(*drop)
        d = d[m].dropna(subset=["dep", "dy1", "dy2"])
        if len(d) < 120 or d.country.nunique() < 3:
            return None
        X = np.hstack([d[regs].to_numpy(float), pd.get_dummies(d.country, drop_first=True).to_numpy(float),
                       pd.get_dummies(d.t, drop_first=True).to_numpy(float), np.ones((len(d), 1))])
        keepc = X.std(0) > 0
        keepc[-1] = True
        X = X[:, keepc]
        yy = d["dep"].to_numpy(float)
        b = np.linalg.lstsq(X, yy, rcond=None)[0]
        se = dk_se(X, yy - X @ b, d["t"].to_numpy(), h + 1)
        names = [r for r, k in zip(regs, keepc[:len(regs)]) if k]
        return {s_: (float(b[names.index(s_)]), float(se[names.index(s_)])) for s_ in shocks if s_ in names}, len(d), d.country.nunique(), sorted(d.country.unique())

    def qverdict(p):
        sig = [abs(x["b"]) > Z90 * x["se"] for x in p]
        if not any(sig):
            return "none"
        return "lasting" if sig[-1] and sig[-2] else "fades"

    def qpath(key, shocks, exclude, drop=None):
        paths, meta_ = {}, None
        for h in range(QH + 1):
            r = lpq(key, shocks, h, exclude, drop)
            if r is None:
                return None, None
            if h == 0:
                meta_ = r[1:]
            for s_, (b, se) in r[0].items():
                paths.setdefault(s_, []).append({"h": h, "b": round(b, 3), "se": round(se, 3)})
        return paths, meta_

    def summ(p):
        sig = [abs(x["b"]) > Z90 * x["se"] for x in p]
        pk = max(p, key=lambda x: abs(x["b"]))
        return {"path": p, "verdict": qverdict(p), "peak_b": pk["b"], "peak_h": pk["h"],
                "last_sig_h": max([x["h"] for x, s2 in zip(p, sig) if s2], default=None), "sig": [int(x) for x in sig]}

    AFC = (1997 * 4, 1998 * 4 + 3)
    res = {}
    for key, label, unit in Q_OUTCOMES:
        if key not in df.columns:
            continue
        out = {"label": label, "unit": unit}
        excl = Q_EXCL.get(key, set())
        for spec, shocks in (("all", ["D_all"]), ("sev", ["D_sev", "D_minor"]), ("type", ["D_hydro", "D_geo", "D_clim"])):
            paths, meta_ = qpath(key, shocks, excl)
            if not paths:
                continue
            for s_, p in paths.items():
                out[NM[s_]] = summ(p)
            out["n"], out["n_econ"], out["econ"] = meta_
            # without shocks dated 1997-98: the 1997 haze and drought began as the Asian Financial Crisis hit
            pa, _ = qpath(key, shocks, excl, AFC)
            for s_, p in (pa or {}).items():
                out[NM[s_]]["ex_afc"] = summ(p)
            for c in out["econ"]:
                pc, _ = qpath(key, shocks, excl | {c})
                for s_, p in (pc or {}).items():
                    base = out[NM[s_]]
                    if base["verdict"] == "none":
                        continue
                    same = (p[base["peak_h"]]["b"] > 0) == (base["peak_b"] > 0)
                    if qverdict(p) == "none" or not same:
                        base.setdefault("fragile", []).append(c)
        res[key] = out
        print("Q", key, {k: (v.get("verdict"), v.get("peak_b"), v.get("peak_h"), v.get("ex_afc", {}).get("verdict"), v.get("ex_afc", {}).get("peak_b"), v.get("fragile")) for k, v in out.items() if isinstance(v, dict)}, out.get("econ"))
    return {"horizons": QH, "results": res}


NM = {"D_all": "all", "D_sev": "sev", "D_minor": "minor", "D_hydro": "hydro", "D_geo": "geo", "D_clim": "clim"}


def main():
    global LAST
    df, cat = load()
    LAST = int(df.dropna(subset=["NY.GDP.MKTP.KD.ZG"]).year.max())
    df = df[df.year >= FIRST - 6].copy()
    # shocks
    specs = {"all": lambda r: True, "sev": lambda r: r["severity"] == 2, "minor": lambda r: r["severity"] == 1}
    for g, (_, types) in GROUPS.items():
        specs[g] = (lambda types: lambda r: r["type"] in types)(types)
    for k, f in specs.items():
        sh = shock_series(cat, f)
        df["D_" + k] = [sh.get((c, y), 0.0) for c, y in zip(df.country, df.year)]
    df["bank"] = [1.0 if (c in BANKING_1997 and y == 1997) else 0.0 for c, y in zip(df.country, df.year)]
    df["bank_l1"] = df.groupby("country")["bank"].shift(1).fillna(0)
    # agrarian state: farm share of jobs above the sample median in t-1 (ILO modelled, from 1991)
    df["agr_l1"] = df.groupby("country")["SL.AGR.EMPL.ZS"].shift(1)
    med = float(df.loc[df.year.between(FIRST, LAST), "agr_l1"].median())
    df["agrarian"] = (df["agr_l1"] > med).astype(float).where(df["agr_l1"].notna())

    results, robust, state_res = {}, {}, {}
    for key, label, ind, tr, unit, grp in OUTCOMES:
        if ind not in df.columns:
            continue
        df["Y_" + key] = build_y(df, ind, tr)
        excl = EXCL_GDP if key in ("gdp", "prod") else ()
        out = {"label": label, "unit": unit, "group": grp}
        for spec, shocks in (("all", ["D_all"]), ("sev", ["D_sev", "D_minor"]), ("type", ["D_hydro", "D_geo", "D_clim"])):
            r = path(df, "Y_" + key, shocks, exclude=excl)
            if r is None:
                continue
            for s, p in r["paths"].items():
                out[NM[s]] = {"path": p, **summarise(p)}
            out["n"], out["n_econ"] = r["n"], r["n_econ"]
            # leave-one-economy-out: does any single economy carry the result?
            for c in sorted(set(df.country) - set(excl)):
                rr = path(df, "Y_" + key, shocks, exclude=set(excl) | {c})
                if rr is None:
                    continue
                for s, p in rr["paths"].items():
                    base = out[NM[s]]
                    if base["verdict"] == "none":
                        continue
                    pk = base["peak_h"]
                    same_sign = (p[pk]["b"] > 0) == (base["peak_b"] > 0)
                    if verdict(p) == "none" or not same_sign:
                        base.setdefault("fragile", []).append(c)
        r = path(df, "Y_" + key, ["D_all"], exclude=excl, state="agrarian")
        if r:
            out["agrarian"] = {"path": r["paths"]["D_all_x"], **summarise(r["paths"]["D_all_x"])}
            out["nonagrarian"] = {"path": r["paths"]["D_all_nx"], **summarise(r["paths"]["D_all_nx"])}
        results[key] = out
        print(key, {k: (v.get("verdict"), v.get("peak_b"), v.get("peak_h"), v.get("fragile")) for k, v in out.items() if isinstance(v, dict)})

    # robustness for GDP
    for nm, kw, shocks in [("Baseline", {}, ["D_all"]),
                           ("Without 1997-98", {"drop_years": (1997, 1998)}, ["D_all"]),
                           ("Without Myanmar", {"exclude": EXCL_GDP | {"MMR"}}, ["D_all"]),
                           ("Without the Philippines", {"exclude": EXCL_GDP | {"PHL"}}, ["D_all"]),
                           ("National-scale events only", {}, ["D_sev", "D_minor"])]:
        kw.setdefault("exclude", EXCL_GDP)
        r = path(df, "Y_gdp", shocks, **kw)
        if r:
            p = r["paths"][shocks[0]]
            robust[nm] = {"path": p, **summarise(p), "n": r["n"]}

    # event-by-event: growth and farm share around each event
    g = df.set_index(["country", "year"])
    events = []
    for r in cat:
        c, T = r["country"], r["year"] + (1 if r["month"] >= 10 else 0)
        def v(ind, y):
            try:
                x = g.loc[(c, y), ind]
                return None if pd.isna(x) else float(x)
            except KeyError:
                return None
        pre = [v("NY.GDP.MKTP.KD.ZG", y) for y in range(T - 5, T)]
        pre = [x for x in pre if x is not None]
        pre_avg = sum(pre) / len(pre) if len(pre) >= 3 else None
        gT, gT1 = v("NY.GDP.MKTP.KD.ZG", T), v("NY.GDP.MKTP.KD.ZG", T + 1)
        a0, a1 = v("NV.AGR.TOTL.ZS", T - 1), v("NV.AGR.TOTL.ZS", T + 1)
        a_pre = v("NV.AGR.TOTL.ZS", T - 3)
        events.append({"id": r["id"], "country": c, "first_year": T, "pre_growth": None if pre_avg is None else round(pre_avg, 2),
                       "g0": gT, "g1": gT1,
                       "gap0": None if (pre_avg is None or gT is None) else round(gT - pre_avg, 2),
                       "gap1": None if (pre_avg is None or gT1 is None) else round(gT1 - pre_avg, 2),
                       "agr_chg": None if (a0 is None or a1 is None) else round(a1 - a0, 2),
                       "agr_prior": None if (a0 is None or a_pre is None) else round(a0 - a_pre, 2)})

    counts = {}
    for r in cat:
        counts.setdefault(r["country"], {}).setdefault(r["type"], 0)
        counts[r["country"]][r["type"]] += 1
    out = {"generated": date.today().isoformat(), "first": FIRST, "last": LAST, "horizons": H,
           "agrarian_median": round(med, 1),
           "groups": {k: v[0] for k, v in GROUPS.items()},
           "catalogue": [{k: r[k] for k in ("id", "country", "type", "name", "start", "severity", "note", "damage", "damage_source", "source", "status")} for r in cat],
           "counts": counts, "results": results, "robust": robust, "events": events,
           "quarterly": quarterly(cat),
           "sources": {"catalogue": "data/disasters.csv (SEASC, AI-assisted draft): ReliefWeb/GLIDE, USGS, ASMC, government and World Bank damage assessments",
                       "series": "World Bank WDI; IMF ICSD and WEO via policy_horizons_panel.csv"}}
    json.dump(out, open(D("disasters.json"), "w"), separators=(",", ":"))
    print("wrote disasters.json", len(cat), "events; last year", LAST)


if __name__ == "__main__":
    main()
