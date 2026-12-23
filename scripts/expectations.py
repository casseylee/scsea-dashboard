"""Did IMF forecasts see the region's growth breaks coming, how fast was long-term growth revised, who is mis-forecast?

Writes data/expectations.json (read by the "Did forecasters see it coming?" panel on the Structural breaks tab).
Runs in update-indicators after growth_breaks.py (uses its break dates).

0. update   - data/weo_vintages.csv holds every World Economic Outlook edition since spring 1990
              (scripts/build_weo_vintages.py, run once). If the IMF API carries a newer edition it is appended;
              past editions are never changed. If the fetch fails, the existing file is used.
1. bias     - forecast errors by economy, one and five years ahead, growth and inflation.
2. breaks   - what the previous autumn's edition said about the five years from each break.
3. revision - how much the five-year-ahead growth forecast moves after a 1-point growth surprise.
Autumn editions only, so each year has one forecast made at the same point.
  actual   growth for year t as reported in the autumn t+1 edition (known soon after, not today's revision)
  error    actual minus forecast: negative = growth came in below the forecast
  p        circular block bootstrap of the mean error (blocks of horizon + 2 years); q = Benjamini-Hochberg over economies
"""
import csv, io, json, urllib.request
from datetime import date

import numpy as np
import pandas as pd

VF, OUT = "data/weo_vintages.csv", "data/expectations.json"
CODE = {"NGDP_RPCH": "growth", "PCPIPCH": "inflation", "BCA_NGDPD": "current_account"}
rng = np.random.default_rng(1)


# ------------------------------------------------ 0. add a new edition if there is one
def update(d):
    url = "https://api.imf.org/external/sdmx/2.1/data/IMF.RES,WEO/%s.%s.A?startPeriod=%d" % ("+".join(sorted(d.country.unique())), "+".join(CODE), date.today().year - 3)
    req = urllib.request.Request(url, headers={"User-Agent": "SEASC-dashboard-data-pipeline/1.0 (+https://seasc.org)",
                                               "Accept": "application/vnd.sdmx.data+csv;version=1.0.0"})
    new = list(csv.DictReader(io.StringIO(urllib.request.urlopen(req, timeout=180).read().decode("utf-8"))))
    y, m = map(int, new[0]["PUBLICATION_DATE"][:7].split("-")); s = "S" if m < 8 else "F"
    last = max(zip(d.edition_year, d.season.map({"S": 0, "F": 1})))
    if (y, int(s == "F")) <= last: print("newest edition already held:", y, s); return d
    prev = d[(d.edition_year == last[0]) & (d.season == "SF"[last[1]])].set_index(["country", "indicator", "year"]).value
    rows = [dict(country=r["COUNTRY"], indicator=CODE[r["INDICATOR"]], edition=f"{y}{s}", edition_year=y, season=s, year=int(r["TIME_PERIOD"]),
                 horizon=int(r["TIME_PERIOD"]) - y, value=round(float(r["OBS_VALUE"]), 3), source="IMF API", stale=0)
            for r in new if r["OBS_VALUE"] and -2 <= int(r["TIME_PERIOD"]) - y <= 5]
    n = pd.DataFrame(rows)
    old = prev.reindex(pd.MultiIndex.from_frame(n[["country", "indicator", "year"]])).values
    n["same"] = np.where(np.isnan(old), np.nan, n.value == old)
    g = n.groupby(["country", "indicator"]).same
    n["stale"] = ((g.transform("min") == 1) & (g.transform("count") >= 5)).astype(int)
    d = pd.concat([d, n.drop(columns="same")], ignore_index=True)
    d["_s"] = d.season.map({"S": 0, "F": 1})
    d = d.sort_values(["country", "indicator", "edition_year", "_s", "year"]).drop(columns="_s"); d.to_csv(VF, index=False)
    print("added", y, s, len(n), "rows"); return d


d = pd.read_csv(VF)
try: d = update(d)
except Exception as e: print("IMF fetch failed, using the editions already held:", e)
br = pd.DataFrame(json.load(open("data/growth_breaks.json"))["breaks"])
CRISIS = [1998, 2009, 2020, 2021]


def wide(ind):
    x = d[(d.indicator == ind) & (d.season == "F")]
    act = x[x.horizon == -1].set_index(["country", "year"]).value
    f = x[x.horizon.between(0, 5)][["country", "edition_year", "year", "horizon", "value", "stale"]].copy()
    f["actual"] = act.reindex(pd.MultiIndex.from_frame(f[["country", "year"]])).values
    f["error"] = f.actual - f.value
    return act, f


def boot_p(e, L, n=4000):
    e = np.asarray(e); m = e.mean(); z = e - m; T = len(e); k = int(np.ceil(T / L))
    s = rng.integers(0, T, (n, k)); ix = ((s[:, :, None] + np.arange(L)) % T).reshape(n, -1)[:, :T]
    return (1 + (np.abs(z[ix].mean(1)) >= abs(m)).sum()) / (1 + n)


def bh(p):
    p = np.asarray(p); o = np.argsort(p); q = np.empty(len(p))
    q[o] = np.minimum.accumulate((p[o] * len(p) / np.arange(1, len(p) + 1))[::-1])[::-1]
    return np.minimum(q, 1)


