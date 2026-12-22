"""Outside test of the growth stress gauge: the published Southeast Asian index, unchanged, on economies
outside the region. Rules and pass mark were fixed beforehand in data/growth_stress_protocol.md.

Run by hand from the repo root (not part of the monthly update; the test is done once):
    python scripts/growth_stress_world.py            uses data/growth_stress_world_inputs.csv.gz
    python scripts/growth_stress_world.py --fetch    downloads the inputs again first
Writes data/growth_stress_world.json (read by the gauge panel on the Crises tab) and
data/growth_stress_world.csv (one row per downward break outside the region).

Sources: World Bank WDI (growth, population and seven measures), IMF WEO datamapper (public debt).
"""
import json, sys, time, urllib.request, warnings
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from multiprocessing import Pool

import numpy as np
import pandas as pd

import growth_breaks as gb
import growth_stress as gs
import turning_points as tp

warnings.filterwarnings("ignore")
D = "data/"
INPUTS = D + "growth_stress_world_inputs.csv.gz"
SEA = {"BRN", "IDN", "KHM", "LAO", "MMR", "MYS", "PHL", "SGP", "THA", "TLS", "VNM"}
MIN_POP, MIN_YEARS, NBOOT, NSIM, PASS, LAST = 1e6, 40, 2000, 200, 0.70, 2025
WDI = {"NY.GDP.MKTP.KD.ZG": "g", "SP.POP.TOTL": "pop", "FS.AST.PRVT.GD.ZS": "credit", "NE.GDI.TOTL.ZS": "inv", "BN.CAB.XOKA.GD.ZS": "ca",
       "DT.DOD.DSTC.IR.ZS": "stdebt", "FI.RES.TOTL.MO": "reserves", "DT.DOD.DECT.GN.ZS": "extdebt", "FP.CPI.TOTL.ZG": "inflation"}


# ---------------------------------------------------------------- inputs
def get(url, tries=6):
    for k in range(tries):
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": tp.UAS[1]}), timeout=90).read())
        except Exception as e:
            err = e; time.sleep(2 + 3 * k)
    try:
        return json.loads(tp.get(url))      # some hosts refuse custom user agents
    except Exception:
        raise err


def fetch():
    base = "https://api.worldbank.org/v2/country/all"
    meta = {c["id"]: c for c in get(base + "?format=json&per_page=400")[1] if c["region"]["value"] != "Aggregates"}

    def series(i):
        out, p = [], 1
        while True:
            d = get(f"{base}/indicator/{i}?format=json&date=1960:{LAST}&per_page=5000&page={p}")
            out += [(r["countryiso3code"], WDI[i], int(r["date"]), r["value"]) for r in d[1] if r["value"] is not None and r["countryiso3code"] in meta]
            if p >= d[0]["pages"]: return out
            p += 1
    with ThreadPoolExecutor(3) as ex: rows = sum(ex.map(series, WDI), [])
    debt = get("https://www.imf.org/external/datamapper/api/v1/GGXWDG_NGDP")["values"]["GGXWDG_NGDP"]
    rows += [(c, "gdebt", int(y), v) for c, a in debt.items() if c in meta for y, v in a.items() if v is not None and int(y) <= LAST]
    d = pd.DataFrame(rows, columns=["country", "series", "year", "value"])
    n = d[d.series == "g"].groupby("country").size(); pop = d[d.series == "pop"].sort_values("year").groupby("country").value.last()
    keep = sorted(c for c in meta if c not in SEA and n.get(c, 0) >= MIN_YEARS and pop.get(c, 0) >= MIN_POP)
    d = d[d.country.isin(keep) & (d.series != "pop")].copy(); d["value"] = d.value.astype(float).round(4)
    d["economy"] = d.country.map(lambda c: meta[c]["name"]); d["income"] = d.country.map(lambda c: meta[c]["incomeLevel"]["value"])
    d.sort_values(["country", "series", "year"]).to_csv(INPUTS, index=False)


