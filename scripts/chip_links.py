# Which import links feed which export links in Southeast Asia's chip trade (UN Comtrade
# monthly, by partner). For each economy, the growth of imports from one partner is compared
# with the growth of exports to another, after taking out the world chip cycle. Follows the
# MyEcons semiconductor page (myecons.com), which does this for Malaysia.
#   data/chip_links.json
# Published values are derived only: correlations. Needs COMTRADE_API_KEY; without it, or
# if too little data arrives, the old file is kept.
import json, math, sys
from collections import defaultdict
from datetime import date

import numpy as np

import chip_monthly as cm

PART = {"CHN": [156], "HKG": [344], "TWN": [490], "KOR": [410], "JPN": [392], "USA": [842], "SGP": [702], "MYS": [458]}
OF = {c: p for p, cs in PART.items() for c in cs}
IN, OUT = {"chips": ["chips"], "parts": ["chips", "comp"]}, {"chips": ["chips"], "parts": ["chips", "comp", "final"]}
PAIRS = {"chips": "Chips in, chips out", "parts": "Chips and components in, all electronics out"}
MAXLAG, ROLL, MIN_N = 3, 36, 60
Z1, Z4 = 1.96, 2.50        # 5% critical values: one lag, and the best of four lags (Bonferroni)
MIN_SHARE = 0.01           # links under 1% of the flow are left out: small links swing at random


def fetch(months):
    """partner flows (economy, flow, partner, code) and world totals (economy, flow, code), each {month index: value}"""
    P, W, pos = defaultdict(lambda: defaultdict(float)), defaultdict(dict), {m: i for i, m in enumerate(months)}
    for i in range(0, len(months), 12):
        block = months[i:i + 12]
        rows = cm.comtrade(reporterCode=",".join(map(str, sorted(cm.ISO))), partnerCode=",".join(map(str, [0, *sorted(OF)])),
                           period=",".join(block), flowCode="M,X", cmdCode=",".join(cm.CODES))
        print(f"  {block[0]}-{block[-1]}: {len(rows)} rows")
        if len(rows) >= 100000:
            sys.exit("A monthly request hit the 100,000-record cap; keeping the old file.")
        for r in rows:
            c, v, f, m = cm.ISO.get(r.get("reporterCode")), r.get("primaryValue"), r.get("flowCode"), str(r.get("period"))
            if not c or not v or f not in ("M", "X") or m not in pos or m < cm.BAD.get(c, "0"):
                continue
            if r.get("partnerCode") == 0:
                W[(c, f, str(r["cmdCode"]))][pos[m]] = float(v)
            elif r.get("partnerCode") in OF:
                P[(c, f, OF[r["partnerCode"]], str(r["cmdCode"]))][pos[m]] += float(v)
    return P, W


def flow(P, W, c, f, partner, layers, T):
    """monthly trade with one partner; zero where the economy reported the month but not this partner"""
    out = np.zeros(T)
    for n in layers:
        world = cm.layer(W, c, f, n, T)
        plus, minus = cm.LAYERS[n]
        v = np.array([sum(P.get((c, f, partner, k), {}).get(t, 0) for k in plus) - sum(P.get((c, f, partner, k), {}).get(t, 0) for k in minus) for t in range(T)])
        out += np.where(np.isnan(world), np.nan, np.maximum(v, 0))
    return out


def growth(a):
    s = np.where(cm.sum3(a) > 0, cm.sum3(a), np.nan)
    g = np.full(len(a), np.nan)
    g[12:] = 100 * (np.log(s[12:]) - np.log(s[:-12]))
    return g


def bridge(g, most=3):
    """fill gaps of up to three months in the world cycle, each of which would otherwise cost seven months of results"""
    ok = np.flatnonzero(~np.isnan(g)); out = g.copy()
    for a, b in zip(ok[:-1], ok[1:]):
        if 1 < b - a <= most + 1:
            out[a + 1:b] = np.interp(np.arange(a + 1, b), [a, b], [g[a], g[b]])
    return out


