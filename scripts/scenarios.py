"""Driver-speed scenarios to the end of the 10-year window (currently 2035): how economic
potential and resilience could differ if each group of drivers (slow, medium, fast) moved
faster or slower than its recent trend.

Writes data/scenarios.json, read by the "Scenarios by driver speed" panel on the Economic
potential tab. Runs in update-indicators after driver_importance.py. Builds on:
  potential.py          the supply-side baseline (data/potential.csv, potential_meta.json);
                        its window rolls with the data, and so does this one
  driver_importance.py  the driver panel, speed tiers, deep-downturn scarring (hysteresis)
  turning_points.py     severe-shock loss given the internal state (stress block)

What a scenario is
  Baseline: potential.py's baseline. Every driver continues its recent path.
  "Faster" for a group: each of its drivers moves, on top of the baseline, by one typical
  move at the group's own speed, in the direction development and policy usually aim for
  (DIRECTION). The move is phased in over the group's adjustment period (fast drivers 2
  years, medium 5, slow 10) and then held; its size is the median absolute change over
  that period across economies since 1991 (farm share in proportional terms). "Slower" is
  the same move in the other direction, except that the farm share stops falling rather
  than rising again. "All" moves every group. So each move is one that
  economies here have actually made, and each group's speed decides how much of it is in
  place by 2030 and by 2035.
  Working-age share follows the UN projection in every scenario (it cannot be moved much
  within 10 years); income is not set: it follows from the projected growth.

How a move changes potential growth (per person, percentage points a year)
  farm share of jobs   reallocation gain, as in potential.py: P = s_a + (1 - s_a) R
  female participation overall participation moves by half as much (women are about
                       half the working-age population); labour share x change in log
                       participation
  tertiary enrolment   new graduates enter the workforce 4 years after enrolment; each
                       cohort is 1/40 of the workforce; 4 extra years of schooling at
                       the PWT return for schooling beyond 8 years (6.8% a year)
  investment rate      capital accumulation, as in potential.py (g_K = s / (K/Y) - delta,
                       K/Y evolving)
  governance, manufacturing and technology exports
                       productivity (TFP) +/- TFP_SHIFT at full phase-in, the same size
                       as the reform / downside scenarios on the potential panel. This is
                       an assumption: out of sample the medium drivers predict little of
                       future growth in this data (Methods, driver importance).
  catch-up             higher income lowers later growth (the income coefficient from the
                       slow-driver regression of 10-year growth, across economies)
  Urbanisation, openness, reserves, the current account, inflation, FDI and public debt
  move in the scenarios but have no potential-growth channel here; the last five act on
  resilience.

How a move changes resilience
  1. Odds of a deep downturn (growth at least 5 points below its previous 5-year average
     at some point in the next 5 years). Within-economy regression of that worst-year
     shortfall on the fast drivers at the start of the window (the one resilience model
     that predicts out of sample, R2 about 15% at 5 years); odds from a normal
     distribution of the residuals. Range: the same calculation with each economy left
     out of the fit in turn (lowest and highest).
  2. Expected lasting loss: odds of a deep downturn over the decade (two 5-year windows)
     x the GDP per person still missing 10 years after a deep downturn (hysteresis).
  3. Growth lost if a severe shock hits (turning_points.py stress method), with public
     debt moved by the scenario and the shrinking working-age state following the UN
     projection.

About nine economies, annual data since 1991. Scenarios, not forecasts.
"""
import json, math, warnings
from datetime import date

import numpy as np
import pandas as pd

import driver_importance as di
import turning_points as tp

warnings.filterwarnings("ignore")
D = "data/"

TFP_SHIFT = 0.5          # pp a year at full phase-in (= potential.py reform/downside TFP)
PHASE = {"fast": 2, "medium": 5, "slow": 10}   # years to full move
COHORT = 1 / 40          # share of the workforce replaced by a new cohort each year
TERT_YEARS, TERT_LAG, TERT_RET = 4, 4, 0.068
DEEP = 5.0
SHK_H = 5
# drivers moved in the scenarios: favourable direction (+1 up, -1 down) and channel
DIRECTION = {
    "agr": -1, "flfp": 1, "urb": 1,                                     # slow
    "gov": 1, "manf": 1, "mht": 1, "tert": 1, "open": 1, "debt": -1,    # medium
    "inv": 1, "rsv": 1, "ca": 1, "infl": -1, "fdi": 1,                  # fast
}
CHANNEL = {"agr": "reallocation", "flfp": "participation", "tert": "human capital", "inv": "capital",
           "gov": "productivity", "manf": "productivity", "mht": "productivity",
           "rsv": "resilience", "ca": "resilience", "infl": "resilience", "fdi": "resilience", "debt": "resilience",
           "urb": None, "open": None}