# ---------------------------------------------------------------- the index, with the Southeast Asian yardstick
def yardstick(X, need=30):
    """Mean and spread of the Southeast Asian values up to each year, as in growth_stress.zscore."""
    out = {}
    for t in X.index:
        a = X.loc[:t].values; a = a[~np.isnan(a)]
        out[t] = (a.mean(), a.std()) if len(a) >= need else (np.nan, np.nan)
    return pd.DataFrame(out, index=["mu", "sd"]).T


def measures(d):
    U = lambda s: d[d.series == s].pivot(index="year", columns="country", values="value").reindex(index=range(1950, LAST + 1), columns=sorted(d.country.unique()))
    inv = U("inv")
    return U("g"), dict(credit=U("credit").diff(3), invest=inv - inv.rolling(10, min_periods=6).mean().shift(1), ca=-U("ca"), stdebt=U("stdebt"), reserves=-U("reserves"),
                        extdebt=U("extdebt"), gdebt=U("gdebt"), inflation=U("inflation").clip(upper=50))


def down_breaks(g):
    ev = []
    for c in g:
        y = g[c].dropna(); o, m = gb.fit(y.values); e = [0] + list(o[m][1]) + [len(y)]
        mu = [y.values[a:b].mean() for a, b in zip(e, e[1:])]
        ev += [(c, int(y.index[e[i]])) for i in range(1, len(mu)) if mu[i] < mu[i - 1]]
    return ev


def target(ev, g, after):
    """growth_stress.target, with each economy's own last datable year (its data may end early)."""
    Y = np.full(g.shape, np.nan)
    for j, c in enumerate(g.columns):
        Y[:, [j]] = gs.target([e for e in ev if e[0] == c], g[[c]], int(g[c].last_valid_index()) - after)
    return Y


def boot(Y, S, rng):
    n = Y.shape[1]; a = [gs.auc(Y[:, k], S[:, k]) for k in (rng.integers(0, n, n) for _ in range(NBOOT))]
    return [round(float(v), 3) for v in np.nanpercentile(a, [2.5, 97.5])]


def simulate(a):
    g, V, seed, n = a; rng = np.random.default_rng(seed); out = []
    par = {c: (y := g[c].dropna(), float(np.clip(y.autocorr(), 0, .9))) for c in g}
    for _ in range(n):
        x = g * np.nan
        for c, (y, r) in par.items():
            z = rng.normal(0, y.std() * np.sqrt(1 - r * r), len(y) + 30); u = np.zeros(len(z))
            for i in range(1, len(u)): u[i] = r * u[i - 1] + z[i]
            x.loc[y.index, c] = y.mean() + u[30:]
        Y = target(down_breaks(x), x, gb.H - 1); Y[np.isnan(V)] = np.nan
        out.append(gs.auc(Y, V))
    return out


def within(Y, S):
    """Same ranking, but only between years of the same economy."""
    a = b = 0
    for j in range(Y.shape[1]):
        m = ~(np.isnan(Y[:, j]) | np.isnan(S[:, j])); y, s = Y[m, j], S[m, j]; d = s[y == 1][:, None] - s[y == 0][None]
        a += (d > 0).sum() + .5 * (d == 0).sum(); b += d.size
    return a / b


