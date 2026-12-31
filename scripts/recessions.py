"""Recessions and structure: do sector shares leave their earlier path when output falls,
and do they come back?

Writes data/recessions.json, read by the Recessions & structure page. Runs in update-indicators
after fetch_wdi.py. Uses data/series.csv only (WDI growth, ILO modelled job shares, output shares).

1. Recession: a year in which real GDP falls. Falls no more than GAP_MERGE years apart are one episode.
   T = first year of the fall, base = T-1. Brunei and Timor-Leste are left out (oil and gas move
   their GDP); Cambodia 1994 is a break in the source series, not a recession (see sector_growth.py).
2. For each sector share and horizon h (0 = first recession year):
     change(h) = share(T+h) - share(T-1)
     gap(h)    = change(h) - slope x (h+1), slope = least-squares trend over the WINDOW years to T-1
   The gap asks whether the share left its old path; the change asks whether it passed its old level.
   Years joined to a known break in the source (SOURCE_BREAKS) are not used across the break.
3. Is the average gap more than chance? Recessions come in regional clusters, so the clusters are
   moved to random years: for each cluster a random year is drawn and each of its economies takes a date
   within two years of it at which its GDP did not fall from T-1 to T+1. The p value is the share of
   DRAWS in which the average gap is at least as far from the placebo mean as the actual one.
4. Checks: other trend windows, proportional trend, base one year earlier, leaving out episodes.
Associations in a handful of episodes, not causal estimates.
"""
import json
from datetime import date

import numpy as np
import pandas as pd

GAP_MERGE, WINDOW, MIN_PTS, H, DRAWS, RISE = 3, 5, 4, 7, 4000, 0.5
OUT = {"BRN": "oil and gas dominate its GDP", "TLS": "oil dominates its GDP"}
NOT_RECESSION = {("KHM", 1994)}
# first year of a new version of the output series: Thailand 1993 and Cambodia 1994 as in sector_growth.py;
# Indonesia 2000, 2001 and 2010 are one-year jumps of 4 to 8 points in farm or factory shares without a matching event
SOURCE_BREAKS = {"THA": [1993], "KHM": [1994], "VNM": [2010], "IDN": [2000, 2001, 2010]}
SERIES = [
    dict(id="agr_jobs", ind="SL.AGR.EMPL.ZS", name="Farming, share of jobs", kind="jobs"),
    dict(id="ind_jobs", ind="SL.IND.EMPL.ZS", name="Industry, share of jobs", kind="jobs"),
    dict(id="srv_jobs", ind="SL.SRV.EMPL.ZS", name="Services, share of jobs", kind="jobs"),
    dict(id="agr_va", ind="NV.AGR.TOTL.ZS", name="Farming, share of GDP", kind="output"),
    dict(id="man_va", ind="NV.IND.MANF.ZS", name="Manufacturing, share of GDP", kind="output"),
]
# Betcherman and Islam (2001), table 1.4: change in employment, 1997-98, %, from the national labour force surveys used in
# the country papers (Philippines: January 1998 to January 1999). share = what they imply for farming's share of jobs:
# it rises if farm jobs outgrew jobs in both other sectors, and falls if they shrank while jobs in all sectors together
# held up better. Philippines: services grew by a fifth; Thailand: no services figure, so it cannot be told.
SURVEY = {"IDN": dict(agr=5.4, ind=-1.5, srv=1.3, share="up"), "MYS": dict(agr=-5.4, ind=-2.9, srv=-1.9, share="down"),
          "PHL": dict(agr=-8.3, ind=-8.6, srv=21.4, share="down"), "THA": dict(agr=-1.8, ind=-1.9, srv=None, share="unclear")}
NO_FARMS = {"SGP"}      # farming is 0.1-0.3% of jobs: not used for farming series

P = pd.read_csv("data/series.csv").pivot_table(index="year", columns=["indicator", "country"], values="value")
cat = json.load(open("data/indicators.json"))
codes = [c["code"] for c in cat["countries"]]


def ser(ind, c):
    return {int(y): float(v) for y, v in P[ind][c].dropna().items()} if (ind, c) in P.columns else {}


growth = {c: ser("NY.GDP.MKTP.KD.ZG", c) for c in codes}
last = max(max(g) for g in growth.values())
falls = {c: sorted(y for y, v in growth[c].items() if v < 0 and (c, y) not in NOT_RECESSION) for c in codes}


def episodes(c):
    out = []
    for y in falls[c]:
        if out and y - out[-1][-1] <= GAP_MERGE: out[-1].append(y)
        else: out.append([y])
    return out


