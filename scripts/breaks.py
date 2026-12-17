"""Structural-break tests for every country x indicator series in data/series.csv.

Writes data/breaks.json (read by the dashboard) and data/breaks.csv (download).
Results are FLAGS for analysts to review, not findings: annual series are short
and strongly autocorrelated, so the tests have limited power and can over-detect.
Analysts confirm or reject each flagged break in data/breaks_review.csv.

Tests (model in every case: intercept + linear trend, y_t = a + b*t + e_t):
  F statistics (Bai-Perron supF, Chow) are divided by an AR(1) long-run
  variance factor to temper over-rejection from serial correlation.
  * Bai-Perron: least-squares dating of up to M breaks in intercept and trend
    by dynamic programming (2 breaks max below 36 obs, 3 below 50, else 4); number of breaks chosen by BIC; supF(1|0) reported
    against the Bai-Perron (2003) 5% critical value for q=2, trimming 0.15.
  * Chow: F-test for a break at known shock years (1974, 1980, 1986, 1998, 2009, 2020).
  * Zivot-Andrews: unit-root test allowing one break in intercept and trend.
  * OLS-CUSUM (Ploberger-Kramer): parameter stability of the full-sample trend.
"""
import csv, json, math, warnings
from datetime import date

import numpy as np
from scipy import stats
from statsmodels.stats.diagnostic import breaks_cusumolsresid
from statsmodels.tsa.stattools import zivot_andrews

warnings.filterwarnings("ignore")

MIN_OBS = 15            # skip shorter series
MIN_OBS_ZA = 20         # Zivot-Andrews needs a bit more
TRIM = 0.15             # minimum segment length as a share of the sample
MIN_SEG = 5             # ... and never fewer than 5 years
SUPF_CV_5 = 11.47       # Bai & Perron (2003), q=2 regressors, eps=0.15, 1 break, 5%
KNOWN = {1974: "First oil shock", 1980: "Second oil shock", 1986: "Plaza Accord / commodity slump",
         1998: "Asian Financial Crisis", 2009: "Global Financial Crisis", 2020: "COVID-19"}
ALPHA = 0.05


def ssr_segment(t, y):
    """SSR of OLS y = a + b*t on one segment."""
    X = np.column_stack([np.ones_like(t), t])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    r = y - X @ beta
    return float(r @ r), r


def lrv_factor(resid):
    """Long-run / short-run variance ratio from AR(1) residual autocorrelation,
    (1+rho)/(1-rho) with rho clipped to [0, 0.8]. Dividing an F statistic by it
    is a simple guard against the over-rejection that serial correlation causes."""
    r = np.asarray(resid)
    if len(r) < 4 or np.allclose(r, 0):
        return 1.0
    rho = float(np.corrcoef(r[:-1], r[1:])[0, 1])
    rho = min(max(rho if np.isfinite(rho) else 0.0, 0.0), 0.8)
    return (1 + rho) / (1 - rho)


def split_resid(t, y, idx):
    return np.concatenate([ssr_segment(t[:idx], y[:idx])[1], ssr_segment(t[idx:], y[idx:])[1]])


def bai_perron(t, y, max_breaks):
    """Global least-squares break dates for m = 0..max_breaks (dynamic programming)."""
    n, h = len(y), max(MIN_SEG, math.ceil(TRIM * len(y)))
    # cost[i][j] = SSR of segment y[i:j] (j exclusive)
    cost = np.full((n + 1, n + 1), np.inf)
    for i in range(n):
        for j in range(i + h, n + 1):
            cost[i, j] = ssr_segment(t[i:j], y[i:j])[0]
    best = {0: (cost[0, n], [])}
    # V[m][j] = min SSR of y[0:j] with m breaks; P stores the last break position
    V = [cost[0].copy()]
    P = [None]
    for m in range(1, max_breaks + 1):
        Vm, Pm = np.full(n + 1, np.inf), np.zeros(n + 1, dtype=int)
        for j in range((m + 1) * h, n + 1):
            cands = [(V[m - 1][k] + cost[k, j], k) for k in range(m * h, j - h + 1)]
            if cands:
                Vm[j], Pm[j] = min(cands)
        V.append(Vm); P.append(Pm)
        if not np.isfinite(Vm[n]):
            break
        # backtrack
        pos, j = [], n
        for mm in range(m, 0, -1):
            k = P[mm][j]; pos.append(k); j = k
        best[m] = (Vm[n], sorted(pos))
    return best


