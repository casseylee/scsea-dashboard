"""Growth by sector: how many percentage points agriculture, manufacturing, other
industry and services add to real GDP growth, and how fast each sector's share of
output and jobs is changing, economy by economy.

Writes data/sector_growth.json and data/sector_growth.csv, read by the "Sources of
growth by sector" panel on the Growth accounting tab. Runs in update-indicators after
fetch_wdi.py (shares, data/series.csv) and turning_points.py (speed tiers).

1. Contributions (percentage points), the same method as demand_contrib.py:
     contribution_k(t) = share of k in GDP at t-1 (current prices) x real growth of k at t
   Other industry (mining, construction, utilities) = industry - manufacturing.
   Residual = GDP growth - agriculture - industry - services: taxes less subsidies on
   products, chain-linking and statistical discrepancies.
   Where WDI lacks a series, a year is shown at the finest level the data allow:
     full      agriculture, manufacturing, other industry, services
     industry  agriculture, industry (not split), services
     rest      agriculture, manufacturing, everything else (not split)
   Where only services are missing (real growth or share), services are what is left of
   GDP growth, so they include the residual (srv_rest = 1).
   A year in which the sectors miss GDP growth by more than GAP_MAX points is a break in
   the source series, not economics (KNOWN_BREAKS adds years the test cannot see because
   two sectors are not reported); it stays in the CSV (gap = 1) but is left out of the
   period averages. Timor-Leste is exempt: its oil output makes large gaps genuine.
2. Period averages use one level per period: the finest that covers at least 60% of the
   period's years (and at least 5 years). GDP growth is averaged over the same years.
3. Speed of change: least-squares slope of each sector's share within the period, in
   percentage points per decade. Output shares are rescaled to add up to 100 without
   taxes on products, so the slopes add up to zero. Turnover = half the sum of the
   absolute slopes over the four sectors: the share of the economy that changes sector
   per decade. Halving time = ln 2 / fall in the log share a year.
   Jobs: WDI (ILO modelled) shares of employment, from 1991, no manufacturing split.
"""
import csv, json, math, sys, time, urllib.request
from collections import defaultdict
from datetime import date

API = "https://api.worldbank.org/v2/country/{c}/indicator/{i}?format=json&date=1960:{e}&per_page=20000"
GAP_MAX, COVER, MIN_YEARS = 5, 0.6, 5
GAP_EXEMPT = {"TLS"}
# years where WDI appears to join two versions of a series: Thailand 1993 (farm and factory output
# plunge while GDP grows 8%), Cambodia 1994 (farm output -57%, GDP -35%)
KNOWN_BREAKS = {("THA", 1993), ("KHM", 1994)}
REAL = {"y": "NY.GDP.MKTP.KD", "agr": "NV.AGR.TOTL.KD", "ind": "NV.IND.TOTL.KD", "man": "NV.IND.MANF.KD", "srv": "NV.SRV.TOTL.KD"}
SHARE = {"NV.AGR.TOTL.ZS": "agr", "NV.IND.TOTL.ZS": "ind", "NV.IND.MANF.ZS": "man", "NV.SRV.TOTL.ZS": "srv"}
JOBS = {"SL.AGR.EMPL.ZS": "agr", "SL.IND.EMPL.ZS": "ind", "SL.SRV.EMPL.ZS": "srv"}
LEVELS = {"full": ["agr", "man", "oth", "srv", "res"], "industry": ["agr", "ind", "srv", "res"], "rest": ["agr", "man", "rest"]}
ALL = ["agr", "man", "oth", "ind", "srv", "rest", "res"]

cat = json.load(open("data/indicators.json"))
codes = [c["code"] for c in cat["countries"]]


def get(ind, tries=4):
    url = API.format(c=";".join(codes), i=ind, e=date.today().year)
    for a in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                p = json.load(r)
            if len(p) > 1 and p[1]:
                return p[1]
            print(f"  no data for {ind}: {p[0]}")
        except Exception as e:
            print(f"  retry {ind}: {e}")
        time.sleep(10 * (a + 1))
    sys.exit(f"{ind} not fetched; leaving the previous files in place")


real, share, jobs = defaultdict(dict), defaultdict(dict), defaultdict(dict)
for k, ind in REAL.items():
    for o in get(ind):
        if o["value"] is not None:
            real[(o["countryiso3code"], k)][int(o["date"])] = float(o["value"])
with open("data/series.csv") as f:
    for c, i, y, v in list(csv.reader(f))[1:]:
        if i in SHARE: share[(c, SHARE[i])][int(y)] = float(v)
        elif i in JOBS: jobs[(c, JOBS[i])][int(y)] = float(v)


def growth(c, k, t):
    a, b = real[(c, k)].get(t - 1), real[(c, k)].get(t)
    return 100 * (b / a - 1) if a and b else None


def contrib(c, k, t):
    s, g = share[(c, k)].get(t - 1), growth(c, k, t)
    return None if s is None or g is None else s * g / 100


def year_row(c, t):
    """Contributions in one year at the finest level the data allow, or None."""
    g, a, m, i, s = growth(c, "y", t), *(contrib(c, k, t) for k in ("agr", "man", "ind", "srv"))
    if g is None or a is None or (m is None and i is None): return None
    r = dict(year=t, g=g, agr=a, srv_rest=0, gap=0)
    if i is None:
        r.update(level="rest", man=m, rest=g - a - m, gap=int((c, t) in KNOWN_BREAKS))
        return r
    if s is None: s, r["srv_rest"] = g - a - i, 1
    r.update(srv=s, res=g - a - i - s)
    r["gap"] = int(abs(r["res"]) > GAP_MAX and c not in GAP_EXEMPT)
    if m is None: r.update(level="industry", ind=i)
    else: r.update(level="full", man=m, oth=i - m)
    return r


