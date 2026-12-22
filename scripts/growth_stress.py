"""Experimental growth stress gauge: one vulnerability score per economy and year, and its track
record against past downward breaks in average GDP growth.

Writes data/growth_stress.json (read by the "Growth stress gauge" panel on the Crises tab) and
data/growth_stress.csv (score, alarm line and the eight parts, by economy and year).
Runs in update-indicators after growth_breaks.py, turning_points.py and crisis.py (uses their output).

SCORE  - equal-weighted mean of up to eight z-scores, at least three needed; positive = more stress.
         Each z-score uses only values (all economies pooled) up to and including that year, clipped
         at +-3. No weight is estimated. Singapore's public debt is left out (matched by government
         assets), and so is Timor-Leste (oil).
ALARM  - score at or above the 80th percentile of all scores seen from 1970 up to that year.
EVENT  - downward break in average growth (growth_breaks.json). A year counts as a hit if a break
         starts in the next three years; the break year and the two years after it are left out.
CHECKS - auc: chance that a pre-break year scores above a calm year (0.5 = coin toss).
         p_dates: break episodes moved to random years and economies.
         placebo: the same exercise on simulated growth with no break in it (AR(1), each economy's own
         mean, spread and persistence). Break dating picks out fast-growth stretches, so "fast recent
         growth" passes for a warning signal even there, which is why it is not part of the score.
         turning: the same score against the wider set of downward turning points.
No break probabilities are published: there are too few breaks to estimate them.

FROZEN - this formula is version 1, frozen on 22 December 2026 (data/growth_stress_protocol.md). Any
         change to the score, alarm line or event needs a new VERSION, which starts its own rows in the log.
RECORD - data/growth_stress_log.csv: the reading for year Y is added once, at the first run from
         1 December of Y+1, and is never revised. The outcome (a break starting in Y+1..Y+3) can be
         dated once growth data for Y+7 are in; it is worked out for the JSON, not written to the log.
"""
import csv, json, os, warnings
from datetime import date
from multiprocessing import Pool

import numpy as np
import pandas as pd
from scipy.stats import rankdata

import growth_breaks as gb
import turning_points as tp

warnings.filterwarnings("ignore")
D = "data/"
START, H, PCT, NEED, CARRY, SEVERE = 1975, 3, 80, 3, 2, 1.0
NDATES, NPLACEBO = 2000, 400
VERSION, FROZEN, LOG = 1, "22 December 2026", D + "growth_stress_log.csv"
GROWTH = "NY.GDP.MKTP.KD.ZG"
PARTS = [("credit", "Credit boom", "3-year rise in credit/GDP", "pp"),
         ("invest", "Investment boom", "Investment above its previous 10-year average", "pp of GDP"),
         ("ca", "Current account deficit", "Current account balance", "% of GDP"),
         ("stdebt", "Short-term debt against reserves", "Short-term external debt", "% of reserves"),
         ("reserves", "Low reserves", "Reserves", "months of imports"),
         ("extdebt", "External debt", "External debt", "% of GNI"),
         ("gdebt", "Public debt", "General government debt", "% of GDP"),
         ("inflation", "Inflation", "Consumer price inflation", "%")]


# ---------------------------------------------------------------- score
def load():
    ext = pd.read_csv(D + "tp_external.csv").set_index("year")
    e = pd.read_csv(D + "ext_fin.csv"); e["year"] = e.period.str[:4].astype(int)
    fin = e[e.year < date.today().year].groupby(["series", "year"]).value.mean().unstack(0)
    W = tp.load_panel().pivot_table(index=["country", "year"], columns="indicator", values="value")
    F = tp.features(W, ext, fin).set_index(["country", "year"]).sort_index()
    yr = range(1950, int(F.g.dropna().index.get_level_values(1).max()) + 1)
    U = lambda s: s.unstack(0).reindex(yr)
    g = U(F.g); C = list(g.columns)
    bis = pd.read_csv(D + "crisis_bis.csv"); bis = bis[bis.indicator == "BIS.CREDIT"].pivot(index="year", columns="country", values="value")
    cr = U(W["FS.AST.PRVT.GD.ZS"]).reindex(columns=C)
    for c in bis: cr[c] = bis[c]
    inv = U(W["NE.GDI.TOTL.ZS"]).reindex(columns=C)
    debt = U(F.gdebt); debt["SGP"] = np.nan
    X = dict(credit=cr.diff(3), invest=inv - inv.rolling(10, min_periods=6).mean().shift(1), ca=U(F.ca_deficit), stdebt=U(F.stdebt_res),
             reserves=U(F.reserves_low), extdebt=U(F.extdebt), gdebt=debt, inflation=U(F.inflation))
    shock = pd.DataFrame(np.fmax(U(F.real).values, U(F.financial).values), g.index, C)
    return g, X, shock