# ------------------------------------------------ 1. persistent errors
rows = []
for ind in ("growth", "inflation"):
    act, f = wide(ind)
    for h in (1, 5):
        g0 = f[(f.horizon == h) & f.error.notna()]
        for c, g in g0.groupby("country"):
            g = g.sort_values("year"); a = act[c].sort_index()
            naive = [a[(a.index < v) & (a.index >= v - 5)].mean() for v in g.edition_year]   # last five years known at the time
            ok = np.isfinite(naive); calm = g[~g.year.isin(CRISIS)]
            half = g.year <= g.year.median()
            rows.append(dict(indicator=ind, horizon=h, country=c, n=len(g), first=g.year.min(), last=g.year.max(), mean_error=g.error.mean(), median_error=g.error.median(),
                             share_below=(g.error < 0).mean(), mean_calm=calm.error.mean(), early_half=g.error[half].mean(), late_half=g.error[~half].mean(),
                             p=boot_p(g.error, h + 2), p_calm=boot_p(calm.error, h + 2), mae=g.error[ok].abs().mean(), mae_naive=np.abs(g.actual[ok] - np.array(naive)[ok]).mean()))
bias = pd.DataFrame(rows)
for k in ("p", "p_calm"): bias[k.replace("p", "q", 1)] = bias.groupby(["indicator", "horizon"])[k].transform(bh)

# ------------------------------------------------ 2. breaks: what the previous autumn's forecast said
act, f = wide("growth")
F5 = f[f.horizon.between(1, 5)].groupby(["country", "edition_year"]).agg(fc=("value", "mean"), n=("value", "size"), stale=("stale", "max"))
F5 = F5[F5.n >= 2]                                      # 2023-24 editions give two of the five years
past = {(c, v): act[c][(act[c].index < v) & (act[c].index >= v - 5)].mean() for c, v in F5.index if (act[c].index < v).sum() >= 3}
F5["past"] = pd.Series(past)
LT = f[f.horizon == 5].set_index(["country", "edition_year"]).value
rows = []
for b in br[br.year >= 1992].itertuples():
    c, y = b.country, b.year; k = (c, y - 1)
    if k not in F5.index: continue
    a = act[c]; five = a[(a.index >= y) & (a.index < y + 5)].mean()
    r = F5.loc[k]; settle = a[(a.index >= y + 2) & (a.index <= y + 11)]
    r0 = dict(country=c, year=y, kind=b.kind, before=r.past, forecast=r.fc, actual=five, foreseen=(r.fc - r.past) / (five - r.past), stale=int(r.stale),
              lt_before=LT.get(k), settled=settle.mean(), settled_n=len(settle))
    for j in (0, 1, 2, 3, 5, 10): r0[f"lt_{j}"] = LT.get((c, y + j))
    rows.append(r0)
brk = pd.DataFrame(rows)

# ------------------------------------------------ 3. how fast long-term growth is revised
x = f[f.horizon.isin([0, 1, 5])].pivot_table(index=["country", "edition_year"], columns="horizon", values="value")
x["dLT"] = x[5] - x.groupby("country")[5].shift(1); x["sur"] = x[0] - x.groupby("country")[1].shift(1)
for L in range(1, 5): x[f"s{L}"] = x.groupby("country").sur.shift(L)
x = x[x.groupby("country").cumcount() > 0].dropna().reset_index()
# drop economy-years where the long-term number is one-off (Brunei 2016: LNG start-up five years ahead)
x = x[x.dLT.abs() < 5]
cols = ["sur", "s1", "s2", "s3", "s4"]
def pt(z):
    y = z.dLT - z.groupby("country").dLT.transform("mean"); X = z[cols] - z.groupby("country")[cols].transform("mean")
    return np.cumsum(np.linalg.lstsq(X.values, y.values, rcond=None)[0])
def ci(z):
    by = [g for _, g in z.groupby("edition_year")]
    s = np.array([pt(pd.concat([by[i] for i in rng.integers(0, len(by), len(by))])) for _ in range(500)])
    return np.percentile(s, [2.5, 97.5], axis=0)
P = []
for nm, z in (("all", x), ("excluding 1997-99 and 2020-22 editions", x[~x.edition_year.isin([1997, 1998, 1999, 2020, 2021, 2022])])):
    lo, hi = ci(z)
    for k, (m, l, h) in enumerate(zip(pt(z), lo, hi)): P.append(dict(sample=nm, years_after=k, pass_through=m, lo=l, hi=h, n=len(z)))
pas = pd.DataFrame(P)


# ------------------------------------------------ output
def clean(r): return {k: None if isinstance(v, float) and not np.isfinite(v) else round(float(v), 3) if isinstance(v, (float, np.floating)) else int(v) if isinstance(v, np.integer) else v for k, v in r.items()}
act, f = wide("growth")
ser = {c: dict(actual=[[int(y), round(float(v), 2)] for y, v in act[c].sort_index().items()],
               five=[[int(r.edition_year), int(r.year), round(float(r.value), 2)] for r in f[(f.country == c) & (f.horizon == 5)].itertuples()]) for c in sorted(d.country.unique())}
eds = d.drop_duplicates("edition").sort_values(["edition_year", "season"], key=lambda s: s.map({"S": 0, "F": 1}) if s.name == "season" else s).edition.tolist()
json.dump(dict(generated=date.today().isoformat(), editions=len(eds), first=eds[0], last=eds[-1], crisis_years=CRISIS, series=ser,
               bias=[clean(r) for r in bias.to_dict("records")], breaks=[clean(r) for r in brk.to_dict("records")], revision=[clean(r) for r in pas.to_dict("records")]),
          open(OUT, "w"), indent=1, allow_nan=False)
print("wrote", OUT, len(bias), "error rows,", len(brk), "breaks")
