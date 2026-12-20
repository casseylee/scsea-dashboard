"""Dynamics of the domestic risk premium (Exchange rates page, Shocks & resilience)

Questions (Cassey, 2026-12-20): how much does the domestic risk premium change over time; is it slow enough to be
related to institutional or governance shifts; do its shifts correspond to turning points in domestic politics; and do
they have long-lasting effects on policy horizons and on structural change?

Three annual measures, each signed so that up = a higher domestic risk premium:
  interest   real deposit rate minus the US real short rate (federal funds), with the common year effect removed
             (IMF MFS interest rates; World Bank WDI deposit rates for Singapore, Vietnam and Laos; CPI from
             data/fx_monthly.csv and BIS for the United States)
  currency   the domestic part of monthly moves against the US dollar (after the broad dollar, US 10-year yield,
             oil and the regional factor; as on the Exchange rates page but from 1995), cumulated, annual average
  misalign   real exchange rate below its fundamentals-based equilibrium (core model in data/fx.json), %

Tests: persistence (AR(1) half-life, variance ratio, pace against the site's speed metric) compared with governance,
inflation and growth; mean breaks per economy and their timing against political-structure events (permutation test)
and against breaks in governance; long-difference co-movement with governance; event local projections of the
premium after coups, openings, irregular changes and elections; local projections of policy horizons and
structural change on premium shocks, split into lasting level shifts and the rest.

Reads data/fx_monthly.csv, data/ext_fin.csv, data/fx.json, data/series.csv, data/vdem_sea.csv,
data/policy_horizons_panel.csv. Writes data/risk_dynamics.json and caches the interest rates in data/rp_rates.csv.
Methods: Methods & sources tab, #m-rpdyn. Standard library plus numpy and pandas.
"""
import json, os, sys
from datetime import date

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fx  # noqa: E402  (helpers: ols, dk_se, nw_se, r, mean_breaks, POL_EVENTS, event_lp, gov_series, fetchers)
from fx import D, SEA, ols, dk_se, nw_se, r, mean_breaks  # noqa: E402

rng = np.random.default_rng(20261220)
MEASURES = {"interest": "Real interest premium over the US (common year effect removed), points",
            "currency": "Domestic part of currency moves, cumulated, % (up = weaker)",
            "misalign": "Real exchange rate below its equilibrium, % (up = weaker than fundamentals)"}
SHORT = {"interest": "Interest premium", "currency": "Currency (domestic part)", "misalign": "Below equilibrium"}
INT_ECON = ["BRN", "IDN", "LAO", "MMR", "MYS", "PHL", "SGP", "THA", "VNM"]   # own-currency deposit rates
IMF_DEP = ["BRN", "IDN", "MMR", "MYS", "PHL", "THA"]
WDI_DEP = ["SGP", "VNM", "LAO"]


# ---------------------------------------------------------------- data
def fetch_rates():
    """Annual deposit rates (own currency), % a year. IMF MFS (monthly, averaged) where available, WDI otherwise."""
    cache = D("rp_rates.csv")
    rows = []
    try:
        rr = fx.imf("IMF.STA,MFS_IR/" + "+".join(IMF_DEP) + ".MFS162_RT_PT_A_PT.M?startPeriod=1980")
        tmp = {}
        for x in rr:
            y = int(x["TIME_PERIOD"][:4])
            tmp.setdefault((x["COUNTRY"], y), []).append(float(x["OBS_VALUE"]))
        rows += [{"country": c, "year": y, "dep": float(np.mean(v)), "src": "IMF MFS", "months": len(v)} for (c, y), v in tmp.items()]
        from diagnostics import wdi
        w = wdi("FR.INR.DPST", 1980)
        rows += [{"country": c, "year": y, "dep": v, "src": "WDI", "months": 12} for (c, y), v in w.items() if c in WDI_DEP]
        out = pd.DataFrame(rows).sort_values(["country", "year"])
        out = out[out.months >= 6]
        out.round(4).to_csv(cache, index=False, lineterminator="\n")
        print("rates:", out.groupby("country").year.agg(["min", "max"]).to_dict("index"))
    except Exception as exc:
        print("rate fetch failed, using cache:", exc)
    return pd.read_csv(cache)