def rolling(x, y, lab):
    """three-year correlation in the same month (a lag picked on the whole period is arbitrary when
    the link is weak, and can turn the line around); only up to the last month with data"""
    T, out = len(y), []
    for t in range(ROLL - 1, T):
        s = slice(t - ROLL + 1, t + 1); ok = ~np.isnan(x[s]) & ~np.isnan(y[s])
        if ok[-1] and ok.sum() >= 30:
            out.append([lab[t], round(float(np.corrcoef(x[s][ok], y[s][ok])[0, 1]), 2)])
    return out


def best(x, y):
    R = [(k, *cm.corr(x, y, k)) for k in range(MAXLAG + 1)]
    if any(r[1] is None or r[3] < MIN_N for r in R):
        return None
    k, r, crit, n = max(R, key=lambda q: q[1])
    m = Z1 * Z1 / crit ** 2 - Z1 * Z1        # effective sample behind the one-lag critical value
    return {"r": round(r, 2), "lag": k, "sig": int(r > Z4 / math.sqrt(m + Z4 * Z4)), "n": n}


def analyse(P, W, months):
    T, lab = len(months), [m[:4] + "-" + m[4:] for m in months]
    out = {}
    for c in cm.SEA:
        cyc = bridge(cm.world_growth(W, [w for w in cm.WORLD if w != c], "chips", T))
        E = {}
        for q in PAIRS:
            res = {}
            for f, L in (("M", IN[q]), ("X", OUT[q])):
                tot = sum(cm.layer(W, c, f, n, T) for n in L)
                for p in PART:
                    if p == c: continue
                    a = flow(P, W, c, f, p, L, T); ok = ~np.isnan(a) & ~np.isnan(tot)
                    if ok.sum() >= MIN_N and a[ok].sum() >= MIN_SHARE * tot[ok].sum():
                        res[(f, p)] = cm.residual(growth(a), cyc)
            cells = {f"{a}>{b}": h for (f, a), x in res.items() if f == "M" for (g, b), y in res.items() if g == "X" if (h := best(x, y))}
            if not cells: continue
            roll, wide = [], None
            if "CHN>USA" in cells:
                roll = rolling(res[("M", "CHN")], res[("X", "USA")], lab)
                both = sum(flow(P, W, c, "M", p, IN[q], T) for p in ("CHN", "HKG"))      # check: Hong Kong counted with China
                x = cm.residual(growth(both), cyc)
                if (h := best(x, res[("X", "USA")])):
                    wide = {**h, "roll": rolling(x, res[("X", "USA")], lab)}
            E[q] = {"cells": cells, "roll": roll, "with_hk": wide}
        if E:
            out[c] = E
        print(f"  {c}:", {q: len(v["cells"]) for q, v in E.items()})
    return out


def main():
    if not cm.KEY:
        print("COMTRADE_API_KEY is not set; keeping the old data/chip_links.json.")
        return
    t = date.today()
    months = [f"{y}{m:02d}" for y in range(cm.START, t.year + 1) for m in range(1, 13) if (y, m) < (t.year, t.month)]
    P, W = fetch(months)
    res = analyse(P, W, months)
    if len(res) < 2:
        sys.exit("Too little monthly data; keeping the old file.")
    json.dump({"updated": t.isoformat(), "pairs": PAIRS, "partners": list(PART), "roll": ROLL, "economies": res,
               "note": "Correlation of year-on-year growth (3-month sums) of imports from one partner with exports to another, 0 to 3 months later, after removing the world chip cycle; "
                       "sig = above the 5% critical value for the best of four lags, allowing for autocorrelation. with_hk = China to US with Hong Kong counted as China. Gaps of up to three months in the world cycle are interpolated. Method after MyEcons (myecons.com). Derived results only."},
              open(cm.D + "chip_links.json", "w"), separators=(",", ":"))
    print("written; economies:", ", ".join(res))


if __name__ == "__main__":
    main()
