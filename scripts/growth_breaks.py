"""Breaks in real GDP growth: how long the new growth rate lasted, and which structural
variables (slow, medium, fast) go with upward and downward breaks.

Writes data/growth_breaks.json (read by the "How long growth breaks last" panel on the
Structural breaks tab), data/growth_breaks.csv (one row per break) and
data/growth_breaks_drivers.csv (one row per variable, timing and direction).
Runs in update-indicators after turning_points.py (uses its speed tiers and turning points).

1. durations - Bai-Perron least-squares breaks in MEAN growth (scripts/breaks.py instead lets
   each regime have its own trend), at least 5 years apart, 0-5 breaks chosen by BIC.
   Duration = years from the break to the next break; "ongoing" if it reaches the last year.
   Kinds: up; slower (down, new average >= 1%); collapse (down, new average < 1%).
   p_any = bootstrap p-value of the one-break supF against an AR(1) series with no break.
2. drivers - for each structural variable, three timings around a break in year t:
     level  = average of t-3..t-1, after removing economy and year averages
              (so: unusually high for this economy, compared with the region that year);
     before = change from t-6 to t-1;   after = change from t-1 to t+4.
   Each is standardised within the economy and averaged over the up and the down events.
   The main event set is the turning points (18 up, 23 down when first run) because the mean
   breaks are too few to test; the mean breaks serve as a check on the sign.
   p-values: event years are moved at random 5,000 times. Events within a year of each other
   in different economies move together (they are one shock, e.g. 1997-98), and events stay on
   their own side of 1990 (most series start about then). All variables are moved jointly, so
   the test of each speed tier as a whole allows for overlap between variables.
   q = Benjamini-Hochberg false discovery rate over all variable-level tests.
   "consistent" = p < 0.05, same sign and at least half the size when any one economy or the
   1995-1999 events are dropped, and not the opposite sign in the mean breaks
   (check = same / opposite / few, "few" when under 4 of them have data).
Associations only: about ten economies, and growth itself moves many of the "after" changes.
"""
import csv, json, math, warnings
from datetime import date

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
D = "data/"
H, MAXB, NBOOT = 5, 5, 1000
NSIM, ERA, MIN_EV, MIN_CHECK = 5000, 1990, 8, 4
GROWTH = "NY.GDP.MKTP.KD.ZG"
# growth itself, or measures built from GDP growth: they would move with a break by construction
SKIP = {GROWTH, "GA.TFP", "GA.CAPITAL", "NY.GDP.PCAP.PP.KD", "SL.GDP.PCAP.EM.KD", "NV.IND.MANF.KD", "GC.DOD.TOTL.GD.ZS"}
LOGS = {"EN.GHG.CO2.PC.CE.AR5", "SCT.PAT.PM"}
TIMINGS = ["level", "before", "after"]


# ---------------------------------------------------------------- 1. durations
def fit(y):
    """Least-squares mean shifts by dynamic programming: {m: (SSR, breaks)} and the BIC choice."""
    n = len(y); c1 = np.r_[0, np.cumsum(y)]; c2 = np.r_[0, np.cumsum(y * y)]
    cost = lambda i, j: c2[j] - c2[i] - (c1[j] - c1[i]) ** 2 / (j - i)
    V = [[cost(0, j) if j >= H else np.inf for j in range(n + 1)]]; P = [None]
    for m in range(1, MAXB + 1):
        v, p = [np.inf] * (n + 1), [0] * (n + 1)
        for j in range((m + 1) * H, n + 1):
            v[j], p[j] = min((V[m - 1][k] + cost(k, j), k) for k in range(m * H, j - H + 1))
        V.append(v); P.append(p)
    out = {}
    for m in range(MAXB + 1):
        if not np.isfinite(V[m][n]): continue
        pos, j = [], n
        for q in range(m, 0, -1): j = P[q][j]; pos.append(j)
        out[m] = (V[m][n], pos[::-1])
    bic = {m: n * math.log(s / n) + (2 * m + 1) * math.log(n) for m, (s, _) in out.items()}
    return out, min(bic, key=bic.get)


def p_any(y, rng):
    n = len(y); o, _ = fit(y); F = o[0][0] / o[1][0]
    e = y - y.mean(); r = max(0, np.corrcoef(e[1:], e[:-1])[0, 1]); sd = y.std() * math.sqrt(1 - r * r)
    k = np.arange(H, n - H + 1); hit = 0
    for _ in range(NBOOT):
        u = rng.normal(0, sd, n + 30); x = np.zeros(n + 30)
        for t in range(1, n + 30): x[t] = r * x[t - 1] + u[t]
        x = x[30:]; c = np.cumsum(x); c2 = np.sum(x * x)
        s1 = c2 - c[k - 1] ** 2 / k - (c[-1] - c[k - 1]) ** 2 / (n - k)
        hit += (c2 - c[-1] ** 2 / n) / s1.min() >= F
    return hit / NBOOT


