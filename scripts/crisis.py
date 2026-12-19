"""Crisis impact and vulnerability: what past crises cost, and where each economy stands now.

Writes data/crisis.json (read by the Crises tab) and data/crisis_bis.csv (cached BIS inputs).

Part 1, look back: for the Asian Financial Crisis (1997), the Global Financial Crisis (2008)
and COVID-19 (2020), for every economy:
  - output loss: cumulative gap between actual real GDP and its pre-crisis trend over the
    crisis year and the next three (Laeven and Valencia 2018 convention), in % of trend GDP.
    Trend = average log growth over the ten years to the year before the crisis, extended.
  - fall from the pre-crisis peak to the trough, and years until real GDP regains that peak.
  - path afterwards (Cerra and Saxena 2008): gap to the old trend five years on, and average
    growth in the ten years after (from the second year) against the ten years before.
  - scars: investment rate, TFP growth, pace of the shift out of farm jobs, industry's share
    of jobs, public debt, external debt and private credit, before against after.

Part 2, vulnerability now: standard early-warning indicators at their latest value, at the
eve of the GFC (2007) and at the eve of the AFC (1996), each with a watch and a high mark
taken from the literature where one exists. A vulnerability read-out, not a crisis forecast:
ASEAN has had one regional financial crisis, too few to estimate crisis odds.

Sources: data/series.csv (WDI, IMF WEO debt), data/growth_accounting.csv (PWT TFP) and
BIS (credit-to-GDP gaps, real effective exchange rates, real residential property prices).
"""
import csv, io, json, math, urllib.request
from datetime import date

import numpy as np
import pandas as pd

D = "data/"
UAS = ["Python-urllib/3.12", "Mozilla/5.0 (compatible; SEASC-dashboard-data-pipeline/1.0; +https://seasc.org)"]
ISO2 = {"BRN": "BN", "KHM": "KH", "IDN": "ID", "LAO": "LA", "MYS": "MY", "MMR": "MM", "PHL": "PH", "SGP": "SG", "THA": "TH", "TLS": "TL", "VNM": "VN"}
ISO3 = {v: k for k, v in ISO2.items()}
CRISES = [
    dict(id="afc", name="Asian Financial Crisis", T=1997),
    dict(id="gfc", name="Global Financial Crisis", T=2008),
    dict(id="covid", name="COVID-19", T=2020),
]
# Laeven and Valencia (2018) systemic banking crises in the region (none in 2008 or 2020)
LV_BANKING = {"afc": ["IDN", "MYS", "PHL", "THA", "VNM"], "gfc": [], "covid": []}
TREND_YEARS = 10
CRISIS_YEARS = {k["T"] + i for k in CRISES for i in (0, 1)}   # left out of later trend windows
EXCL = {"TLS"}          # oil output dominates GDP (as in the turning-points analysis)
LOSS_YEARS = 4          # T .. T+3
PATH_AT = 5             # gap to old trend at T+5
EVE = [1996, 2007]      # comparison years for the vulnerability table
MAX_AGE = 5             # latest values older than this are shown grey and not scored


def get(url, timeout=90):
    err = None
    for ua in UAS:
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": ua}), timeout=timeout).read()
        except Exception as e:
            err = e
    raise err


# ---------------------------------------------------------------- BIS inputs
def bis(flow, key, start="1980"):
    t = get(f"https://stats.bis.org/api/v2/data/dataflow/BIS/{flow}/1.0/{key}?format=csv&startPeriod={start}").decode("utf-8")
    return list(csv.DictReader(io.StringIO(t)))