def trend(x, c, base, kind, window=WINDOW, log=False):
    """Slope (points a year, or log points) over the window to base, or None."""
    ys = [y for y in range(base - window, base + 1) if y in x]
    if kind == "output":
        for b in SOURCE_BREAKS.get(c, []):
            if b <= base: ys = [y for y in ys if y >= b]
    if len(ys) < MIN_PTS or base not in ys: return None
    return float(np.polyfit(ys, [np.log(x[y]) if log else x[y] for y in ys], 1)[0])


def path(x, c, T, kind, window=WINDOW, log=False, lead=0):
    """[(change, gap)] for h = 0..H; None where not available."""
    base = T - 1 - lead
    sl = trend(x, c, base, kind, window, log)
    if sl is None: return None
    out = []
    for h in range(H + 1):
        y = T + h
        cut = kind == "output" and any(base < b <= y for b in SOURCE_BREAKS.get(c, []))
        if y not in x or cut: out.append((None, None)); continue
        old = x[base] * np.exp(sl * (y - base)) if log else x[base] + sl * (y - base)
        out.append((x[y] - x[base], x[y] - old))
    return out


EPS = [(c, e) for c in codes if c not in OUT for e in episodes(c)]
CLUSTERS = [(1983, 1986), (1991, 1991), (1997, 1998), (2009, 2009), (2020, 2020)]


def cluster(T):
    for i, (a, b) in enumerate(CLUSTERS):
        if a <= T <= b: return i
    return 100 + T          # an episode of its own


def usable(s):
    return [(c, e[0]) for c, e in EPS if not (c in NO_FARMS and s["id"].startswith("agr"))]


def avg_gap(s, h, skip=(), **kw):
    v = []
    for c, T in usable(s):
        if (c, T) in skip: continue
        p = path(X[s["id"]][c], c, T, s["kind"], **kw)
        if p and p[h][1] is not None: v.append(((c, T), p[h][1]))
    return v


def placebo(s, eps, h, rng, **kw):
    """Average gaps when the clusters are moved to random years in which GDP was not falling."""
    groups, near = {}, {}
    for c, T in eps: groups.setdefault(cluster(T), []).append(c)
    pool = {}
    for c in {c for c, _ in eps}:
        pool[c] = {}
        for T in range(min(X[s["id"]][c]), last - h + 1):
            if any(y in falls[c] for y in range(T - 1, T + min(h, 1) + 1)): continue
            p = path(X[s["id"]][c], c, T, s["kind"], **kw)
            if p and p[h][1] is not None: pool[c][T] = p[h][1]
    years = sorted({T for q in pool.values() for T in q})
    total, n = np.zeros(DRAWS), 0
    for cs in groups.values():
        ok = [Y for Y in years if all(any(abs(t - Y) <= 2 for t in pool[c]) for c in cs)]
        if not ok: return np.array([]), 0
        Y = rng.choice(ok, DRAWS)
        for c in cs:
            draw = np.empty(DRAWS)
            for y in ok:
                k = Y == y
                draw[k] = rng.choice([pool[c][t] for t in pool[c] if abs(t - y) <= 2], k.sum())
            total += draw; n += 1
    return total / n, len(years)


def pval(m, pl):
    return float(np.mean(np.abs(pl - pl.mean()) >= abs(m - pl.mean()))) if len(pl) else None


rnd = lambda v, n=2: None if v is None or not np.isfinite(v) else round(float(v), n) + 0.0
X = {s["id"]: {c: ser(s["ind"], c) for c in codes} for s in SERIES}
rng = np.random.default_rng(2026)

# ---- episodes, one row each
rows = []
for c, e in EPS:
    T = e[0]
    lvl = 100.0; low = 100.0
    for y in range(T, e[-1] + 1):
        lvl *= 1 + growth[c].get(y, 0) / 100; low = min(low, lvl)
    r = dict(c=c, T=T, falls=e, ongoing=int(last - e[-1] <= 0), depth=rnd(low - 100, 1), paths={})
    for s in SERIES:
        if (c, T) not in usable(s): continue
        p = path(X[s["id"]][c], c, T, s["kind"])
        if not p: continue
        x = X[s["id"]][c]
        r["paths"][s["id"]] = dict(base=rnd(x[T - 1]), slope=rnd(trend(x, c, T - 1, s["kind"]), 3),
                                   change=[rnd(a) for a, _ in p], gap=[rnd(b) for _, b in p])
    if "agr_jobs" in r["paths"]:
        x = X["agr_jobs"][c]; b = x[T - 1]
        first2 = max(x[T], x.get(T + 1, x[T])) - b
        rose = first2 >= RISE
        peak = max((y for y in (T, T + 1) if y in x), key=lambda y: x[y])
        back = next((y for y in range(peak + 1, last + 1) if y in x and x[y] <= b), None) if rose else None
        r["farm"] = dict(rise=rnd(first2), rose=int(rose), back=back, years=None if back is None else back - (T - 1),
                         verdict="none" if not rose else "stayed" if back is None or back - (T - 1) > 5 else "reversed")
    if r["paths"]: rows.append(r)