def analyse(years, values):
    t = np.asarray(years, dtype=float)
    y = np.asarray(values, dtype=float)
    n = len(y)
    out = {"n": n, "first": int(years[0]), "last": int(years[-1])}
    ssr0, resid0 = ssr_segment(t, y)
    k = 2  # parameters per regime

    # --- Bai-Perron -------------------------------------------------------
    max_b = 2 if n < 36 else 3 if n < 50 else 4
    res = bai_perron(t, y, max_b)
    bic = {m: n * math.log(max(s, 1e-12) / n) + (k * (m + 1) + m) * math.log(n) for m, (s, _) in res.items()}
    m_bic = min(bic, key=bic.get)
    supf = None
    if 1 in res:
        ssr1 = res[1][0]
        if ssr1 > 0:
            adj = lrv_factor(split_resid(t, y, res[1][1][0]))
            supf = ((ssr0 - ssr1) / k) / (ssr1 / (n - 2 * k)) / adj
    bp_years = [int(years[p]) for p in res[m_bic][1]]  # first year of each new regime
    out["bp"] = {
        "breaks": bp_years,
        "supF": None if supf is None else round(supf, 2),
        "significant": bool(supf is not None and supf > SUPF_CV_5 and m_bic > 0),
    }

    # --- Chow at known dates ---------------------------------------------
    chow = []
    for yr, label in KNOWN.items():
        idx = int(np.searchsorted(t, yr))
        if idx < k + 1 or n - idx < k + 1 or yr not in years:
            continue
        s1, _ = ssr_segment(t[:idx], y[:idx]); s2, _ = ssr_segment(t[idx:], y[idx:])
        su = s1 + s2
        if su <= 0:
            continue
        F = ((ssr0 - su) / k) / (su / (n - 2 * k)) / lrv_factor(split_resid(t, y, idx))
        p = float(stats.f.sf(F, k, n - 2 * k))
        chow.append({"year": yr, "event": label, "F": round(F, 2), "p": round(p, 4)})
    out["chow"] = chow

    # --- Zivot-Andrews -------------------------------------------------------
    if n >= MIN_OBS_ZA and np.std(y) > 0:
        try:
            za = zivot_andrews(y, trim=TRIM, maxlag=2, regression="ct", autolag="AIC")
            out["za"] = {"stat": round(float(za[0]), 2), "p": round(float(za[1]), 4), "year": int(years[int(za[4])])}
        except Exception as exc:
            out["za"] = {"error": str(exc)[:80]}

    # --- OLS-CUSUM -------------------------------------------------------
    try:
        stat, p, _ = breaks_cusumolsresid(resid0, ddof=k)
        out["cusum"] = {"stat": round(float(stat), 2), "p": round(float(p), 4)}
    except Exception as exc:
        out["cusum"] = {"error": str(exc)[:80]}
    return out


def clean(o):
    """Replace NaN/inf (e.g. a degenerate test) with null so the JSON stays valid."""
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [clean(v) for v in o]
    return o


def main():
    series = {}
    with open("data/series.csv") as f:
        for r in csv.DictReader(f):
            series.setdefault((r["country"], r["indicator"]), []).append((int(r["year"]), float(r["value"])))

    results, flat = [], []
    for (c, i), obs in sorted(series.items()):
        obs.sort()
        years = [o[0] for o in obs]; vals = [o[1] for o in obs]
        if len(obs) < MIN_OBS:
            continue
        r = {"country": c, "indicator": i, **analyse(years, vals)}
        results.append(r)
        for yb in r["bp"]["breaks"]:
            flat.append([c, i, "Bai-Perron", yb, r["bp"]["supF"], "", int(r["bp"]["significant"])])
        for ch in r["chow"]:
            flat.append([c, i, "Chow", ch["year"], ch["F"], ch["p"], int(ch["p"] < ALPHA) if math.isfinite(ch["p"]) else 0])
        if "stat" in r.get("za", {}):
            flat.append([c, i, "Zivot-Andrews", r["za"]["year"], r["za"]["stat"], r["za"]["p"], int(r["za"]["p"] < ALPHA)])
        if "stat" in r.get("cusum", {}):
            flat.append([c, i, "CUSUM", "", r["cusum"]["stat"], r["cusum"]["p"], int(r["cusum"]["p"] < ALPHA)])

    json.dump(clean({
        "generated": date.today().isoformat(),
        "alpha": ALPHA,
        "known_dates": KNOWN,
        "note": "Automated flags for analyst review. Model: intercept + trend. Short annual series: low power, possible over-detection.",
        "results": results,
    }), open("data/breaks.json", "w"), indent=1, allow_nan=False)
    with open("data/breaks.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["country", "indicator", "test", "break_year", "statistic", "p_value", "flag_5pct"])
        w.writerows([["" if isinstance(v, float) and not math.isfinite(v) else v for v in row] for row in flat])
    print(f"Analysed {len(results)} series; {sum(r['bp']['significant'] for r in results)} with a significant Bai-Perron break")


if __name__ == "__main__":
    main()