def fetch_bis():
    """Annual BIS series for the ASEAN economies BIS covers. Cached: a failed fetch keeps old rows."""
    try:
        old = pd.read_csv(D + "crisis_bis.csv")
    except FileNotFoundError:
        old = pd.DataFrame(columns=["country", "indicator", "year", "value"])
    areas = "+".join(ISO2.values())
    out = {}

    def annual(rows, area_col, keep_last=False):
        recs = []
        for r in rows:
            c = ISO3.get(r[area_col])
            try:
                v = float(r["OBS_VALUE"])
            except (TypeError, ValueError):
                continue
            if c:
                recs.append((c, int(r["TIME_PERIOD"][:4]), r["TIME_PERIOD"], v))
        d = pd.DataFrame(recs, columns=["country", "year", "period", "value"]).sort_values("period")
        g = d.groupby(["country", "year"]).value
        return (g.last() if keep_last else g.mean()).reset_index()

    jobs = [
        # credit-to-GDP ratio (A) and gap (C), private non-financial sector, all lenders; latest quarter of each year
        ("BIS.CREDIT", "WS_CREDIT_GAP", f"Q.{areas}.P.A.A", "BORROWERS_CTY", True),
        ("BIS.CREDIT_GAP", "WS_CREDIT_GAP", f"Q.{areas}.P.A.C", "BORROWERS_CTY", True),
        # real broad effective exchange rate, annual average
        ("BIS.REER", "WS_EER", f"M.R.B.{areas}", "REF_AREA", False),
        # real residential property prices, index 2010=100, annual average
        ("BIS.RPP", "WS_SPP", f"Q.{areas}.R.628", "REF_AREA", False),
    ]
    for name, flow, key, col, last in jobs:
        try:
            a = annual(bis(flow, key), col, last)
            a["indicator"] = name
            out[name] = a
            print(f"  {name}: {len(a)} rows, {a.country.nunique()} economies")
        except Exception as e:
            print(f"  BIS {name} failed: {e}; keeping cached rows")
    new = pd.concat(list(out.values())) if out else pd.DataFrame(columns=old.columns)
    keep = old[~old.indicator.isin(out.keys())]
    res = pd.concat([keep, new[["country", "indicator", "year", "value"]]]).sort_values(["indicator", "country", "year"])
    res["value"] = res.value.round(3)
    res.to_csv(D + "crisis_bis.csv", index=False)
    return res


# ---------------------------------------------------------------- data
def load():
    s = pd.read_csv(D + "series.csv")
    try:
        s = pd.concat([s, pd.read_csv(D + "imf_series.csv")])
    except FileNotFoundError:
        pass
    ga = pd.read_csv(D + "growth_accounting.csv")[["country", "year", "tfp"]].rename(columns={"tfp": "value"})
    ga["indicator"] = "GA.TFP"
    s = pd.concat([s, ga, fetch_bis()]).dropna(subset=["value"]).drop_duplicates(["country", "indicator", "year"], keep="last")
    s["value"] = pd.to_numeric(s.value, errors="coerce"); s["year"] = s.year.astype(int)
    return s.pivot_table(index=["country", "year"], columns="indicator", values="value")


def ser(W, c, col):
    if col not in W.columns or c not in W.index.get_level_values(0):
        return pd.Series(dtype=float)
    x = W.loc[c][col].dropna().astype(float)
    x.index = x.index.astype(int)
    return x


def r(x, n=1):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(float(x), n)


def avg(x, a, b, need):
    v = x[(x.index >= a) & (x.index <= b)]
    return float(v.mean()) if len(v) >= need else None


def at(x, y, back=1):
    """Value in year y, or up to `back` years earlier."""
    for k in range(back + 1):
        if y - k in x.index:
            return float(x[y - k])
    return None


def debt(W, c):
    """IMF WEO general government gross debt; WDI central government debt fills earlier years."""
    a, b = ser(W, c, "IMF.GGXWDG_NGDP"), ser(W, c, "GC.DOD.TOTL.GD.ZS")
    return a.combine_first(b) if len(a) else b, ("IMF" if len(a) else "WDI")


def credit(W, c):
    """BIS credit to the private non-financial sector where available (long, consistent), else WDI bank credit."""
    a = ser(W, c, "BIS.CREDIT")
    return (a, "BIS") if len(a) >= 15 else (ser(W, c, "FS.AST.PRVT.GD.ZS"), "WDI")