# ---- how often does the farm share of jobs rise this much when GDP does not fall?
calm = []
for c in codes:
    if c in OUT or c in NO_FARMS: continue
    x = X["agr_jobs"][c]
    for T in range(min(x) + 1, last):
        if any(y in falls[c] or (c, y) in NOT_RECESSION for y in range(T - 1, T + 2)): continue
        calm.append(int(max(x[T], x[T + 1]) - x[T - 1] >= RISE))

# ---- averages by horizon against moved dates
avgs = {}
for s in SERIES:
    A = []
    for h in range(H + 1):
        g = avg_gap(s, h)
        if len(g) < 5: A.append(None); continue
        v = [x for _, x in g]
        pl, ny = placebo(s, [k for k, _ in g], h, rng)
        m = float(np.mean(v))
        p = pval(m, pl)
        A.append(dict(h=h, n=len(v), mean=rnd(m), median=rnd(np.median(v)), pos=int(sum(x > 0 for x in v)), p=rnd(p, 3),
                      lo=rnd(np.percentile(pl, 5)) if p is not None else None, hi=rnd(np.percentile(pl, 95)) if p is not None else None,
                      placebo=rnd(pl.mean()) if p is not None else None, years=ny))
    avgs[s["id"]] = A
    print(s["id"], [(a["h"], a["n"], a["mean"], a["lo"], a["hi"], a["p"]) for a in A if a])

# ---- checks on the farm share of jobs, one year on and five years on
F = SERIES[0]
alls = usable(F)
CHECKS = [("Main estimate", {}, ()),
          ("Trend over four years", dict(window=4), ()),
          ("Trend over eight years where available", dict(window=8), ()),
          ("Proportional trend (same % fall a year)", dict(log=True), ()),
          ("Measured from one year earlier", dict(lead=1), ()),
          ("Without Indonesia", {}, [k for k in alls if k[0] == "IDN"]),
          ("Without 1997–98", {}, [k for k in alls if k[1] in (1997, 1998)]),
          ("Without 2020", {}, [k for k in alls if k[1] == 2020]),
          ("Only 1997–98", {}, [k for k in alls if k[1] not in (1997, 1998)]),
          ("Without Myanmar and Cambodia (few surveys)", {}, [k for k in alls if k[0] in ("MMR", "KHM")])]
checks = []
for name, kw, skip in CHECKS:
    o = dict(name=name)
    for h in (1, 5):
        g = avg_gap(F, h, skip=set(skip), **kw)
        v = [x for _, x in g]
        # placebo dates are measured the same way (a base one year earlier is not re-run)
        pl = np.array([]) if "lead" in kw else placebo(F, [k for k, _ in g], h, rng, **kw)[0]
        o[f"h{h}"] = dict(n=len(v), mean=rnd(np.mean(v)), pos=int(sum(x > 0 for x in v)), p=rnd(pval(np.mean(v), pl), 3))
    checks.append(o)
    print(name, o["h1"], o["h5"])

# ---- does a deeper recession move the farm share more? (rank correlation)
fr = [(r["depth"], r["paths"]["agr_jobs"]["gap"][1]) for r in rows if "farm" in r and r["paths"]["agr_jobs"]["gap"][1] is not None]
rk = lambda v: pd.Series(v).rank().values
rho = float(np.corrcoef(rk([-a for a, _ in fr]), rk([b for _, b in fr]))[0, 1])
perm = np.array([np.corrcoef(rk([-a for a, _ in fr]), rng.permutation(rk([b for _, b in fr])))[0, 1] for _ in range(5000)])

json.dump(dict(generated=date.today().isoformat(), last_year=last, window=WINDOW, merge=GAP_MERGE, rise=RISE, horizon=H, draws=DRAWS,
               series=SERIES, left_out=OUT, source_breaks=SOURCE_BREAKS, no_fall=[c for c in codes if c not in OUT and not any(y >= 1991 for y in falls[c])],
               survey={c: {**v, "modelled": [rnd(X["agr_jobs"][c][y], 1) for y in (1997, 1998)]} for c, v in SURVEY.items()},
               episodes=rows, averages=avgs, checks=checks,
               calm=dict(n=len(calm), rises=sum(calm)), depth=dict(n=len(fr), rho=rnd(rho), p=rnd(float(np.mean(np.abs(perm) >= abs(rho))), 3))),
          open("data/recessions.json", "w"), separators=(",", ":"))
for r in rows:
    if "farm" in r: print(r["c"], r["falls"], r["depth"], r["farm"], r["paths"]["agr_jobs"]["gap"])
print("calm", sum(calm), len(calm), "depth", rho, np.mean(np.abs(perm) >= abs(rho)))