GROUPS = ("slow", "medium", "fast")
SCEN = ["baseline"] + [f"{g}_{d}" for g in GROUPS + ("all",) for d in ("faster", "slower")]


def tier_of(k, tiers):
    return tiers.get(k) or "medium"


LOG_MOVE = {"agr"}   # moved in proportion (a 6-point fall in Singapore's 0.1% farm share is impossible)


def sizes(X, tiers):
    """One typical move at the group's own speed: the median absolute change over the
    group's phase-in period (2, 5 or 10 years) since 1991, pooled over economies.
    Farm share in logs (proportional change)."""
    out = {}
    for k in DIRECTION:
        n = PHASE[tier_of(k, tiers)]
        x = np.log(X[k].clip(lower=0.05)) if k in LOG_MOVE else X[k]
        d = (x.groupby(level=0).shift(-n) - x)
        d = d[X.index.get_level_values(1) >= di.START].dropna()
        out[k] = round(float(d.abs().median()), 3)
    return out


def moves(scen, tiers, size, years, y0):
    """Shift of each driver from its baseline path, by year."""
    if scen == "baseline":
        return {k: np.zeros(len(years)) for k in DIRECTION}
    g, d = scen.split("_")
    sgn = 1 if d == "faster" else -1
    out = {}
    for k, dirn in DIRECTION.items():
        t = tier_of(k, tiers)
        if g != "all" and t != g:
            out[k] = np.zeros(len(years)); continue
        ph = np.minimum(1.0, (years - y0) / PHASE[t])
        out[k] = sgn * dirn * size[k] * ph
    return out


def latest(X, c, k):
    s = X.loc[c, k].dropna() if (c in X.index.get_level_values(0)) else pd.Series(dtype=float)
    return float(s.iloc[-1]) if len(s) else None


# ---------------------------------------------------------------- potential
def potential_paths(c, meta, base, mv, years, y0, b_inc):
    """Per-person potential growth by year under a scenario, and its parts."""
    m = meta["economies"][c]
    alpha, delta = m["alpha"], m["delta"]
    n = len(years)
    parts = {k: np.zeros(n) for k in ("reallocation", "participation", "human capital", "capital", "productivity", "catch-up")}
    # reallocation: baseline farm share path as in potential.py
    sa0, lam, R = m.get("agri_emp_share"), m.get("agri_decline_rate") or 0.0, m.get("nonfarm_farm_productivity_ratio")
    if sa0 is not None and R:
        start = meta["start"]
        sa_b = sa0 / 100 * np.exp(-lam * (years - (start - 1)))
        sa_b = np.maximum(0.02, sa_b)
        sa_b0 = max(0.02, sa0 / 100 * math.exp(-lam * (y0 - (start - 1))))
        sa_s = np.clip(sa_b * np.exp(mv["agr"]), 0.001, 0.95)
        # slowest case: farm exit stalls; the farm share does not rise above where it starts
        sa_s = np.where(mv["agr"] > 0, np.minimum(sa_s, np.maximum(sa_b, sa_b0)), sa_s)
        P = lambda s: s + (1 - s) * R
        prev_b, prev_s = np.r_[sa_b0, sa_b[:-1]], np.r_[sa_b0, sa_s[:-1]]
        parts["reallocation"] = 100 * (np.log(P(sa_s) / P(prev_s)) - np.log(P(sa_b) / P(prev_b)))
    # participation
    lfpr = m.get("lfpr") or 65.0
    dl = 0.5 * mv["flfp"]
    lev = np.log((lfpr + dl) / lfpr)
    parts["participation"] = 100 * alpha * np.diff(np.r_[0.0, lev])
    # tertiary: average extra schooling in the workforce
    yrs = np.zeros(n)
    for i, y in enumerate(years):
        enrol = [mv["tert"][j] for j, s in enumerate(years) if s <= y - TERT_LAG]
        yrs[i] = COHORT * TERT_YEARS * sum(e / 100 for e in enrol)
    parts["human capital"] = 100 * alpha * TERT_RET * np.diff(np.r_[0.0, yrs])
    # productivity
    tfp_on = np.abs(mv["gov"]) > 0
    if tfp_on.any():
        t = tier_of("gov", di.speed_tiers())
        sgn = np.sign(mv["gov"])
        parts["productivity"] = sgn * TFP_SHIFT * np.minimum(1.0, (years - y0) / PHASE[t])
    # capital: same accumulation as potential.py, baseline and scenario side by side
    ky_b = ky_s = m["k_y_start"]
    s0 = m["investment_rate"]
    gyb = base["potential_growth"].values
    cap = np.zeros(n)
    for i in range(n):
        gk_b = 100 * (max(5.0, s0) / 100 / ky_b - delta)
        gk_s = 100 * (max(5.0, s0 + mv["inv"][i]) / 100 / ky_s - delta)
        cap[i] = (1 - alpha) * (gk_s - gk_b)
        gys = gyb[i] + cap[i]
        ky_b *= math.exp((gk_b - gyb[i]) / 100)
        ky_s *= math.exp((gk_s - gys) / 100)
    parts["capital"] = cap
    # catch-up: the income gap closes faster when growth is higher
    g = base["per_capita_growth"].values.copy()
    extra = sum(parts[k] for k in parts if k != "catch-up")
    cu = np.zeros(n); gap = 0.0
    for i in range(n):
        cu[i] = b_inc * gap
        gap += extra[i] + cu[i]
    parts["catch-up"] = cu
    total = g + extra + cu
    return total, parts