def durations(s):
    rng = np.random.default_rng(1); regimes, breaks = {}, []
    for c, g in s[s.indicator == GROWTH].groupby("country"):
        g = g.set_index("year").value.sort_index(); y, yr = g.values, g.index
        o, m = fit(y); e = [0] + o[m][1] + [len(y)]
        R = [dict(first=int(yr[a]), last=int(yr[b - 1]), mean=round(float(y[a:b].mean()), 1), kind="first") for a, b in zip(e, e[1:])]
        p = p_any(y, rng)
        for r0, r1, a0, a, b in zip(R, R[1:], e, e[1:], e[2:]):
            sh = y[a:b].mean() - y[a0:a].mean()
            r1["kind"] = "up" if sh > 0 else "slower" if y[a:b].mean() >= 1 else "collapse"
            breaks.append(dict(country=c, year=r1["first"], kind=r1["kind"], before=r0["mean"], after=r1["mean"], shift=round(float(sh), 1),
                               last=r1["last"], duration=r1["last"] - r1["first"] + 1, ongoing=bool(b == len(y)), p_any=round(p, 3)))
        regimes[c] = dict(p_any=round(p, 3), regimes=R)
    return regimes, breaks


# ---------------------------------------------------------------- 2. drivers
def measures(s, ids, C, Y):
    """Array [timing, variable, economy, year] of within-economy z-scores."""
    Z = np.full((3, len(ids), len(C), len(Y)), np.nan)
    for i, k in enumerate(ids):
        x = s[s.indicator == k].pivot(index="year", columns="country", values="value").reindex(index=Y, columns=C)
        if k in LOGS: x = np.log(x.where(x > 0)) * 100
        x = x.interpolate(limit=2, limit_area="inside")
        # two-way demeaning on an unbalanced panel, by alternating projections
        r = x.copy()
        for _ in range(50):
            r = r.sub(r.mean(axis=1), axis=0); r = r - r.mean()
        r = r.where(x.notna().sum(axis=1) >= 5)   # regional average needs at least 5 economies
        lv = r.rolling(3, min_periods=2).mean().shift(1)
        for t, d in enumerate([lv, (x - x.shift(5)).shift(1), x.shift(-4) - x.shift(1)]):
            ok = d.count() >= 10
            z = (d - d.mean()) / d.std().where(lambda v: v > 1e-9)
            z.loc[:, ~ok] = np.nan; Z[t, i] = z.T.values
    return Z


def stat(Z, ci, yi):
    """sum/sqrt(n) and n for events (ci, yi); yi may have a leading simulation axis."""
    v = Z[:, :, ci, yi]                     # [timing, var, (sim,) event]
    n = np.isfinite(v).sum(-1); tot = np.nansum(v, -1)
    return np.where(n > 0, tot / np.sqrt(np.maximum(n, 1)), np.nan), n


def clusters(ev):
    """Group events whose years are within one year of the previous one (one common shock), within an era."""
    out = []
    for e in sorted(ev, key=lambda e: e[1]):
        g = out[-1] if out else None
        if g and e[1] - g[-1][1] <= 1 and (e[1] >= ERA) == (g[-1][1] >= ERA) and e[0] not in [x[0] for x in g]: g.append(e)
        else: out.append([e])
    return out


def simulate(ev, C, Y, span, rng):
    """Random event years [sim, event] with clusters moved together inside the era and each economy's datable span."""
    cs, ci, cols = clusters(ev), [], []
    for g in cs:
        lo, hi = (ERA, 9999) if g[0][1] >= ERA else (0, ERA - 1)
        off = [d for d in range(-60, 61) if all(max(lo, span[c][0]) <= y + d <= min(hi, span[c][1]) for c, y in g)]
        d = rng.choice(off, NSIM)
        for c, y in g: ci.append(C.index(c)); cols.append(y + d - Y[0])
    return np.array(ci), np.stack(cols, 1)


