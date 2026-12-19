"""High-frequency structural-break tests for fast-moving indicators (quarterly; monthly for the latest months).

Reads  data/hf_raw.csv   (scripts/fetch_hf.py: IMF QNEA, IMTS, CPI, ER; BIS total credit and policy rates)
Writes data/hf_q.csv     quarterly seasonally adjusted series used in the tests and charts
       data/hf_breaks.json

Why: annual tests (scripts/breaks.py) need five years after a break before it can be dated and date it only to
the year. Quarterly data shorten the minimum regime to two years and date breaks to the quarter, and an
end-of-sample test asks whether the latest quarters or months already depart from the current regime.

1. Seasonal adjustment. Unadjusted series (adj = NSA) are tested for stable seasonality with a Kruskal-Wallis
   test of the period-on-period log change by calendar month or quarter (as in X-13's diagnostics), at 1%. If
   seasonal, the log level is adjusted with robust STL (Cleveland et al. 1990; period 12 or 4, seasonal window 7
   years) and the test is repeated on the adjusted series to check for residual seasonality. Publisher-adjusted
   GDP is used as published. Moving holidays (Eid al-Fitr, Lunar New Year) are not modelled; adding monthly data
   up to quarters removes most of their effect.
2. Quarterly series. Monthly series are averaged to quarters (log levels), keeping only complete quarters.
   Tested variable: quarter-on-quarter % change (100 x change in log), or the level for the policy rate.
3. Bai-Perron (1998, 2003) multiple breaks in the mean, dated by global least squares (dynamic programming),
   minimum regime 8 quarters, at most 5 breaks. The number of breaks comes from the sequential supF(l+1|l) test
   with Newey-West (HAC) variances, against Bai-Perron 5% critical values for trimming 0.05 (conservative for
   shorter series). 95% intervals for each date follow Bai (1997): +/- 11.03 x long-run variance / shift^2.
4. End-of-sample test (after Andrews 2003): is the sum of deviations from the current regime's mean over the last
   m periods large relative to every other m-period window in the history? p-value = share of historical windows
   with a deviation at least as large. Quarterly m = 2 and 4; monthly m = 3 and 6 for monthly series.
Results are flags for analysts, not findings. numpy, scipy, statsmodels.
"""
import csv, json, math, os, warnings
from collections import defaultdict
from datetime import date

import numpy as np
from scipy import stats
from statsmodels.tsa.seasonal import STL

warnings.filterwarnings("ignore")
ROOT = os.path.join(os.path.dirname(__file__), "..")
D = lambda f: os.path.join(ROOT, "data", f)

MIN_SEG = 8              # quarters
MAX_BREAKS = 5
MIN_Q = 32               # skip series shorter than 8 years of quarters
SEQ_CV = [9.63, 11.14, 12.16, 12.83, 13.45]   # Bai-Perron (2003) supF(l+1|l), q=1, eps=0.05, 5%
CI_Q = 11.03             # 97.5% quantile of argmax of W(s) - |s|/2 (Bai 1997)
SEAS_P = 0.01
OUT_Z = 4.0              # one-off shock: |deviation from the local median| > 4 robust standard deviations
OUT_WIN = 9              # centred rolling-median window (quarters)
OUT_MAX = 0.05           # at most 5% of quarters treated as one-off shocks
LEVEL = set()            # series tested in levels (none at present)
NO_LOG = set()
LABEL = {"gdp": "Real GDP", "exports": "Merchandise exports", "imports": "Merchandise imports",
         "cpi": "Consumer prices", "fx": "Exchange rate (per US$)", "credit": "Private credit"}
UNIT = {"gdp": "q/q % change", "exports": "q/q % change", "imports": "q/q % change", "cpi": "q/q % change",
        "fx": "q/q % change (+ = depreciation)", "credit": "q/q % change"}
ORDER = ["gdp", "exports", "imports", "cpi", "credit", "fx"]


# ------------------------------------------------------------------ periods
def pidx(p):
    """Period string -> (freq, integer index)."""
    y = int(p[:4])
    if "Q" in p:
        return "Q", y * 4 + int(p[-1]) - 1
    return "M", y * 12 + int(p[5:7]) - 1


def plab(freq, i):
    return f"{i // 4}-Q{i % 4 + 1}" if freq == "Q" else f"{i // 12}-{i % 12 + 1:02d}"


def contiguous(idx, vals, max_gap=2):
    """Longest run with gaps of at most max_gap periods, linearly interpolated."""
    order = np.argsort(idx)
    idx, vals = np.asarray(idx)[order], np.asarray(vals, float)[order]
    runs, s = [], 0
    for k in range(1, len(idx) + 1):
        if k == len(idx) or idx[k] - idx[k - 1] > max_gap + 1:
            runs.append((s, k)); s = k
    a, b = max(runs, key=lambda r: idx[r[1] - 1] - idx[r[0]])
    full = np.arange(idx[a], idx[b - 1] + 1)
    return full, np.interp(full, idx[a:b], vals[a:b])