def us_cpi():
    try:
        rr = fx.bis("WS_LONG_CPI", "M.US.628", "1985-01")
        s = pd.Series({fx.mper(x["TIME_PERIOD"]): float(x["OBS_VALUE"]) for x in rr}).sort_index()
        return s
    except Exception as exc:
        print("US CPI fetch failed:", exc)
        return None


def monthly_inputs():
    fm = pd.read_csv(D("fx_monthly.csv"))
    fm["p"] = pd.PeriodIndex(fm.period, freq="M")
    usd = fm[fm.series == "usd"].pivot(index="p", columns="country", values="value")
    cpi = fm[fm.series == "cpi"].pivot(index="p", columns="country", values="value")
    ef = pd.read_csv(D("ext_fin.csv"))
    ef["p"] = pd.PeriodIndex(ef.period, freq="M")
    fs = ef.pivot(index="p", columns="series", values="value")
    return usd, cpi, fs


def interest_measure(rates, cpi, uscpi, fs):
    """Real deposit rate minus the US real federal funds rate, annual (real = minus expected inflation); then the year effect is removed by a two-way
    decomposition (x = a_c + g_t + e) so that what is left (a_c + e) is each economy's own premium."""
    infl = 100 * np.log(cpi).diff(12)
    # expected inflation: average of the latest three years (adaptive expectations); realised inflation in the
    # same year would make the premium swing with every inflation surprise
    inflA = infl.groupby(infl.index.year).mean().rolling(3, min_periods=2).mean()
    usi = 100 * np.log(uscpi).diff(12)
    usiA = usi.groupby(usi.index.year).mean().rolling(3, min_periods=2).mean()
    ffA = fs["FEDPOL"].dropna()
    ffA = ffA.groupby(ffA.index.year).mean()
    rows = []
    for z in rates.itertuples():
        c, y = z.country, int(z.year)
        if c not in INT_ECON or y not in ffA.index or y not in usiA.index or c not in inflA or not np.isfinite(inflA[c].get(y, np.nan)):
            continue
        real = z.dep - inflA[c][y]
        usr = ffA[y] - usiA[y]
        rows.append({"c": c, "y": y, "raw": real - usr, "real": real, "dep": z.dep, "infl": inflA[c][y]})
    f = pd.DataFrame(rows)
    # winsorise the real differential at the 2.5/97.5 percentiles: hyperinflation years (Indonesia 1998,
    # Myanmar, Laos) would otherwise dominate every statistic
    lo, hi = f.raw.quantile([0.025, 0.975])
    f["w"] = f.raw.clip(lo, hi)
    f["a"], f["g"] = f.groupby("c").w.transform("mean"), 0.0
    for _ in range(100):                     # alternating projections for the two-way decomposition
        f["g"] = (f.w - f.a).groupby(f.y).transform("median")   # median: Myanmar and Laos swing widely
        f["a"] = (f.w - f.g).groupby(f.c).transform("mean")
    f["v"] = f.w - f.g
    common = f.groupby("y").g.first()
    return {c: g.set_index("y").v.sort_index() for c, g in f.groupby("c")}, common, f


def currency_measure(usd, fs, start="1995-01", fit_end="2025-12"):
    """Domestic part of monthly currency moves (as fx.risk_monthly, from 1995): global factors, then the regional
    factor, removed by regression; the residual is cumulated and averaged by year."""
    mk = [c for c in SEA if c in usd and c not in ("BRN", "MMR", "TLS")]
    idx = pd.period_range(start, usd.index.max(), freq="M")
    dx = pd.DataFrame({c: 100 * np.log(usd[c].reindex(idx)).diff() for c in mk})
    g = pd.DataFrame({"dollar": 100 * np.log(fs["USDNEER"].reindex(idx)).diff(), "ust10": fs["UST10"].reindex(idx).diff(),
                      "oil": 100 * np.log(fs["POILAPSP"].reindex(idx)).diff()}, index=idx)
    fit = idx <= pd.Period(fit_end, "M")
    res = {}
    for c in mk:
        d = pd.concat([dx[c].rename("y"), g], axis=1)
        ok = d.notna().all(axis=1) & fit
        if ok.sum() < 60:
            continue
        X = np.column_stack([np.ones(ok.sum()), d.loc[ok, ["dollar", "ust10", "oil"]].values])
        b, _ = ols(d.loc[ok, "y"].values, X)
        okall = d.notna().all(axis=1)
        res[c] = (d.y - b[0] - (d[["dollar", "ust10", "oil"]] * b[1:]).sum(axis=1)).where(okall)
    R1 = pd.DataFrame(res)
    out, monthly = {}, {}
    for c in R1.columns:
        reg = R1[[k for k in R1.columns if k != c]].mean(axis=1)
        d = pd.concat([R1[c].rename("e"), reg.rename("reg")], axis=1)
        ok = d.notna().all(axis=1) & fit
        X = np.column_stack([np.ones(ok.sum()), d.loc[ok, "reg"].values])
        b, _ = ols(d.loc[ok, "e"].values, X)
        own = (d.e - b[1] * d.reg).dropna()
        lev = own.cumsum()
        monthly[c] = own
        A = lev.groupby(lev.index.year).agg(["mean", "count"])
        A = A[A["count"] >= 9]["mean"]
        out[c] = (A - A.mean()).sort_index()
    return out, monthly