# ---------------------------------------------------------------- resilience
TRAIL = 10   # fast drivers enter as their gap from the previous 10 years' average (booms, buffer build-ups)


def trailing_gap(x):
    return x - x.shift(1).rolling(TRAIL, min_periods=TRAIL - 2).mean()


def shortfall_model(X, tiers):
    fast = [k for k in di.IMP if tiers.get(k) == "fast" and k not in di.WORLD]
    dev = X[fast].groupby(level=0).transform(trailing_gap)
    d = di.window(X, SHK_H)[["shk"]].join(dev).dropna()
    mu = d.shk.groupby(level=0).mean()
    dd = d.copy(); dd["shk"] = d.shk - d.shk.groupby(level=0).transform("mean")
    def fit(f):
        return np.linalg.lstsq(dd.loc[f, fast].values, dd.loc[f, "shk"].values, rcond=None)[0]
    b = fit(np.ones(len(dd), bool))
    resid = dd.shk.values - dd[fast].values @ b
    cs = dd.index.get_level_values(0)
    loo = {c: fit(cs != c) for c in cs.unique()}
    cv = di.cv_r2(dd, "shk", fast)
    share = float((d.shk >= DEEP).mean())
    return dict(cols=fast, b=b, loo=loo, sigma=float(resid.std(ddof=len(fast))), mu=mu, cv=round(max(0.0, cv), 3), n=len(dd), share=share)


def norm_sf(x):
    return 0.5 * math.erfc(x / math.sqrt(2))


def deep_odds(sm, c, dev, b):
    pred = float(sm["mu"].loc[c] + np.dot(b, dev))
    return norm_sf((DEEP - pred) / sm["sigma"]), pred