# ------------------------------------------------------------------ seasonality
def kw_seasonal(x, period, start):
    """Kruskal-Wallis p-value for differences in the period-on-period change by season."""
    d = np.diff(x)
    seas = (np.arange(1, len(x)) + start) % period
    groups = [d[seas == s] for s in range(period) if (seas == s).sum() >= 3]
    if len(groups) < period:
        return None
    try:
        return float(stats.kruskal(*groups).pvalue)
    except ValueError:
        return None


def adjust(x, period, start):
    """Return (adjusted series, info)."""
    p0 = kw_seasonal(x, period, start)
    info = {"kw_p_raw": None if p0 is None else round(p0, 4), "adjusted": False}
    if p0 is None or p0 >= SEAS_P or len(x) < 3 * period:
        return x, info
    # STL seasonal window: 7 years by default; if seasonality is left over, try slower-moving patterns (shorter windows can absorb shocks such as COVID-19 into the seasonal factor)
    for win in (7, 11, 15):
        xa = x - STL(x, period=period, seasonal=win, robust=True).fit().seasonal
        p1 = kw_seasonal(xa, period, start)
        if p1 is None or p1 >= SEAS_P:
            break
    info.update(adjusted=True, stl_window=win, kw_p_adj=None if p1 is None else round(p1, 4),
                residual_seasonality=bool(p1 is not None and p1 < SEAS_P))
    return xa, info


# ------------------------------------------------------------------ one-off shocks
def one_offs(y):
    """Additive outliers in growth: quarters far from the centred rolling median. Returns (cleaned y, list).
    A one-off shock is a "level shift" if, a year on, the cumulative deviation from the local median still
    has the same sign and is at least half the initial deviation (the lost or gained level was not made up);
    otherwise "reversed"."""
    n, w = len(y), OUT_WIN // 2
    med = np.array([np.median(y[max(0, i - w): i + w + 1]) for i in range(n)])
    dev = y - med
    sd = 1.4826 * np.median(np.abs(dev - np.median(dev)))
    if sd <= 0:
        return y.copy(), []
    z = dev / sd
    cand = [i for i in np.argsort(-np.abs(z)) if abs(z[i]) > OUT_Z][: max(1, int(OUT_MAX * n))]
    yc, out = y.copy(), []
    for i in cand:
        yc[i] = med[i]
    # consecutive flagged quarters form one episode (e.g. the COVID-19 fall and rebound in 2020-Q2 and Q3)
    eps, cur = [], []
    for i in sorted(cand):
        if cur and i != cur[-1] + 1:
            eps.append(cur); cur = []
        cur.append(i)
    if cur:
        eps.append(cur)
    for e in eps:
        a, b = e[0], e[-1]
        size = float(dev[a: b + 1].sum())
        peak = max(e, key=lambda i: abs(z[i]))
        cum = float(np.sum(y[a: b + 5] - med[a: b + 5])) if b + 4 < n else None
        kind = None if cum is None else ("level shift" if cum * size > 0 and abs(cum) >= 0.5 * abs(size) else "reversed")
        out.append({"i": int(a), "j": int(b), "size": round(size, 2), "z": round(float(z[peak]), 1),
                    "cum4": None if cum is None else round(cum, 2), "kind": kind})
    return yc, out


# ------------------------------------------------------------------ Bai-Perron in the mean
def nw_lrv(e):
    e = np.asarray(e) - np.mean(e)
    n = len(e)
    L = int(math.floor(4 * (n / 100) ** (2 / 9)))
    v = float(e @ e) / n
    for l in range(1, L + 1):
        v += 2 * (1 - l / (L + 1)) * float(e[l:] @ e[:-l]) / n
    return max(v, 1e-12)


def seg_ssr(c1, c2, i, j):
    n = j - i
    s = c1[j] - c1[i]
    return (c2[j] - c2[i]) - s * s / n


def dp_breaks(y, mmax, h):
    n = len(y)
    c1 = np.concatenate([[0], np.cumsum(y)]); c2 = np.concatenate([[0], np.cumsum(y * y)])
    V = [np.full(n + 1, np.inf)]
    for j in range(h, n + 1):
        V[0][j] = seg_ssr(c1, c2, 0, j)
    P = [None]
    sol = {0: []}
    for m in range(1, mmax + 1):
        Vm, Pm = np.full(n + 1, np.inf), np.zeros(n + 1, int)
        for j in range((m + 1) * h, n + 1):
            best, bk = np.inf, -1
            for k in range(m * h, j - h + 1):
                v = V[m - 1][k] + seg_ssr(c1, c2, k, j)
                if v < best:
                    best, bk = v, k
            Vm[j], Pm[j] = best, bk
        V.append(Vm); P.append(Pm)
        if not np.isfinite(Vm[n]):
            break
        bks, j = [], n
        for mm in range(m, 0, -1):
            j = P[mm][j]; bks.append(j)
        sol[m] = sorted(bks)
    return sol