def misalign_measure():
    eq = json.load(open(D("fx.json")))["equilibrium"]["core"]["paths"]
    out = {}
    for c, P in eq.items():
        s = pd.Series({p["y"]: -(p["q"] - p["qs"]) for p in P if p["q"] is not None and p["qs"] is not None}).sort_index()
        if len(s) >= 12:
            out[c] = s
    return out


# ---------------------------------------------------------------- persistence
def ar1(s):
    s = s.dropna()
    if len(s) < 10:
        return None
    y, x = s.values[1:], s.values[:-1]
    X = np.column_stack([np.ones(len(x)), x])
    b, u = ols(y, X)
    n = len(y)
    rho = b[1]
    rho_bc = min(rho + (1 + 3 * rho) / n, 0.999)    # Kendall (1954) small-sample bias correction
    se = nw_se(X, u, 1)[1]
    return rho, rho_bc, se, n


def half_life(rho):
    if rho is None or not np.isfinite(rho):
        return None
    if rho <= 0:
        return 0.0
    if rho >= 0.999:
        return None                                   # no mean reversion in sample
    return float(np.log(0.5) / np.log(rho))


def speed(panel):
    """Site speed metrics (Structural breaks tab): pace = typical cross-country spread / median absolute annual change
    (years to cover one spread); variance ratio = var(5-year change) / (5 x var(1-year change))."""
    sds, d1, vr = [], [], []
    years = sorted({y for s in panel.values() for y in s.index})
    for y in years:
        v = [s[y] for s in panel.values() if y in s.index and np.isfinite(s[y])]
        if len(v) >= 4:
            sds.append(np.std(v, ddof=1))
    for s in panel.values():
        s = s.reindex(range(int(s.index.min()), int(s.index.max()) + 1))
        a, b = s.diff().dropna(), (s - s.shift(5)).dropna()
        if len(a) < 10 or len(b) < 5:
            continue
        d1.append(a.abs().median())
        if a.var() > 0:
            vr.append(b.var() / (5 * a.var()))
    if not d1 or not sds:
        return None, None
    return float(np.median(sds) / np.median(d1)) if np.median(d1) > 0 else None, float(np.median(vr)) if vr else None


def pooled_ar(panel):
    rows = []
    for c, s in panel.items():
        s = s.dropna()
        for y in s.index:
            if y - 1 in s.index:
                rows.append((c, y, s[y], s[y - 1]))
    f = pd.DataFrame(rows, columns=["c", "y", "v", "l"])
    if len(f) < 30:
        return None
    ec = sorted(f.c.unique())
    X = np.column_stack([f.l.values] + [(f.c == c).astype(float).values for c in ec])
    b, u = ols(f.v.values, X)
    se = dk_se(X, u, f.y.values, 2)
    T = f.groupby("c").size().mean()
    rho = b[0]
    rho_bc = min(rho + (1 + rho) / (T - 1), 0.999)    # Nickell (1981) bias, first order
    return {"rho": r(rho, 3), "rho_bc": r(rho_bc, 3), "se": r(se[0], 3), "n": int(len(f)), "hl": r(half_life(rho_bc), 1)}


def persistence(measures, comps):
    out = {}
    for k, pan in list(measures.items()) + list(comps.items()):
        econ = {}
        for c, s in pan.items():
            a = ar1(s)
            if a is None:
                continue
            rho, rbc, se, n = a
            econ[c] = {"rho": r(rho, 2), "rho_bc": r(rbc, 2), "se": r(se, 2), "n": n, "hl": r(half_life(rbc), 1),
                       "sd": r(s.std(), 2), "y0": int(s.index.min()), "y1": int(s.index.max())}
        pace, vr = speed(pan)
        out[k] = {"econ": econ, "pooled": pooled_ar(pan), "pace": r(pace, 1), "vr": r(vr, 2),
                  "median_hl": r(np.median([e["hl"] if e["hl"] is not None else 50 for e in econ.values()]), 1) if econ else None}
    return out