def zscore(X, need=30):
    """z-scores against the pooled history up to and including each year."""
    Z = X * np.nan
    for t in X.index:
        a = X.loc[:t].values; a = a[~np.isnan(a)]
        if len(a) >= need: Z.loc[t] = ((X.loc[t] - a.mean()) / a.std()).clip(-3, 3)
    return Z


def combine(Z, like):
    A = np.stack([z.values for z in Z.values()]); n = (~np.isnan(A)).sum(0)
    return pd.DataFrame(np.where(n >= NEED, np.nanmean(A, 0), np.nan), like.index, like.columns)


# ---------------------------------------------------------------- track record
def target(ev, g, last):
    """1 if an event starts within H years, 0 if not; missing where unknown or just after an event."""
    yrs = g.index.values; Y = np.where(g.notna().values, 0.0, np.nan)
    for j, c in enumerate(g.columns):
        first = g[c].first_valid_index(); Y[yrs < first + 5, j] = np.nan; Y[yrs + H > last, j] = np.nan
        ys = [y for k, y in ev if k == c]
        for y in ys: Y[(yrs >= max(y - H, first + 5)) & (yrs < y), j] = 1
        for y in ys: Y[(yrs >= y) & (yrs <= y + 2), j] = np.nan
    Y[yrs < START] = np.nan
    return Y


def auc(y, s):
    y, s = np.ravel(y), np.ravel(s); m = ~(np.isnan(y) | np.isnan(s)); y, s = y[m], s[m]; p = int(y.sum()); q = len(y) - p
    return (rankdata(s)[y == 1].sum() - p * (p + 1) / 2) / (p * q) if p > 2 and q > 2 else np.nan


def p_dates(ev, g, S, last, rng):
    """Share of random datings that score at least as well; events within two years of each other move together."""
    o = auc(target(ev, g, last), S); ep = []
    for e in sorted((e for e in ev if e[1] > START), key=lambda e: e[1]):
        if ep and e[1] - ep[-1][0][1] <= 2: ep[-1].append(e)
        else: ep.append([e])
    k = 0
    for _ in range(NDATES):
        f = []
        for es in ep:
            y0 = rng.integers(START + 1, last + 1)
            f += [(c, min(int(y0 + e[1] - es[0][1]), last)) for c, e in zip(rng.permutation(list(g.columns)), es)]
        k += auc(target(f, g, last), S) >= o
    return (k + 1) / (NDATES + 1)


class Wide:
    """Lets turning_points.turning_points read a year x economy table."""
    def __init__(self, x): self.x = x
    def unstack(self, _): return self.x


def fast_growth(g):
    return zscore(g.rolling(5, min_periods=4).mean())


def placebo_run(a):
    g, V, last, seed, n = a; rng = np.random.default_rng(seed); out = []
    for _ in range(n):
        x = g * np.nan
        for c in g:
            y = g[c].dropna(); r = float(np.clip(y.autocorr(), 0, .9)); u = np.zeros(len(y) + 30)
            z = rng.normal(0, y.std() * np.sqrt(1 - r * r), len(u))
            for i in range(1, len(u)): u[i] = r * u[i - 1] + z[i]
            x.loc[y.index, c] = y.mean() + u[30:]
        bp = []
        for c in x:
            y = x[c].dropna(); o, m = gb.fit(y.values); e = [0] + list(o[m][1]) + [len(y)]
            mu = [y.values[a:b].mean() for a, b in zip(e, e[1:])]
            bp += [(c, int(y.index[e[i]])) for i in range(1, len(mu)) if mu[i] < mu[i - 1]]
        tn = [(r["country"], r["year"]) for r in tp.turning_points({GROWTH: Wide(x)}) if r["type"] == "down"]
        h = fast_growth(x); row = []
        for k, ev in (("breaks", bp), ("turning", tn)):
            Y = target(ev, x, last[k]); Y[V.isna().values] = np.nan
            row += [auc(Y, V), auc(Y, h)]
        out.append(row)
    return out