def main():
    tiers = di.speed_tiers()
    X = di.panel()
    meta = json.load(open(D + "potential_meta.json"))
    pot = pd.read_csv(D + "potential.csv")
    tpj = json.load(open(D + "turning_points.json"))
    dij = json.load(open(D + "driver_importance.json"))
    stress = tpj["stress"]
    gap10 = abs(dij["hysteresis"]["gap10"])
    W0, END = meta["window_start"], meta["end"]
    y0 = W0 - 1
    years = np.arange(W0, END + 1)
    size = sizes(X, tiers)
    # catch-up coefficient: income (log x 100) in the slow-driver regression of 10-year growth, across economies
    d10 = di.window(X, 10)
    slow = [k for k in di.IMP if tiers.get(k) == "slow"]
    Z = np.column_stack([np.ones(len(d10)), d10[slow].values])
    b_inc = float(np.linalg.lstsq(Z, d10.pot.values, rcond=None)[0][1 + slow.index("inc")])
    b_inc = min(0.0, b_inc)
    sm = shortfall_model(X, tiers)
    # UN working-age share projections for the shrinking-workforce state
    wpp = pd.read_csv(D + "wpp_projections.csv")
    wpp = wpp[wpp.indicator == "WPP.POP.1564.ZS"].pivot(index="year", columns="country", values="value")
    wa_hist = X["wa"].unstack(0)
    F = tp.features(tp.load_panel().pivot_table(index=["country", "year"], columns="indicator", values="value"),
                    pd.read_csv(D + "tp_external.csv").set_index("year"),
                    (lambda e: e[e.year < date.today().year].groupby(["series", "year"]).value.mean().unstack(0))(
                        (lambda e: e.assign(year=e.period.str[:4].astype(int)))(pd.read_csv(D + "ext_fin.csv"))))
    base_sd = lambda k: F[~F.country.isin(tp.EXCL_REG | ({"SGP"} if k == "gdebt" else set()))][k].dropna()
    st_mu = {k: float(base_sd(k).mean()) for k in ("gdebt", "demog_weak")}
    st_sd = {k: float(base_sd(k).std()) for k in ("gdebt", "demog_weak")}

    econ = [c for c in meta["economies"] if c in X.index.get_level_values(0)]
    res = {}
    for c in econ:
        base = pot[(pot.country == c) & (pot.scenario == "baseline")].set_index("year").reindex(years)
        if base.potential_growth.isna().any():
            continue
        start_vals = {k: latest(X, c, k) for k in DIRECTION}
        # fast drivers: history to y0, then held at the latest value (baseline) plus the scenario move
        hist = {k: X.loc[c, k].loc[:y0].dropna() for k in sm["cols"]}
        z0 = dict(stress["countries"].get(c, {}).get("z", {}))
        out = {}
        for s in SCEN:
            mv = moves(s, tiers, size, years, y0)
            g, parts = potential_paths(c, meta, base, mv, years, y0, b_inc)
            level = 100 * np.exp(np.cumsum(g) / 100)
            # resilience: odds of a deep downturn in the 5 years after each year from y0
            odds = {}
            paths = {}
            for k in sm["cols"]:
                h = hist[k]
                last = float(h.iloc[-1]) if len(h) else 0.0
                fut = pd.Series(last + mv[k], index=years)
                paths[k] = pd.concat([h[h.index < W0], fut])
            for yy in range(y0, END - SHK_H + 1):
                dev = []
                for k in sm["cols"]:
                    pth = paths[k]; prev = pth[(pth.index < yy) & (pth.index >= yy - TRAIL)]
                    dev.append(float(pth.get(yy, np.nan) - prev.mean()) if len(prev) >= TRAIL - 2 and yy in pth.index else 0.0)
                dev = np.nan_to_num(np.array(dev))
                p, pred = deep_odds(sm, c, dev, sm["b"])
                lo_hi = [deep_odds(sm, c, dev, b)[0] for cc, b in sm["loo"].items() if cc != c] + [p]
                odds[yy] = (p, min(lo_hi), max(lo_hi), pred)
            w1, w2 = odds[y0], odds[y0 + SHK_H]
            dec = 1 - (1 - w1[0]) * (1 - w2[0])
            dec_lo = 1 - (1 - w1[1]) * (1 - w2[1]); dec_hi = 1 - (1 - w1[2]) * (1 - w2[2])
            # severe-shock loss at y0, y0+5, y0+10 (public debt moved; workforce state from UN projection)
            shock = {}
            for yy in (y0, y0 + 5, END):
                z = dict(z0)
                i = yy - W0
                if c != "SGP" and i >= 0:
                    z["gdebt"] = z.get("gdebt", 0.0) + mv["debt"][i] / st_sd["gdebt"]
                if c in wpp and yy > y0:
                    wa_now = wpp.at[yy, c] if yy in wpp.index else None
                    wa_5 = wpp.at[yy - 5, c] if (yy - 5) in wpp.index else wa_hist[c].get(yy - 5)
                    if wa_now is not None and wa_5 is not None:
                        z["demog_weak"] = (-(wa_now - wa_5) - st_mu["demog_weak"]) / st_sd["demog_weak"]
                z = {k: min(tp.Z_CAP[1], max(tp.Z_CAP[0], v)) for k, v in z.items()}
                sh, loss = tp.stress_loss(z, stress["coef"], stress["size"], stress["boom_effect"], 10)
                shock[str(yy)] = [sh, round(loss, 2)]
            out[s] = dict(
                g=[round(float(v), 3) for v in g],
                level=[round(float(v), 2) for v in level],
                g5=round(float(g[:5].mean()), 2), g10=round(float(g.mean()), 2),
                g_late=round(float(g[5:].mean()), 2),
                parts={k: [round(float(np.mean(v[:5])), 3), round(float(np.mean(v[5:])), 3)] for k, v in parts.items()},
                odds={str(k): [round(v[0], 3), round(v[1], 3), round(v[2], 3)] for k, v in odds.items()},
                odds10=[round(dec, 3), round(dec_lo, 3), round(dec_hi, 3)],
                scar=[round(dec * gap10, 1), round(dec_lo * gap10, 1), round(dec_hi * gap10, 1)],
                shock=shock,
                drivers={k: [None if start_vals[k] is None else round(min(start_vals[k], start_vals[k] * math.exp(float(mv[k][i]))) if k in LOG_MOVE and mv[k][i] > 0 else start_vals[k] * math.exp(float(mv[k][i])) if k in LOG_MOVE else start_vals[k] + float(mv[k][i]), 2)
                             for i in (4, len(years) - 1)]
                         for k in DIRECTION if s != "baseline" and np.any(mv[k])},
            )
        res[c] = dict(start=start_vals, scen=out)
    # regional summary: average over economies of each scenario's difference from the baseline
    i5 = 4
    summ = {}
    for sc in SCEN[1:]:
        dif = lambda f: round(float(np.mean([f(res[c]["scen"][sc]) - f(res[c]["scen"]["baseline"]) for c in res])), 3)
        summ[sc] = dict(level5=dif(lambda v: v["level"][i5]), level10=dif(lambda v: v["level"][-1]),
                        g5=dif(lambda v: v["g5"]), g_late=dif(lambda v: v["g_late"]),
                        odds10=dif(lambda v: v["odds10"][0]), scar=dif(lambda v: v["scar"][0]),
                        shock=dif(lambda v: v["shock"][str(END)][1]))
    drivers = {k: dict(label=di.ALL[k][0], tier=tier_of(k, tiers), dir=v, size=size[k], channel=CHANNEL[k], phase=PHASE[tier_of(k, tiers)])
               for k, v in DIRECTION.items()}
    out = dict(generated=str(date.today()), window=[W0, END], origin=y0, scenarios=SCEN, groups=list(GROUPS), drivers=drivers,
               phase=PHASE, tfp_shift=TFP_SHIFT, catchup=round(b_inc, 4), deep=DEEP, gap10=gap10,
               shortfall=dict(cols=sm["cols"], b=[round(float(v), 3) for v in sm["b"]], sigma=round(sm["sigma"], 2), cv=sm["cv"], n=sm["n"], h=SHK_H, trail=TRAIL, share=round(sm["share"], 3)),
               tertiary=dict(lag=TERT_LAG, years=TERT_YEARS, cohort=COHORT, ret=TERT_RET),
               summary=summ, economies=res,
               note="Scenarios, not forecasts: about nine economies, associations from annual data since 1991, and a stated assumption for productivity.")
    json.dump(out, open(D + "scenarios.json", "w"), separators=(",", ":"), allow_nan=False)
    print("sizes", size)
    print("catch-up", round(b_inc, 4), "| shortfall model", dict(zip(sm["cols"], np.round(sm["b"], 3))), "sigma", round(sm["sigma"], 2), "cv", sm["cv"])
    for g, v in summ.items():
        print(g, v)
    for c in res:
        b = res[c]["scen"]["baseline"]
        print(c, "base g5", b["g5"], "late", b["g_late"], "odds10", b["odds10"], "scar", b["scar"], "shock", b["shock"],
              "| all+ g10", res[c]["scen"]["all_faster"]["g10"], "all- g10", res[c]["scen"]["all_slower"]["g10"])


if __name__ == "__main__":
    main()