# ---------------------------------------------------------------- breaks and political turning points
def breaks_for(panel, min_seg=4):
    out = {}
    for c, s in panel.items():
        s = s.dropna()
        s = s[s.index >= 1990]
        if len(s) < 2 * min_seg + 2:
            continue
        b = mean_breaks(s.values, list(s.index), max_b=2, min_seg=min_seg)
        segs, cuts = [], [int(s.index.min())] + b + [int(s.index.max()) + 1]
        for i in range(len(cuts) - 1):
            seg = s[(s.index >= cuts[i]) & (s.index < cuts[i + 1])]
            segs.append({"from": cuts[i], "to": cuts[i + 1] - 1, "mean": r(seg.mean(), 2)})
        fitted = np.array([next(sg["mean"] for sg in segs if sg["from"] <= y <= sg["to"]) for y in s.index])
        r2 = 1 - ((s.values - fitted) ** 2).sum() / ((s.values - s.mean()) ** 2).sum() if b else 0.0
        out[c] = {"breaks": b, "segments": segs, "r2": r(r2, 2), "years": [int(s.index.min()), int(s.index.max())],
                  "shift": [r(segs[i + 1]["mean"] - segs[i]["mean"], 2) for i in range(len(b))]}
    return out


def political_events(ELEC):
    ev = {}
    for c, y, m, k, w in fx.POL_EVENTS:
        # an event late in the year acts mostly on the next year's average
        ev.setdefault(c, []).append({"y": y if m <= 9 else y + 1, "kind": k, "what": w, "year": y})
    el = {c: sorted({(y if m <= 9 else y + 1) for (y, m, k, cp) in l if cp}) for c, l in ELEC.items()}
    return ev, el


def alignment(brk, evyears, window=1, n_perm=5000):
    """Share of breaks within +/-window years of an event, against random break dates in each economy's datable
    range (same number of breaks, at least min_seg from the ends)."""
    hits, tot, details = 0, 0, []
    sims = np.zeros(n_perm)
    for c, b in brk.items():
        E = evyears.get(c, [])
        y0, y1 = b["years"]
        lo, hi = y0 + 4, y1 - 3
        for t in b["breaks"]:
            near = [e for e in E if abs(t - e) <= window]
            hits += bool(near)
            tot += 1
            details.append({"c": c, "y": t, "near": near})
        if b["breaks"] and hi > lo:
            cand = np.arange(lo, hi + 1)
            near_c = np.array([any(abs(t - e) <= window for e in E) for t in cand], dtype=float)
            k = len(b["breaks"])
            for i in range(n_perm):
                sims[i] += near_c[rng.choice(len(cand), size=min(k, len(cand)), replace=False)].sum()
    if tot == 0:
        return None
    p = float((sims >= hits).mean())
    return {"hits": hits, "n": tot, "share": r(hits / tot, 2), "expected": r(sims.mean() / tot, 2), "p": r(p, 3), "list": details}


def long_diff(panel, gov, span=10):
    """Change in the premium over `span` years against the change in governance over the same years, non-overlapping
    windows ending in the latest year, all economies pooled (economy-specific means removed)."""
    rows = []
    for c, s in panel.items():
        g = gov.get(c)
        if g is None:
            continue
        y1 = int(min(s.index.max(), g.index.max()))
        while True:
            y0 = y1 - span
            if y0 < max(s.index.min(), g.index.min()):
                break
            if y0 in s.index and y1 in s.index and y0 in g.index and y1 in g.index:
                rows.append({"c": c, "y0": y0, "y1": y1, "drp": s[y1] - s[y0], "dg": g[y1] - g[y0]})
            y1 = y0
    f = pd.DataFrame(rows)
    if len(f) < 8:
        return None
    X = np.column_stack([np.ones(len(f)), f.dg.values])
    b, u = ols(f.drp.values, X)
    se = nw_se(X, u, 0)
    return {"b": r(b[1], 2), "se": r(se[1], 2), "t": r(b[1] / se[1] if se[1] > 0 else None, 2), "n": int(len(f)),
            "corr": r(np.corrcoef(f.dg, f.drp)[0, 1], 2), "pts": [[x.c, int(x.y0), int(x.y1), r(x.dg, 3), r(x.drp, 2)] for x in f.itertuples()]}