def record(now, line, last, breaks):
    """Add this year's reading to the public log if it is due and not there yet; return a summary."""
    head = ["version", "reading_year", "recorded_on", "country", "score", "alarm_line", "alarm", "measures_used"]
    old = pd.read_csv(LOG) if os.path.exists(LOG) else pd.DataFrame(columns=head)
    if date.today() >= date(last + 1, 12, 1) and not ((old.version == VERSION) & (old.reading_year == last)).any():
        with open(LOG, "a", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            if old.empty: w.writerow(head)
            for c, v in now.items():
                w.writerow([VERSION, last, date.today().isoformat(), c, "" if v["score"] is None else v["score"], line, "" if v["score"] is None else int(v["alarm"]), len(v["parts"])])
        old = pd.read_csv(LOG)
    out = []
    for y, r in old[old.version == VERSION].groupby("reading_year"):
        y = int(y); done = last >= y + H + gb.H - 1
        out.append(dict(year=y, recorded=str(r.recorded_on.iloc[0]), alarms=list(r.country[r.alarm == 1]), due=y + H + gb.H, settled=done,
                        breaks=[c for c, b in breaks if y < b <= y + H] if done else []))
    return dict(version=VERSION, frozen=FROZEN, readings=out)


def main():
    g, X, SH = load(); C, yrs, last = list(g.columns), g.index.values, int(g.index[-1])
    rng = np.random.default_rng(1); num = lambda v, k=2: None if v is None or v != v else round(float(v), k)
    Z = {k: zscore(x) for k, x in X.items()}; V = combine(Z, g)
    line = pd.Series({t: np.nanpercentile(V.loc[1970:t].values, PCT) for t in range(START, last + 1)}).reindex(g.index)
    ev = dict(breaks=[(b["country"], b["year"]) for b in json.load(open(D + "growth_breaks.json"))["breaks"] if b["kind"] != "up"],
              turning=[(r["country"], r["year"]) for r in json.load(open(D + "turning_points.json"))["turning"] if r["type"] == "down"])
    lastdate = dict(breaks=last - gb.H + 1, turning=last - 6)      # last year in which each kind of event can be dated
    ahead = np.fmax(SH.shift(-1).values, SH.shift(-2).values)      # worst external shock in the next two years (known only afterwards)
    hot = fast_growth(g)
    with Pool(4) as p:
        PL = np.array(sum(p.map(placebo_run, [(g, V, lastdate, s, NPLACEBO // 4) for s in range(4)]), []))

    track = {}
    for i, k in enumerate(("breaks", "turning")):
        Y = target(ev[k], g, lastdate[k]); Y[V.isna().values] = np.nan
        A = V.ge(line, axis=0).values; y1, y0 = Y == 1, Y == 0
        rows = []
        for c, y in sorted(ev[k], key=lambda e: e[1]):
            j = C.index(c); w = (yrs >= y - H) & (yrs < y)
            if y <= START: continue
            if not (Y[w, j] == 1).any(): rows.append(dict(country=c, year=y, scored=False)); continue
            m = (V[c] - line)[w].dropna(); b = int(m.idxmax()); al = [int(t) for t in yrs[w] if A[list(yrs).index(t), j]]
            rows.append(dict(country=c, year=y, scored=True, peak_year=b, score=num(V[c][b]), line=num(line[b]), gap=num(m[b], 3), flagged=bool(al), alarm_years=al))
        calm = [bool(A[w, j].any()) for j in range(len(C)) for t in range(START + H - 1, lastdate[k]) for w in [(yrs > t - H) & (yrs <= t)] if (Y[w, j] == 0).all()]
        cell = lambda a, s: dict(breaks=int((a & s & y1).sum()), years=int((a & s & (y1 | y0)).sum()))
        sev = ahead >= SEVERE; full = np.ones_like(A)
        test = lambda S, col: dict(auc=num(auc(Y, S.values)), placebo=num(np.nanmean(PL[:, col])), placebo_95=num(np.nanpercentile(PL[:, col], 95)),
                                   p_placebo=num(np.nanmean(PL[:, col][~np.isnan(PL[:, col])] >= auc(Y, S.values)), 3))
        track[k] = dict(events=rows, last_datable=lastdate[k], alarm=cell(A, full), no_alarm=cell(~A, full), all=cell(full, full),
                        alarm_shock=cell(A, sev), no_alarm_shock=cell(~A, sev), calm_windows=num(np.mean(calm)),
                        false_alarms=[[C[j], int(yrs[t])] for t, j in zip(*np.where(A & y0))],
                        score=dict(test(V, 2 * i), p_dates=num(p_dates(ev[k], g, V.where(~np.isnan(Y)).values, lastdate[k], rng), 3), auc_lag1=num(auc(Y, V.shift(1).values)),
                                   drop_one=[num(f([auc(np.delete(Y, j, 1), np.delete(V.values, j, 1)) for j in range(len(C))])) for f in (min, max)]),
                        fast_growth=test(hot, 2 * i + 1))

    # latest reading: parts missing in the last year are carried forward up to CARRY years
    Xc = {k: x.ffill(limit=CARRY) for k, x in X.items()}; Zc = {k: z.ffill(limit=CARRY) for k, z in Z.items()}; Vc = combine(Zc, g)
    flip = {"reserves": -1, "ca": -1}; now = {}
    for c in C:
        parts = {}
        for k in X:
            v, z = Xc[k][c][last], Zc[k][c][last]
            if z == z: parts[k] = dict(value=num(flip.get(k, 1) * v, 1), z=num(z), year=int(X[k][c].dropna().index[-1]))
        s = Vc[c][last]; ls = V[c].last_valid_index()
        now[c] = dict(score=num(s, 3), alarm=bool(s >= line[last]) if s == s else False, parts=parts, last_scored=int(ls) if ls else None)
    out = dict(generated=date.today().isoformat(), note="Experimental: flags stress, does not predict breaks. No break probabilities are estimated.", year=last,
               settings=dict(horizon=H, percentile=PCT, need=NEED, carry=CARRY, severe=SEVERE, start=START), parts=[dict(id=a, label=b, measure=c, unit=d) for a, b, c, d in PARTS],
               line=[[int(t), num(v, 3)] for t, v in line.dropna().items()], now=now,
               history={c: [[int(t), num(v, 3)] for t, v in V[c].loc[START:last].dropna().items()] for c in C},
               breaks=[dict(country=c, year=y) for c, y in ev["breaks"]], track=track,
               record=record(now, num(line[last], 3), last, ev["breaks"]))
    json.dump(out, open(D + "growth_stress.json", "w"), indent=1, allow_nan=False)
    t = pd.DataFrame({"score": V.stack()} | {k + "_z": z.stack() for k, z in Z.items()}); t.index.names = ["year", "country"]
    t = t.loc[START:last].dropna(subset=["score"]).reset_index(); t.insert(3, "alarm_line", t.year.map(line)); t.insert(4, "alarm", (t.score >= t.alarm_line).astype(int))
    t.round(3).to_csv(D + "growth_stress.csv", index=False)
    b = track["breaks"]; sc = [r for r in b["events"] if r["scored"]]
    print(f"growth stress: alarm before {sum(r['flagged'] for r in sc)} of {len(sc)} breaks; break after {b['alarm']['breaks']}/{b['alarm']['years']} alarm years; "
          f"AUC {b['score']['auc']} (turning points {track['turning']['score']['auc']}); above the line in {last}: {[c for c, v in now.items() if v['alarm']]}")


if __name__ == "__main__":
    main()
