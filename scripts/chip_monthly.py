# Monthly dynamics of the chip chain in Southeast Asia (UN Comtrade monthly, HS as
# reported): which flows move first (lead-lag) and how swings grow along the chain
# (bullwhip). Follows the method of the MyEcons semiconductor page (myecons.com),
# which covers Malaysia, for every Southeast Asian chip economy that reports monthly.
#
# Published values are derived only: growth rates, correlations and relative
# volatility; no trade values are released. Needs COMTRADE_API_KEY; without it, or if
# too little data arrives, the old data/chip_monthly.json is kept.
import json, os, sys, time, urllib.error, urllib.parse, urllib.request
from collections import defaultdict
from datetime import date

import numpy as np

D = os.path.join(os.path.dirname(__file__), "..", "data") + "/"
KEY = os.environ.get("COMTRADE_API_KEY", "").strip()
START = 2010

SEA = {"IDN": 360, "MYS": 458, "PHL": 608, "SGP": 702, "THA": 764, "VNM": 704}
WORLD = {"CHN": 156, "KOR": 410, "JPN": 392, "USA": 842, "SGP": 702, "DEU": 276}   # world chip cycle, as on MyEcons
ISO = {v: k for k, v in {**SEA, **WORLD}.items()}
LAYERS = {   # layer -> (codes added, codes taken out)
    "equip": (["8486", "381800"], []),
    "chips": (["8542"], []),
    "comp": (["8532", "8533", "8534", "847330", "847170", "851770", "851771", "851779"], []),
    "final": (["8471", "8517", "8528"], ["847170", "851770", "851771", "851779"]),
}
CODES = sorted({c for a, b in LAYERS.values() for c in a + b})
LAGS = list(range(-6, 7))
MIN_N = 60          # months of overlap needed for a correlation
ROLL = 36
MIN_WORLD = 4       # reporters needed in a month for the world series
BAD = {"PHL": "201301"}   # chip codes before this month look like reporting gaps, so they are dropped