# ---------------------------------------------------------------- lasting effects
def lp_shock(panel, outcomes, brk, H=8, ctrl=None):
    """Local projections, annual: y(t+h) - y(t-1) on the premium shock in t, split into the lasting part (the change
    in the segment mean at a dated break, spread over the break year) and the rest (the year's change in the premium
    minus that). Shocks in units of one within-economy SD of the annual change. Controls: one lag of the outcome's
    change and of the premium's change, last year's GDP growth; economy and year effects; Driscoll-Kraay SEs."""
    dp = {c: s.diff() for c, s in panel.items()}
    sd = pd.concat([v.dropna() for v in dp.values()]).std()
    lasting = {}
    for c, b in brk.items():
        for t, sh in zip(b["breaks"], b["shift"]):
            lasting[(c, t)] = sh
    out = {}
    for name, (lab, Y) in outcomes.items():
        res = {"label": lab, "lasting": [], "rest": [], "all": []}
        for h in range(H + 1):
            rows = []
            for c, y_ in Y.items():
                if c not in dp:
                    continue
                for t in dp[c].index:
                    d = dp[c].get(t, np.nan)
                    if not np.isfinite(d) or not all(k in y_.index for k in (t - 2, t - 1, t + h)):
                        continue
                    l_ = lasting.get((c, t), 0.0)
                    g_ = ctrl.get(c, pd.Series(dtype=float)).get(t - 1, np.nan) if ctrl else 0.0
                    rows.append({"c": c, "y": t, "dep": y_[t + h] - y_[t - 1], "lag": y_[t - 1] - y_[t - 2],
                                 "dlag": dp[c].get(t - 1, 0.0) if np.isfinite(dp[c].get(t - 1, np.nan)) else 0.0,
                                 "g": g_, "all": d / sd, "lasting": l_ / sd, "rest": (d - l_) / sd})
            f = pd.DataFrame(rows).dropna()
            if len(f) < 40 or f.c.nunique() < 4:
                continue
            ec, yr = sorted(f.c.unique()), sorted(f.y.unique())
            fe = [(f.c == c).astype(float).values for c in ec] + [(f.y == y).astype(float).values for y in yr[1:]]
            base = [f.lag.values, f.dlag.values, f.g.values]
            for spec, regs in (("split", ["lasting", "rest"]), ("all", ["all"])):
                X = np.column_stack([f[k].values for k in regs] + base + fe)
                b, u = ols(f.dep.values, X)
                se = dk_se(X, u, f.y.values, h + 1)
                for i, k in enumerate(regs):
                    res[k].append({"h": h, "b": r(b[i], 3), "se": r(se[i], 3), "n": int(len(f)),
                                   "n_ev": int((f.lasting != 0).sum()) if k == "lasting" else None})
        for k in ("all", "lasting", "rest"):
            res["v_" + k] = verdict(res[k]) if res[k] else ("none", 0)
        out[name] = res
    return out


def verdict(path, z=1.645):
    """lasting: significant with the same sign in at least three of years 4-8; early: significant in years 0-3 only;
    none otherwise. Returns (verdict, sign)."""
    late = [x for x in path if 4 <= x["h"] <= 8 and x["se"]]
    early = [x for x in path if x["h"] <= 3 and x["se"]]
    sig = lambda x: abs(x["b"]) > z * x["se"]
    for s in (1, -1):
        if sum(1 for x in late if sig(x) and np.sign(x["b"]) == s) >= 3:
            return "lasting", s
    e = [np.sign(x["b"]) for x in early if sig(x)]
    if e:
        return "early", int(e[0])
    return "none", 0