def drivers(s, tp, breaks):
    ids = [r["id"] for r in tp["speed"] if not r.get("world") and r["id"] not in SKIP]
    meta = {r["id"]: r for r in tp["speed"]}
    ev = {t: [(r["country"], r["year"]) for r in tp["turning"] if r["type"] == t] for t in ("up", "down")}
    chk = {"up": [(b["country"], b["year"]) for b in breaks if b["kind"] == "up"],
           "down": [(b["country"], b["year"]) for b in breaks if b["kind"] != "up"]}
    C = sorted({c for v in ev.values() for c, _ in v})
    s = s[s.country.isin(C)]
    g = s[s.indicator == GROWTH].groupby("country").year.agg(["min", "max"])
    span = {c: (int(g.loc[c, "min"]) + 7, int(g.loc[c, "max"]) - 6) for c in C}
    Y = list(range(1955, int(s.year.max()) + 1))
    Z = measures(s, ids, C, Y); rng = np.random.default_rng(7)
    ix = lambda E: (np.array([C.index(c) for c, _ in E], int), np.array([y - Y[0] for _, y in E], int))
    rows, tiers = [], []
    tier = np.array([meta[k]["tier"] for k in ids])
    for typ in ("up", "down"):
        T, n = stat(Z, *ix(ev[typ]))
        ci, ys = simulate(ev[typ], C, Y, span, rng)
        ST = np.empty((3, len(ids), NSIM))
        for a in range(0, NSIM, 500):
            t_, n_ = stat(Z, ci, ys[a:a + 500]); ST[:, :, a:a + 500] = np.where(n_ >= 4, t_, np.nan)
        use = n >= MIN_EV
        mu, sd = np.nanmean(ST, -1), np.nanstd(ST, -1)
        A, SA = np.abs((T - mu) / sd), np.abs((ST - mu[..., None]) / sd[..., None])
        cnt = np.isfinite(SA).sum(-1)
        p = (1 + np.nansum(SA >= A[..., None] - 1e-12, -1)) / (1 + cnt)
        SP = np.where(np.isfinite(SA), SA >= np.nanquantile(SA, .95, axis=-1)[..., None], np.nan)  # sims "significant" at 5%
        Tc, nc = stat(Z, *ix(chk[typ]))
        noafc = [e for e in ev[typ] if not 1995 <= e[1] <= 1999]
        Ta, na = stat(Z, *ix(noafc))
        loo = [stat(Z, *ix([e for e in ev[typ] if e[0] != c])) for c in C]
        for t, tm in enumerate(TIMINGS):
            for i, k in enumerate(ids):
                if not use[t, i]: continue
                m = T[t, i] / math.sqrt(n[t, i])
                keeps = lambda S_, N_: N_ >= 4 and np.isfinite(S_) and (S_ / math.sqrt(N_)) * m > 0.5 * m * m
                ec = float(Tc[t, i] / math.sqrt(nc[t, i])) if nc[t, i] else None
                r_loo = all(keeps(a[t, i], b[t, i]) for a, b in loo); r_afc = bool(keeps(Ta[t, i], na[t, i]))
                r_chk = "few" if nc[t, i] < MIN_CHECK else "same" if ec * m > 0 else "opposite"
                rows.append(dict(type=typ, timing=tm, id=k, name=meta[k]["name"], tier=meta[k]["tier"], sub=meta[k]["sub"], n=int(n[t, i]),
                                 z=round(float(m), 2), p=round(float(p[t, i]), 4), check_z=None if ec is None else round(ec, 2), check_n=int(nc[t, i]),
                                 loo=bool(r_loo), no_afc=r_afc, check=r_chk, consistent=bool(p[t, i] < .05 and r_loo and r_afc and r_chk != "opposite")))
            for tr in ("slow", "medium", "fast"):
                w = use[t] & (tier == tr)
                if w.sum() < 3: continue
                obs, sim = float(np.mean(A[t, w] ** 2)), np.nanmean(SA[t, w] ** 2, 0)
                k = int((p[t, w] < .05).sum()); ks = np.nanmean(SP[t, w], 0) * w.sum()
                tiers.append(dict(type=typ, timing=tm, tier=tr, n_vars=int(w.sum()), n_sig=k, expected=round(float(.05 * w.sum()), 1),
                                  sim95=round(float(np.quantile(ks, .95)), 1), p=round(float((1 + (sim >= obs).sum()) / (1 + NSIM)), 4)))
    P = np.array([r["p"] for r in rows]); o = np.argsort(P); q = np.empty(len(P))
    q[o] = np.minimum.accumulate((P[o] * len(P) / np.arange(1, len(P) + 1))[::-1])[::-1]
    for r, v in zip(rows, q): r["q"] = round(float(min(v, 1)), 3)
    rows.sort(key=lambda r: (r["type"] != "up", TIMINGS.index(r["timing"]), r["p"]))
    return dict(events={t: len(v) for t, v in ev.items()}, check_events={t: len(v) for t, v in chk.items()}, n_vars=len(ids),
                n_tests=len(rows), n_sig=int((P < .05).sum()), expected=round(.05 * len(rows), 1), tiers=tiers, rows=rows)


def main():
    s = pd.concat([pd.read_csv(D + "series.csv"), pd.read_csv(D + "wpp_series.csv")]).drop_duplicates(["country", "indicator", "year"]).dropna(subset=["value"])
    tp = json.load(open(D + "turning_points.json"))
    regimes, breaks = durations(s)
    dr = drivers(s, tp, breaks)
    json.dump(dict(generated=date.today().isoformat(), note="Exploratory: associations, not causal estimates.", min_years=H,
                   economies=regimes, breaks=breaks, drivers=dr), open(D + "growth_breaks.json", "w"), indent=1, allow_nan=False)
    for name, rows in (("growth_breaks.csv", breaks), ("growth_breaks_drivers.csv", dr["rows"])):
        with open(D + name, "w", newline="") as f:
            w = csv.DictWriter(f, rows[0].keys()); w.writeheader(); w.writerows(rows)
    print(f"{len(breaks)} growth breaks; {dr['n_sig']} of {dr['n_tests']} driver tests at p<0.05 ({dr['expected']} expected by chance); "
          f"{sum(r['consistent'] for r in dr['rows'])} consistent; lowest q {min(r['q'] for r in dr['rows'])}")


if __name__ == "__main__":
    main()