# ---------------------------------------------------------------- part 1: look back
def one_crisis(W, c, k, last):
    g = ser(W, c, "NY.GDP.MKTP.KD.ZG")
    T = k["T"]; base = T - 1
    win = [y for y in range(base - TREND_YEARS + 1, base + 1) if y in g.index and y not in CRISIS_YEARS]
    if base not in g.index or len(win) < 7:
        return None
    lg = np.log1p(g / 100)
    cum = lg.cumsum()
    lvl = 100 * np.exp(cum - cum[base])                      # real GDP index, year before crisis = 100
    tg = float(lg[win].mean())
    trend = lambda y: 100 * math.exp(tg * (y - base))
    out = dict(trend_g=r(100 * (math.exp(tg) - 1)))
    # output loss T..T+3
    yl = [y for y in range(T, T + LOSS_YEARS) if y in lvl.index]
    out["loss"] = r(sum((trend(y) - lvl[y]) / trend(y) * 100 for y in yl)) if len(yl) == LOSS_YEARS else None
    # peak, trough, recovery
    pre = lvl[(lvl.index >= base) & (lvl.index <= T + 1)]
    pk_y = None; fall = 0.0; tr_y = None
    for y0 in pre.index:
        after = lvl[(lvl.index > y0) & (lvl.index <= T + 3)]
        if len(after) and (after.min() / lvl[y0] - 1) * 100 < fall:
            fall = (after.min() / lvl[y0] - 1) * 100; pk_y = int(y0); tr_y = int(after.idxmin())
    if pk_y is None:
        out.update(fall=0.0, peak=None, trough=None, recover=None, recovered=None)
    else:
        rec = [y for y in lvl.index if y > tr_y and lvl[y] >= lvl[pk_y]]
        out.update(fall=r(fall), peak=pk_y, trough=tr_y,
                   recover=(rec[0] - pk_y) if rec else None, recovered=bool(rec),
                   not_yet=(last - pk_y) if not rec else None)
    lowest = g[(g.index >= T) & (g.index <= T + 2)]
    out["low_g"] = r(lowest.min()); out["low_y"] = int(lowest.idxmin()) if len(lowest) else None
    # path afterwards
    y5 = min(T + PATH_AT, last)
    out["gap5_year"] = y5
    out["gap5"] = r((lvl[y5] / trend(y5) - 1) * 100) if y5 in lvl.index and y5 >= T + 3 else None
    out["gap_now"] = r((lvl[last] / trend(last) - 1) * 100) if last in lvl.index else None
    out["g_before"] = r(float(g[win].mean()))
    out["trend_window"] = [win[0], win[-1], len(win)]
    out["g_after"] = r(avg(g, T + 2, T + 11, 3))
    out["after_years"] = [T + 2, min(T + 11, last)]
    gap5, gb, ga_ = out["gap5"], out["g_before"], out["g_after"]
    if gap5 is None or gb is None or ga_ is None:
        out["path"] = None
    elif gap5 >= -2:
        out["path"] = "back"
    elif ga_ >= gb - 1:
        out["path"] = "level"
    else:
        out["path"] = "growth"
    # chart: actual from base-10, trend from base
    out["chart"] = [[int(y), r(lvl[y], 2), r(trend(y), 2) if y >= base else None]
                    for y in lvl.index if base - TREND_YEARS <= y <= min(T + 12, last)]
    # scars: 5 years before (base-4..base) against 5 years after (T+2..T+6)
    b0, b1, a0, a1 = base - 4, base, T + 2, T + 6
    sc = {}
    inv = ser(W, c, "NE.GDI.TOTL.ZS")
    sc["inv"] = [r(avg(inv, b0, b1, 3)), r(avg(inv, a0, a1, 2))]
    tfp = ser(W, c, "GA.TFP")
    sc["tfp"] = [r(avg(tfp, b0, b1, 3)), r(avg(tfp, a0, a1, 2))]
    agr = ser(W, c, "SL.AGR.EMPL.ZS")
    pace = lambda a, b: r((at(agr, a, 0) - at(agr, b, 0)) / (b - a)) if at(agr, a, 0) is not None and at(agr, b, 0) is not None else None
    sc["agr_shift"] = [pace(max(b0, 1991), b1), pace(T + 1, min(a1, last))]   # pp of jobs leaving farming per year
    ind = ser(W, c, "SL.IND.EMPL.ZS")
    sc["ind_emp"] = [r(at(ind, base, 0)), r(at(ind, min(T + PATH_AT, last), 0))]
    dd, dsrc = debt(W, c)
    sc["debt"] = [r(at(dd, base, 0)), r(at(dd, T + 3, 0))]; sc["debt_src"] = dsrc
    xd = ser(W, c, "DT.DOD.DECT.GN.ZS")
    sc["extdebt"] = [r(at(xd, base, 0)), r(at(xd, T + 3, 0))]
    cr, csrc = credit(W, c)
    sc["credit"] = [r(at(cr, base, 0)), r(at(cr, min(T + PATH_AT, last), 0))]; sc["credit_src"] = csrc
    out["scars"] = sc
    out["lv_banking"] = c in LV_BANKING[k["id"]]
    return out