def outcome_panels(ser, vdem):
    def ind(code, f=None):
        if code not in ser.columns:
            return {}
        s = ser[code].dropna()
        out = {}
        for c in SEA:
            if c in s.index.get_level_values(0):
                x = s.loc[c].sort_index()
                x.index = x.index.astype(int)
                out[c] = f(x) if f else x
        return out

    ph = pd.read_csv(D("policy_horizons_panel.csv"))
    # Singapore's ratio jumps from 2 to 5 and back to 0.9 with classification changes in its transfers series: left out
    ratio = {c: np.log(g.set_index("year").ratio.dropna()) for c, g in ph.groupby("country") if g.ratio.notna().sum() > 8 and c != "SGP"}
    pubinv = {c: g.set_index("year").pubinv.dropna() for c, g in ph.groupby("country") if g.pubinv.notna().sum() > 8}
    emp = {c: pd.concat([ser.loc[c][k] for k in ("SL.AGR.EMPL.ZS", "SL.IND.EMPL.ZS", "SL.SRV.EMPL.ZS")], axis=1).dropna()
           for c in SEA if c in ser.index.get_level_values(0)}
    realloc = {}
    for c, e in emp.items():
        e.index = e.index.astype(int)
        if len(e) > 8:
            # cumulative reallocation: running sum of half the absolute changes in the three employment shares
            realloc[c] = (0.5 * e.diff().abs().sum(axis=1)).fillna(0).cumsum()
    growth = ind("NY.GDP.MKTP.KD.ZG")
    loggdp = {c: s.cumsum() for c, s in growth.items()}   # cumulative growth ~ 100 x log real GDP
    O = {"ratio": ("Policy horizon ratio (log x 100)", {c: 100 * s for c, s in ratio.items()}),
         "pubinv": ("Public investment, % of GDP", pubinv),
         "inv": ("Investment, % of GDP", ind("NE.GDI.TOTL.ZS")),
         "manf": ("Manufacturing, % of GDP", ind("NV.IND.MANF.ZS")),
         "mht": ("Medium/high-tech exports, % of manufactured exports", ind("TRD.X.MHT")),
         "realloc": ("Labour reallocation across farm, industry and services (cumulative, points)", realloc),
         "gdp": ("Real GDP (cumulative growth, %)", loggdp),
         "fdi": ("FDI inflows, % of GDP", ind("BX.KLT.DINV.WD.GD.ZS"))}
    return O, growth


def event_lps(measures, ELEC):
    ev = {k: set() for k in ("coup", "open", "irregular", "elec")}
    for c, y, m, k, _ in fx.POL_EVENTS:
        ev[k].add((c, y if m <= 9 else y + 1))
    for c, l in ELEC.items():
        for (y, m, k, cp) in l:
            if cp:
                ev["elec"].add((c, y))
    out = {}
    for k, pan in measures.items():
        out[k] = fx.event_lp({c: s.dropna() for c, s in pan.items()}, ev, H=5, fe_year=True)
    return out