def supf_segment(y, h):
    """HAC supF for one break in the mean of y; returns (stat, position)."""
    n = len(y)
    best, pos = 0.0, None
    for k in range(h, n - h + 1):
        a, b = y[:k], y[k:]
        e = np.concatenate([a - a.mean(), b - b.mean()])
        w = nw_lrv(e)
        f = (a.mean() - b.mean()) ** 2 / (w * (1 / len(a) + 1 / len(b)))
        if f > best:
            best, pos = f, k
    return best, pos


def bai_perron(y, h=MIN_SEG, mmax=MAX_BREAKS):
    n = len(y)
    mmax = min(mmax, n // h - 1)
    if mmax < 1:
        return [], []
    sol = dp_breaks(y, mmax, h)
    seq, chosen = [], 0
    for l in range(0, mmax):
        bounds = [0] + sol.get(l, []) + [n]
        stat = 0.0
        for a, b in zip(bounds[:-1], bounds[1:]):
            if b - a >= 2 * h:
                stat = max(stat, supf_segment(y[a:b], h)[0])
        seq.append(round(stat, 2))
        if stat > SEQ_CV[l] and (l + 1) in sol:
            chosen = l + 1
        else:
            break
    return sol.get(chosen, []), seq


def regimes(y, bks):
    bounds = [0] + list(bks) + [len(y)]
    return [(a, b, float(np.mean(y[a:b]))) for a, b in zip(bounds[:-1], bounds[1:])]


def ci(y, bks):
    out = []
    reg = regimes(y, bks)
    for j, k in enumerate(bks):
        a, _, m1 = reg[j]; _, b, m2 = reg[j + 1]
        e = np.concatenate([y[a:k] - m1, y[k:b] - m2])
        half = int(math.ceil(CI_Q * nw_lrv(e) / max((m2 - m1) ** 2, 1e-12)))
        out.append((max(a + 1, k - half), min(b - 1, k + half)))
    return out


def end_test(y, m, h=MIN_SEG):
    """Deviation of the last m obs from the current regime vs all earlier m-windows."""
    n = len(y)
    if n - m < 3 * h:
        return None
    base = y[: n - m]
    bks, _ = bai_perron(base, h)
    reg = regimes(base, bks)
    mu = reg[-1][2]
    e = np.concatenate([base[a:b] - mm for a, b, mm in reg])
    s = float(np.sum(y[n - m:] - mu))
    ref = np.array([abs(e[j:j + m].sum()) for j in range(0, n - 2 * m + 1)])
    p = (1 + int((ref >= abs(s)).sum())) / (1 + len(ref))
    return {"m": m, "dev": round(s / m, 3), "regime_mean": round(mu, 3), "p": round(p, 3)}


# ------------------------------------------------------------------ main
def main():
    raw = defaultdict(lambda: {"idx": [], "val": [], "adj": None, "freq": None})
    for r in csv.DictReader(open(D("hf_raw.csv"))):
        k = (r["country"], r["series"])
        f, i = pidx(r["period"])
        raw[k]["idx"].append(i); raw[k]["val"].append(float(r["value"]))
        raw[k]["adj"], raw[k]["freq"] = r["adj"], f
    out_series, qrows = [], []
    for (c, s), d in sorted(raw.items(), key=lambda kv: (ORDER.index(kv[0][1]), kv[0][0])):
        f, adj = d["freq"], d["adj"]
        period = 12 if f == "M" else 4
        idx, v = contiguous(d["idx"], d["val"])
        x = v if s in NO_LOG else 100 * np.log(v)
        if len(x) < 3 * period:
            continue
        info = {"adjusted": False, "publisher_sa": adj == "SA"}
        if adj == "NSA":
            x, si = adjust(x, period, int(idx[0]))
            info.update(si)
        # monthly growth for the monthly end-of-sample test
        monthly = None
        if f == "M":
            q = idx // 3
            qs = sorted(set(q))
            qidx = np.array([qq for qq in qs if (q == qq).sum() == 3])
            ql = np.array([x[q == qq].mean() for qq in qidx])
            mg = x if s in LEVEL else np.diff(x)
            monthly = (idx if s in LEVEL else idx[1:], mg)
        else:
            qidx, ql = idx, x
        if s in LEVEL:
            y, yidx = ql, qidx
        else:
            y, yidx = np.diff(ql), qidx[1:]
        if len(y) < MIN_Q:
            continue
        yraw = y
        y, outs = one_offs(yraw)
        bks, seq = bai_perron(y)
        reg = regimes(y, bks)
        cis = ci(y, bks)
        rec = {"country": c, "series": s, "label": LABEL[s], "unit": UNIT[s], "freq_source": f,
               "first": plab("Q", int(yidx[0])), "last": plab("Q", int(yidx[-1])), "n": len(y),
               "seasonal": info, "seq_supf": [float(v) for v in seq],
               "one_offs": [{"date": plab("Q", int(yidx[o["i"]])), "end": plab("Q", int(yidx[o["j"]])), **{k: v for k, v in o.items() if k not in ("i", "j")}} for o in outs],
               "breaks": [{"date": plab("Q", int(yidx[k])), "lo": plab("Q", int(yidx[a])), "hi": plab("Q", int(yidx[b])),
                           "before": round(reg[j][2], 3), "after": round(reg[j + 1][2], 3)}
                          for j, (k, (a, b)) in enumerate(zip(bks, cis))],
               "regimes": [{"from": plab("Q", int(yidx[a])), "to": plab("Q", int(yidx[b - 1])), "mean": round(mm, 3)} for a, b, mm in reg],
               "g": [round(float(v), 2) for v in yraw],
               "end_q": [t for t in (end_test(yraw, 2), end_test(yraw, 4)) if t]}
        if monthly is not None:
            mi, mg = monthly
            # map quarterly regimes onto months and test the latest months against the current regime
            mreg = np.searchsorted(yidx[bks] if bks else np.array([], int), mi // 3, side="right")
            last = mreg == mreg[-1]
            if last.sum() > 24:
                ends = []
                for m in (3, 6):
                    hist, mr = mg[:-m], mreg[:-m]
                    means = {r: hist[mr == r].mean() for r in set(mr)}
                    e = hist - np.array([means[r] for r in mr])
                    mu = float(means[mreg[-1]])
                    sdev = float(np.sum(mg[-m:] - mu))
                    ref = np.array([abs(e[j:j + m].sum()) for j in range(0, len(e) - m + 1)])
                    p = (1 + int((ref >= abs(sdev)).sum())) / (1 + len(ref))
                    ends.append({"m": m, "dev": round(sdev / m, 3), "regime_mean": round(mu, 3), "p": round(p, 3),
                                 "last": plab("M", int(mi[-1]))})
                rec["end_m"] = ends
        out_series.append(rec)
        lev = ql if s in LEVEL else ql
        for k, i in enumerate(qidx):
            g = None
            if s not in LEVEL and k > 0 and qidx[k - 1] == i - 1:
                g = round(float(ql[k] - ql[k - 1]), 4)
            qrows.append((c, s, plab("Q", int(i)), round(float(lev[k]), 4), "" if g is None else g))
        nb = len(bks)
        print(f"{c} {s:8s} {rec['first']}..{rec['last']} n={len(y)} seas={'adj' if info.get('adjusted') else ('pub' if info['publisher_sa'] else '-')} "
              f"oo={[(o['date'], o['kind']) for o in rec['one_offs']]} breaks={[b['date'] for b in rec['breaks']]} seq={seq} endq={[ (t['m'], t['p']) for t in rec['end_q']]} endm={[(t['m'], t['p']) for t in rec.get('end_m', [])]}")
    with open(D("hf_q.csv"), "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["country", "series", "quarter", "level", "growth"])
        w.writerows(qrows)
    meta = json.load(open(D("hf_meta.json"))) if os.path.exists(D("hf_meta.json")) else {}
    out = {"generated": date.today().isoformat(), "min_seg": MIN_SEG, "max_breaks": MAX_BREAKS, "cv": SEQ_CV,
           "order": ORDER, "labels": LABEL, "units": UNIT, "series": out_series,
           "sources": {"gdp": "IMF Quarterly National Accounts (IMF.STA:QNEA)", "exports": "IMF International Trade in Goods (IMF.STA:IMTS)",
                       "imports": "IMF International Trade in Goods (IMF.STA:IMTS)", "cpi": "IMF Consumer Price Index (IMF.STA:CPI)",
                       "fx": "IMF Exchange Rates (IMF.STA:ER)", "credit": "BIS total credit statistics (WS_TC)"},
           "data_updated": meta.get("updated")}
    json.dump(out, open(D("hf_breaks.json"), "w"), separators=(",", ":"))
    print("wrote hf_breaks.json:", len(out_series), "series")


if __name__ == "__main__":
    main()