# ---------------------------------------------------------------- part 2: vulnerability
def hp_onesided(x, lam=1600.0, min_obs=10):
    """One-sided (real-time) HP trend: the trend at t uses data up to t only."""
    x = x.dropna(); out = {}
    v = x.values; idx = list(x.index)
    for i in range(min_obs - 1, len(v)):
        y = v[: i + 1]; n = len(y)
        K = np.zeros((n - 2, n))
        for j in range(n - 2):
            K[j, j:j + 3] = [1, -2, 1]
        tr = np.linalg.solve(np.eye(n) + lam * K.T @ K, y)
        out[idx[i]] = y[-1] - tr[-1]
    return pd.Series(out)


# id, label, unit, direction (+1 higher is riskier), watch, high, basis, turning-points state key
MEASURES = [
    ("credit_gap", "Credit-to-GDP gap", "pp", 1, 2, 10, "Basel III countercyclical buffer guide: buffer starts at a gap of 2 and is full at 10 (BCBS 2010)", "credit_boom"),
    ("credit_boom", "Credit boom: 3-year rise in credit/GDP", "pp", 1, None, None, "Above the 75th (watch) and 90th (high) percentile of ASEAN history since 1980 (same measure as the turning-points tests)", "credit_boom"),
    ("stdebt_res", "Short-term external debt / reserves", "%", 1, 60, 100, "Greenspan–Guidotti rule: reserves should cover short-term external debt (high above 100%)", "stdebt_res"),
    ("reserves", "Reserves, months of imports", "months", -1, 4, 3, "IMF rule of thumb of 3 months of imports (high below 3, watch below 4)", "reserves_low"),
    ("ca", "Current account balance", "% GDP", -1, -3, -5, "Deficits above 5% of GDP often precede reversals (Milesi-Ferretti and Razin 1996; Freund 2005)", "ca_deficit"),
    ("extdebt", "External debt", "% GNI", 1, 40, 60, "Reinhart and Rogoff (2010): emerging-market growth weakens once external debt passes 60% of GDP; debt intolerance often starts near 40% (Reinhart, Rogoff and Savastano 2003)", "extdebt"),
    ("gdebt", "General government debt", "% GDP", 1, 50, 70, "IMF debt-sustainability benchmark of 70% of GDP for emerging markets (high), 50% watch. Singapore shown, not scored (debt backed by assets)", "gdebt"),
    ("npl", "Bank non-performing loans", "% of loans", 1, 5, 10, "SEASC rule of thumb: there is no agreed early-warning cut-off; 5% and 10% mark clearly elevated levels", None),
    ("reer", "Real exchange rate vs 10-year average", "%", 1, 10, 20, "Real overvaluation is among the best leading indicators of currency crises (Kaminsky, Lizondo and Reinhart 1998); SEASC marks at 10% and 20% above the 10-year average", None),
    ("house", "Real house prices, 3-year change", "%", 1, None, None, "Above the 75th (watch) and 90th (high) percentile of the BIS series for these economies since 1990", None),
    ("inflation", "Consumer price inflation", "%", 1, 5, 10, "SEASC rule of thumb for macro stress, not a crisis signal on its own", "inflation"),
    ("bank_cap", "Bank capital to assets", "%", -1, None, None, "Shown, not scored: an unweighted ratio, not the risk-weighted capital adequacy ratio that supervisors use", None),
]