# ---------------------------------------------------------------- main
def main():
    ser = fx.load_series()
    vdem = pd.read_csv(D("vdem_sea.csv"))
    ELEC = fx.elections()
    usd, cpi, fs = monthly_inputs()
    rates = fetch_rates()
    uc = us_cpi()
    M = {}
    if uc is not None:
        M["interest"], common, fint = interest_measure(rates, cpi, uc, fs)
    M["currency"], cur_m = currency_measure(usd, fs)
    M["misalign"] = misalign_measure()
    for k, v in M.items():
        print(k, {c: (int(s.index.min()), int(s.index.max())) for c, s in v.items()})

    # comparators on the same metrics
    gv = fx.gov_series(ser)
    vr = {c: g.set_index("year").v2x_rule.dropna() for c, g in vdem[vdem.year >= 1990].groupby("country")}
    O, growth = outcome_panels(ser, vdem)
    infl = {}
    if "FP.CPI.TOTL.ZG" in ser.columns:
        s = ser["FP.CPI.TOTL.ZG"].dropna()
        for c in SEA:
            if c in s.index.get_level_values(0):
                x = s.loc[c]
                x.index = x.index.astype(int)
                infl[c] = x[x.index >= 1990].clip(-5, 60)
    comps = {"wgi": gv, "vdem_rule": {c: 10 * s for c, s in vr.items()},
             "infl": infl, "growth": {c: s[s.index >= 1990] for c, s in growth.items()},
             "manf": {c: s[s.index >= 1990] for c, s in O["manf"][1].items()}}
    COMP_LAB = {"wgi": "Governance (WGI average)", "vdem_rule": "Rule of law (V-Dem, x10)", "infl": "Consumer price inflation",
                "growth": "Real GDP growth", "manf": "Manufacturing, % of GDP"}
    pers = persistence(M, comps)
    for k, v in pers.items():
        print("persistence", k, v["pooled"], "pace", v["pace"], "vr", v["vr"], "median hl", v["median_hl"])

    # breaks and politics
    BRK = {k: breaks_for(v) for k, v in M.items()}
    gbrk = {"wgi": breaks_for({c: s for c, s in gv.items()}), "vdem_rule": breaks_for(vr)}
    ev, el = political_events(ELEC)
    evy = {c: sorted({e["y"] for e in l}) for c, l in ev.items()}
    gby = {}
    for src in gbrk.values():
        for c, b in src.items():
            gby.setdefault(c, set()).update(b["breaks"])
    gby = {c: sorted(v) for c, v in gby.items()}
    align = {}
    for k, b in BRK.items():
        align[k] = {"pol": alignment(b, evy, 1), "elec": alignment(b, el, 0), "gov": alignment(b, gby, 2)}
        print("align", k, {kk: (vv["hits"], vv["n"], vv["expected"], vv["p"]) if vv else None for kk, vv in align[k].items()})

    LD = {}
    for k, pan in M.items():
        LD[k] = {"wgi": long_diff(pan, gv, 10), "vdem_rule": long_diff(pan, {c: 10 * s for c, s in vr.items()}, 10)}
        print("long diff", k, {kk: (vv["b"], vv["t"], vv["n"]) if vv else None for kk, vv in LD[k].items()})

    EV = event_lps(M, ELEC)
    for k, v in EV.items():
        print("events ->", k, {kk: [(x["b"], x["se"]) for x in vv if x["h"] in (0, 3, 5)] for kk, vv in v.items() if vv})

    # lasting effects: the premium itself first, then policy horizons and structural change
    LP = {}
    for k, pan in M.items():
        outs = {"self": (MEASURES[k], pan)}
        outs.update(O)
        LP[k] = lp_shock(pan, outs, BRK[k], H=8, ctrl=growth)
        for o, v in LP[k].items():
            a = {x["h"]: (x["b"], x["se"]) for x in v["all"]}
            L = {x["h"]: (x["b"], x["se"]) for x in v["lasting"]}
            print(f"LP {k} -> {o}: all h0 {a.get(0)} h4 {a.get(4)} h8 {a.get(8)} | lasting h4 {L.get(4)} h8 {L.get(8)}")

    def ser_out(pan):
        return {c: [[int(y), r(v, 2)] for y, v in s.dropna().items()] for c, s in pan.items()}

    out = {"generated": date.today().isoformat(), "measures": MEASURES, "short": SHORT, "comp_labels": COMP_LAB,
           "series": {k: ser_out(v) for k, v in M.items()},
           "persistence": pers, "breaks": BRK, "gov_breaks": gbrk, "events": {c: l for c, l in ev.items()},
           "elections": el, "align": align, "long_diff": LD, "event_lp": EV, "kinds": fx.POL_KIND, "lp": LP,
           "outcomes": {k: v[0] for k, v in O.items()},
           "interest_common": {int(y): r(v, 2) for y, v in common.items()} if uc is not None else {},
           "interest_src": rates.groupby("country").src.first().to_dict(),
           "sources": {"rates": "IMF Monetary and Financial Statistics, interest rates (IMF.STA:MFS_IR, deposit rate) for BRN IDN MMR MYS PHL THA; "
                                "World Bank WDI deposit interest rate (FR.INR.DPST, via Data360) for SGP VNM LAO",
                       "us": "Federal funds rate (Federal Reserve, data/ext_fin.csv); US consumer prices (BIS WS_LONG_CPI)",
                       "currency": "BIS exchange rates and broad dollar index, US 10-year yield, IMF crude oil price (data/fx_monthly.csv, data/ext_fin.csv)",
                       "misalign": "SEASC behavioural equilibrium exchange rate, core model (data/fx.json)",
                       "governance": "World Bank WGI; V-Dem v16 (CC BY-SA 4.0)",
                       "outcomes": "World Bank WDI (data/series.csv); Policy horizons panel (data/policy_horizons_panel.csv)"}}

    def clean(o):
        if isinstance(o, dict):
            return {str(k): clean(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [clean(v) for v in o]
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating, float)):
            return r(o, 4)
        return o
    json.dump(clean(out), open(D("risk_dynamics.json"), "w"), separators=(",", ":"))
    print("wrote risk_dynamics.json")


if __name__ == "__main__":
    main()