def main():
    if "--fetch" in sys.argv: fetch()
    d = pd.read_csv(INPUTS, keep_default_na=False); d["value"] = d.value.astype(float); info = d.drop_duplicates("country").set_index("country")
    g, X = measures(d); C = list(g.columns); yrs = g.index.values; rng = np.random.default_rng(1); r3 = lambda v: round(float(v), 3)
    sg, sX, _ = gs.load(); sV = gs.combine({k: gs.zscore(x) for k, x in sX.items()}, sg)
    line = pd.Series({t: np.nanpercentile(sV.loc[1970:t].values, gs.PCT) for t in range(gs.START, int(sg.index[-1]) + 1)}).reindex(g.index)
    Z = {}
    for k, x in X.items():
        q = yardstick(sX[k]).reindex(g.index); Z[k] = x.sub(q.mu, axis=0).div(q.sd, axis=0).clip(-3, 3)
    V = gs.combine(Z, g); own = gs.combine({k: gs.zscore(x) for k, x in X.items()}, g)
    ev = down_breaks(g); Y = target(ev, g, gb.H - 1); Y[V.isna().values] = np.nan; S = V.values
    with Pool(4) as p: sim = np.array(sum(p.map(simulate, [(g, S, s, NSIM // 4) for s in range(4)]), []))
    a = gs.auc(Y, S); ci = boot(Y, S, rng); p95 = float(np.nanpercentile(sim, 95)); c1, c2 = ci[0] > .5, a > p95
    verdict = "fail" if not (c1 and c2) else "pass" if a >= PASS else "weak"

    A = V.ge(line, axis=0).values; y1, y0 = Y == 1, Y == 0; cell = lambda m: dict(breaks=int((m & y1).sum()), years=int((m & (y1 | y0)).sum()))
    rows = []
    for c, y in ev:
        j = C.index(c); w = (yrs >= y - gs.H) & (yrs < y)
        if y <= gs.START: continue
        ok = bool((Y[w, j] == 1).any()); m = (V[c] - line)[w].dropna()
        rows.append(dict(country=c, economy=info.economy[c], income=info.income[c], year=y, scored=ok, highest_score=r3(V[c][m.idxmax()]) if ok else None, alarm_line=r3(line[m.idxmax()]) if ok else None,
                         alarm=bool(A[w, j].any()) if ok else None))
    sc = [r for r in rows if r["scored"]]
    calm = [bool(A[w, j].any()) for j in range(len(C)) for t in range(gs.START + gs.H - 1, LAST) for w in [(yrs > t - gs.H) & (yrs <= t)] if (Y[w, j] == 0).all()]

    def other(label, Y2, S2, **kw):
        m = ~(np.isnan(Y2) | np.isnan(S2)); return dict(label=label, auc=r3(gs.auc(Y2, S2)), ci=boot(Y2, S2, rng), pre_break_years=int((Y2[m] == 1).sum()), years=int(m.sum()), **kw)
    tn = [(r["country"], r["year"]) for r in tp.turning_points({gs.GROWTH: gs.Wide(g)}) if r["type"] == "down"]
    Yt = target(tn, g, 6); hi = np.array([info.income[c] == "High income" for c in C])
    ev2 = [e for e in ev if not (2008 <= e[1] <= 2010 or e[1] >= 2020)]; drop = Y.copy()
    for c, y in set(ev) - set(ev2): drop[(yrs >= y - gs.H) & (yrs <= y + 2), C.index(c)] = np.nan
    checks = [other("Downward turning points as the event", Yt, S), other("Re-standardised on the outside economies", Y, own.values),
              other("High-income economies", Y[:, hi], S[:, hi]), other("Low- and middle-income economies", Y[:, ~hi], S[:, ~hi]),
              other("Without breaks in 2008-2010 and from 2020", drop, S), other("Scores one year older", Y, V.shift(1).values)]
    out = dict(run=date.today().isoformat(), protocol="data/growth_stress_protocol.md", economies=len(C), scored=int((~np.isnan(Y)).any(0).sum()), high_income=int(hi.sum()), verdict=verdict, pass_mark=PASS,
               auc=r3(a), ci=ci, simulated=r3(np.nanmean(sim)), simulated_95=r3(p95), p_simulated=r3((sim >= a).mean()), within_economy=r3(within(Y, S)),
               alarm=cell(A), no_alarm=cell(~A), all=cell(np.ones_like(A)), breaks=len(sc), caught=sum(r["alarm"] for r in sc), breaks_unscored=len(rows) - len(sc), calm_windows=r3(np.mean(calm)), checks=checks)
    json.dump(out, open(D + "growth_stress_world.json", "w"), indent=1, allow_nan=False)
    pd.DataFrame(rows).to_csv(D + "growth_stress_world.csv", index=False)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