def coarsen(r, level):
    """The same year at a coarser level (full -> industry), or None."""
    if r["level"] == level: return r
    if r["level"] == "full" and level == "industry": return {**r, "ind": r["man"] + r["oth"]}
    if r["level"] == "full" and level == "rest": return {**r, "rest": r["oth"] + r["srv"] + r["res"]}
    return None


mean = lambda v: sum(v) / len(v)
rnd = lambda v, n=3: None if v is None else round(v, n) + 0.0


def period(c, rows, p):
    n = p[1] - p[0] + 1
    use = [r for r in rows if p[0] <= r["year"] <= p[1] and not r["gap"]]
    for level in ("full", "industry", "rest"):
        rr = [x for x in (coarsen(r, level) for r in use) if x]
        if len(rr) < max(MIN_YEARS, COVER * n): continue
        o = dict(level=level, first=rr[0]["year"], last=rr[-1]["year"], n=len(rr), g=rnd(mean([r["g"] for r in rr])),
                 srv_rest=sum(r["srv_rest"] for r in rr))
        for k in LEVELS[level]: o[k] = rnd(mean([r[k] for r in rr]))
        # average real growth of each sector over the same years
        ys = [r["year"] for r in rr]
        o["growth"] = {}
        for k in ("agr", "man", "ind", "srv"):
            v = [growth(c, k, t) for t in ys]
            if None not in v: o["growth"][k] = rnd(mean(v), 2)
        return o
    return None


def slope(xs, ys):
    mx, my = mean(xs), mean(ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)


def output_shares(c):
    """{year: shares of the four sectors in their own total, %}"""
    out = {}
    for t in share[(c, "agr")]:
        a, i, m, s = (share[(c, k)].get(t) for k in ("agr", "ind", "man", "srv"))
        if i is None or m is None: continue
        if s is None: s = 100 - a - i      # services share not published: remainder
        tot = a + i + s
        out[t] = {k: 100 * v / tot for k, v in (("agr", a), ("man", m), ("oth", i - m), ("srv", s))}
    return out


def job_shares(c):
    return {t: {k: jobs[(c, k)][t] for k in ("agr", "ind", "srv")} for t in jobs[(c, "agr")]
            if all(t in jobs[(c, k)] for k in ("ind", "srv"))}


def speed(sh, p):
    ys = sorted(t for t in sh if p[0] <= t <= p[1])
    if len(ys) < max(MIN_YEARS, COVER * (p[1] - p[0] + 1)): return None
    ks = list(sh[ys[0]])
    o = dict(first=ys[0], last=ys[-1], start={k: rnd(sh[ys[0]][k], 1) for k in ks}, end={k: rnd(sh[ys[-1]][k], 1) for k in ks},
             pace={k: rnd(10 * slope(ys, [sh[t][k] for t in ys]), 2) for k in ks})
    o["turnover"] = rnd(sum(abs(v) for v in o["pace"].values()) / 2, 2)
    b = slope(ys, [math.log(max(sh[t]["agr"], 0.01)) for t in ys])
    o["halve"] = rnd(math.log(2) / -b, 1) if b < -0.003 else None      # slower than 0.3% a year: not falling
    return o


yearly = {c: [r for r in (year_row(c, t) for t in range(1961, date.today().year + 1)) if r] for c in codes}
last = max(r["year"] for rr in yearly.values() for r in rr)
PERIODS = [(1961, 1970), (1971, 1980), (1981, 1990), (1991, 2000), (2001, 2010), (2011, 2019), (2020, last)]
WINDOWS = [(2001, last)] + PERIODS

# speed tiers already on the site (Structural breaks tab), so the two pages use one yardstick
tiers = {}
try:
    ids = {**{k: "va_" + v for k, v in SHARE.items()}, **{k: "jobs_" + v for k, v in JOBS.items()}}
    for r in json.load(open("data/turning_points.json"))["speed"]:
        if r["id"] in ids: tiers[ids[r["id"]]] = dict(tier=r["tier"], pace=r["pace"], persist=r["persist"], by={c: v[2] for c, v in r["by"].items()})
except (FileNotFoundError, KeyError, ValueError) as e:
    print("speed tiers not available:", e)

econ = {}
for c in codes:
    if not yearly[c]: continue
    va, jb = output_shares(c), job_shares(c)
    econ[c] = dict(
        years=[{k: (rnd(v) if isinstance(v, float) else v) for k, v in r.items()} for r in yearly[c]],
        periods={str(p[0]): o for p in PERIODS if (o := period(c, yearly[c], p))},
        speed={f"{p[0]}-{p[1]}": o for p in WINDOWS if (o := {k: v for k, v in (("va", speed(va, p)), ("jobs", speed(jb, p))) if v})})

json.dump(dict(generated=date.today().isoformat(), gap_max=GAP_MAX, periods=PERIODS, windows=WINDOWS, tiers=tiers, economies=econ),
          open("data/sector_growth.json", "w"), separators=(",", ":"))
with open("data/sector_growth.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["country", "year", "gdp_growth", "agriculture", "manufacturing", "other_industry", "industry_not_split", "services",
                "rest_not_split", "residual", "services_is_remainder", "source_break"])
    for c in codes:
        for r in yearly[c]:
            w.writerow([c, r["year"], rnd(r["g"])] + ["" if r.get(k) is None else rnd(r[k]) for k in ALL] + [r["srv_rest"], r["gap"]])
for c in econ:
    print(c, f"{yearly[c][0]['year']}-{yearly[c][-1]['year']}", {k: (o["level"], o["n"]) for k, o in econ[c]["periods"].items()},
          "source breaks:", [r["year"] for r in yearly[c] if r["gap"]] or "none")