def measure_series(W, countries):
    M = {}
    for c in countries:
        d = {}
        cg = ser(W, c, "BIS.CREDIT_GAP")
        if len(cg):
            d["credit_gap"] = (cg, "BIS")
        else:
            cr = ser(W, c, "FS.AST.PRVT.GD.ZS")
            if len(cr) >= 12:
                d["credit_gap"] = (hp_onesided(cr), "SEASC")
        cr, src = credit(W, c)
        d["credit_boom"] = ((cr - cr.shift(3)).where(cr.index.to_series().diff(3).eq(3)).dropna() if len(cr) else cr, src)
        d["stdebt_res"] = (ser(W, c, "DT.DOD.DSTC.IR.ZS"), "WDI")
        d["reserves"] = (ser(W, c, "FI.RES.TOTL.MO"), "WDI")
        d["ca"] = (ser(W, c, "BN.CAB.XOKA.GD.ZS"), "WDI")
        d["extdebt"] = (ser(W, c, "DT.DOD.DECT.GN.ZS"), "WDI")
        dd, dsrc = debt(W, c)
        d["gdebt"] = (dd, dsrc)
        d["npl"] = (ser(W, c, "FB.AST.NPER.ZS"), "WDI")
        re = ser(W, c, "BIS.REER")
        if len(re):
            d["reer"] = (((re / re.rolling(10, min_periods=8).mean().shift(1)) - 1).dropna() * 100, "BIS")
        hp = ser(W, c, "BIS.RPP")
        if len(hp):
            d["house"] = (((hp / hp.shift(3)) - 1).where(hp.index.to_series().diff(3).eq(3)).dropna() * 100, "BIS")
        d["inflation"] = (ser(W, c, "FP.CPI.TOTL.ZG"), "WDI")
        d["bank_cap"] = (ser(W, c, "FB.BNK.CAPA.ZS"), "WDI")
        M[c] = {k: v for k, v in d.items() if len(v[0])}
    return M


def vulnerability(W, countries, last):
    M = measure_series(W, countries)
    meas = []
    for mid, label, unit, sign, watch, high, basis, state in MEASURES:
        if watch is None and mid != "bank_cap":          # percentile-based marks from pooled history
            pool = pd.concat([M[c][mid][0] for c in countries if mid in M[c]])
            pool = pool[pool.index >= (1990 if mid == "house" else 1980)]
            watch, high = (round(float(np.percentile(pool, 75)), 1), round(float(np.percentile(pool, 90)), 1)) if len(pool) >= 30 else (None, None)
        meas.append(dict(id=mid, label=label, unit=unit, dir=sign, watch=watch, high=high, basis=basis, state=state,
                         scored=mid != "bank_cap"))
    vals = {}
    for c in countries:
        vc = {}
        for m in meas:
            if m["id"] not in M[c]:
                continue
            x, src = M[c][m["id"]]
            ly = int(x.index.max())
            e = {"latest": [r(x[ly]), ly], "src": src}
            for y in EVE:
                v = at(x, y, 0)
                if v is not None:
                    e[str(y)] = r(v)
            e["hist"] = [[int(y), r(v)] for y, v in x.items() if y >= 1990]
            vc[m["id"]] = e
        vals[c] = vc
    return dict(measures=meas, values=vals, eve=EVE, max_age=MAX_AGE, last_year=last)


def main():
    W = load()
    countries = sorted(ISO2)
    g = W["NY.GDP.MKTP.KD.ZG"].dropna()
    last = int(g.reset_index().year.max())
    back = {}
    for k in CRISES:
        back[k["id"]] = {c: one_crisis(W, c, k, last) for c in countries if c not in EXCL}
        back[k["id"]] = {c: v for c, v in back[k["id"]].items() if v}
    out = dict(
        generated=date.today().isoformat(),
        note="Look back at past crises and a vulnerability read-out from early-warning indicators. Vulnerability, not a crisis forecast.",
        last_year=last,
        crises=[dict(k, lv_banking=LV_BANKING[k["id"]]) for k in CRISES],
        settings=dict(trend_years=TREND_YEARS, loss_years=LOSS_YEARS, path_at=PATH_AT),
        back=back,
        vuln=vulnerability(W, countries, last),
        sources=["World Bank WDI", "IMF World Economic Outlook (government debt)", "Penn World Table 11.0 (TFP)",
                 "BIS credit-to-GDP gaps, effective exchange rates and residential property prices",
                 "Laeven and Valencia (2018) systemic banking crises database"],
    )
    with open(D + "crisis.json", "w") as f:
        json.dump(out, f, separators=(",", ":"))
    for k in CRISES:
        print(k["id"], {c: (v["loss"], v["path"], v.get("recover")) for c, v in back[k["id"]].items()})


if __name__ == "__main__":
    main()