def http(url, headers=None, timeout=180):
    req = urllib.request.Request(url, headers={"User-Agent": "seasc-dashboard-bot", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def comtrade(**params):
    q = {"partnerCode": 0, "partner2Code": 0, "customsCode": "C00", "motCode": 0, "includeDesc": "false", **params}
    url = "https://comtradeapi.un.org/data/v1/get/C/M/HS?" + urllib.parse.urlencode(q)
    for attempt in range(5):
        try:
            js = json.loads(http(url, {"Ocp-Apim-Subscription-Key": KEY}))
            time.sleep(1.5)
            if js.get("error"):
                print("  API error:", str(js["error"])[:200])
            return js.get("data") or []
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                why = e.read().decode("utf-8", "replace")[:300]   # says whether the key is wrong or the daily quota is used up
                sys.exit(f"Comtrade refused the request ({e.code}): {why or 'no reason given; check the COMTRADE_API_KEY secret'}. Keeping the old file.")
            wait = 60 if e.code == 429 else 10 * (attempt + 1)
            print(f"  HTTP {e.code}, retry in {wait}s"); time.sleep(wait)
        except Exception as e:
            print(f"  {type(e).__name__}: {e}; retry"); time.sleep(10 * (attempt + 1))
    sys.exit("A Comtrade request failed five times; keeping the old file.")


def fetch(months):
    """(economy, flow, code) -> {month index: value}"""
    out = defaultdict(dict)
    pos = {m: i for i, m in enumerate(months)}
    for i in range(0, len(months), 12):
        block = months[i:i + 12]
        rows = comtrade(reporterCode=",".join(map(str, sorted(ISO))), period=",".join(block), flowCode="M,X", cmdCode=",".join(CODES))
        print(f"  {block[0]}-{block[-1]}: {len(rows)} rows")
        for r in rows:
            c, v = ISO.get(r.get("reporterCode")), r.get("primaryValue")
            if c and v and r.get("flowCode") in ("M", "X") and str(r.get("period")) in pos and str(r["period"]) >= BAD.get(c, "0"):
                out[(c, r["flowCode"], str(r["cmdCode"]))][pos[str(r["period"])]] = float(v)
    return out


def layer(raw, c, flow, name, T):
    """monthly value of one layer; missing where none of its codes was reported"""
    plus, minus = LAYERS[name]
    a = np.full(T, np.nan)
    for t in range(T):
        v = [raw[(c, flow, k)][t] for k in plus if t in raw.get((c, flow, k), {})]
        if v:
            a[t] = max(sum(v) - sum(raw.get((c, flow, k), {}).get(t, 0) for k in minus), 0) or np.nan
    return a


def sum3(a):
    s = np.full(len(a), np.nan)
    s[2:] = a[2:] + a[1:-1] + a[:-2]
    return s


def growth(a):
    """year-on-year log growth (%) of 3-month sums"""
    s = sum3(a)
    g = np.full(len(a), np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        g[12:] = 100 * (np.log(s[12:]) - np.log(s[:-12]))
    return g


def acf(x, k):
    ok = ~np.isnan(x[:-k]) & ~np.isnan(x[k:])
    return np.corrcoef(x[:-k][ok], x[k:][ok])[0, 1] if ok.sum() > 12 else 0.0


def corr(x, y, lag=0):
    """correlation of x(t) with y(t+lag), with a 5% critical value whose effective
    sample allows for autocorrelation in both series (Bartlett): lag > 0 = x leads"""
    if lag > 0: x, y = x[:-lag], y[lag:]
    elif lag < 0: x, y = x[-lag:], y[:lag]
    ok = ~np.isnan(x) & ~np.isnan(y)
    n = int(ok.sum())
    if n < 12:
        return None, None, n
    r = float(np.corrcoef(x[ok], y[ok])[0, 1])
    K = min(24, n // 4)
    d = 1 + 2 * sum((1 - k / n) * acf(x, k) * acf(y, k) for k in range(1, K + 1))
    ne = min(n, max(6.0, n / max(d, 1e-6)))
    t = 1.96
    return r, float(min(0.95, t / np.sqrt(ne - 2 + t * t))), n


def residual(y, cyc):
    """growth less its fitted response to the world chip cycle (same month and three either side)"""
    T = len(y)
    X = np.column_stack([np.ones(T)] + [np.r_[np.full(max(k, 0), np.nan), cyc[max(-k, 0):T - max(k, 0)], np.full(max(-k, 0), np.nan)] for k in range(-3, 4)])
    ok = ~np.isnan(y) & ~np.isnan(X).any(1)
    e = np.full(T, np.nan)
    if ok.sum() >= MIN_N:
        b = np.linalg.lstsq(X[ok], y[ok], rcond=None)[0]
        e[ok] = y[ok] - X[ok] @ b
    return e


def profile(x, y):
    R = [corr(x, y, k) for k in LAGS]
    if min(r[2] for r in R) < MIN_N:
        return None
    r = [q[0] for q in R]
    i = int(np.argmax(r))
    return {"r": [round(v, 3) for v in r], "peak": LAGS[i], "max": round(r[i], 3), "crit": round(R[i][1], 3), "n": R[LAGS.index(0)][2]}


def world_growth(raw, econ, name, T):
    """growth of the summed exports of a group of reporters. Each month compares the same
    reporters with themselves a year earlier, so a late or missing reporter does not
    create a jump; months with fewer than MIN_WORLD of them are left out."""
    S = np.array([sum3(layer(raw, c, "X", name, T)) for c in econ])
    g = np.full(T, np.nan)
    for t in range(12, T):
        ok = ~np.isnan(S[:, t]) & ~np.isnan(S[:, t - 12])
        if ok.sum() >= MIN_WORLD:
            g[t] = 100 * np.log(S[ok, t].sum() / S[ok, t - 12].sum())
    return g


def analyse(raw, months):
    T, W = len(months), list(WORLD)
    lab = [m[:4] + "-" + m[4:] for m in months]
    pts = lambda g: [[lab[t], round(float(g[t]), 1)] for t in range(T) if not np.isnan(g[t])]
    wfin = world_growth(raw, W, "final", T)
    out = {"economies": {}, "world": {}}
    for c in W:
        v = layer(raw, c, "X", "chips", T); miss = [lab[t] for t in range(T) if np.isnan(v[t])]
        print(f"  {c}: chip exports missing in {len(miss)} of {T} months", miss[:4], "...", miss[-8:])
    cyc_all = world_growth(raw, W, "chips", T)
    out["world"] = {"growth": {"chips": pts(cyc_all), "final": pts(wfin)}, "position": []}

    def place(g, ref):
        ok = ~np.isnan(g) & ~np.isnan(ref)
        if ok.sum() < MIN_N:
            return None
        p = profile(g, ref)
        return {"relvol": round(float(np.std(g[ok]) / np.std(ref[ok])), 2), "n": int(ok.sum()),
                **({"lead": p["peak"], "corr": p["max"], "crit": p["crit"]} if p else {})}

    for name in LAYERS:
        p = place(world_growth(raw, W, name, T), wfin)
        if p: out["world"]["position"].append({"k": name, **p})
    for c in SEA:
        cyc = world_growth(raw, [w for w in W if w != c], "chips", T)      # the cycle leaves out the economy itself
        G = {(f, n): growth(layer(raw, c, f, n, T)) for f, n in [("M", "equip"), ("M", "chips"), ("X", "chips"), ("X", "comp"), ("X", "final")]}
        x = G[("X", "chips")]
        have = [lab[t] for t in range(T) if not np.isnan(x[t])]
        if len(have) < MIN_N:
            print(f"  {c}: only {len(have)} usable months, left out")
            out["economies"][c] = {"n": len(have)}
            continue
        E = {k: residual(g, cyc) for k, g in G.items()}
        ll = []
        for a, b in [(("M", "chips"), ("X", "chips")), (("M", "equip"), ("X", "chips")), (("M", "chips"), ("X", "comp")), (("M", "chips"), ("X", "final"))]:
            raw_p, res_p = profile(G[a], G[b]), profile(E[a], E[b])
            if raw_p:
                ll.append({"from": "".join(a), "to": "".join(b), "raw": raw_p, "resid": res_p})
        w = profile(cyc, x)
        if w:
            ll.append({"from": "world", "to": "Xchips", "raw": w, "resid": None})
        roll = []
        for t in range(ROLL - 1, T):
            s = slice(t - ROLL + 1, t + 1)
            ok = ~np.isnan(x[s]) & ~np.isnan(cyc[s])
            if ok.sum() >= 30:
                roll.append([lab[t], round(float(np.corrcoef(x[s][ok], cyc[s][ok])[0, 1]), 3)])
        pos = [{"k": f + n, **p} for (f, n), g in G.items() if (p := place(g, wfin))]
        out["economies"][c] = {"n": len(have), "from": have[0], "to": have[-1], "lead_lag": ll, "position": pos, "rolling": roll,
                               "growth": {f + n: pts(g) for (f, n), g in G.items()}}
        print(f"  {c}: {len(have)} months, {have[0]} to {have[-1]}")
    return out


def main():
    if not KEY:
        print("COMTRADE_API_KEY is not set; keeping the old data/chip_monthly.json.")
        return
    t = date.today()
    months = [f"{y}{m:02d}" for y in range(START, t.year + 1) for m in range(1, 13) if (y, m) < (t.year, t.month)]
    res = analyse(fetch(months), months)
    good = [c for c, e in res["economies"].items() if e.get("lead_lag")]
    if len(good) < 2 or not res["world"]["growth"]["chips"]:
        sys.exit("Too little monthly data; keeping the old file.")
    out = {"updated": t.isoformat(), "lags": LAGS, "roll": ROLL, "world_reporters": list(WORLD), "world_min": MIN_WORLD, **res,
           "note": "Year-on-year log growth (%) of 3-month sums. Lead-lag: correlation of the first flow with the second k months later (k > 0: the first moves first). "
                   "resid = after removing the fitted response to the world chip cycle (HS 8542 exports of the reporters listed, leaving out the economy itself). "
                   "crit = 5% critical value allowing for autocorrelation. relvol = standard deviation relative to world exports of computers and phones over the same months. Derived results only."}
    json.dump(out, open(D + "chip_monthly.json", "w"), separators=(",", ":"))
    print("written; economies:", ", ".join(good))


if __name__ == "__main__":
    main()
