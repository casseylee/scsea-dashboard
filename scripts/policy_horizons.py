"""Policy horizons: is policy effort tilted to the short term or the long term? (Policy horizons tab)

Builds data/policy_horizons.json and data/policy_horizons_panel.csv from public sources:

  IMF Global Policy Tracker (IMF.SPR,GPT)      measures taken in response to the 2026 Middle East war, coded by
                                               the IMF as temporary / one-off / permanent and targeted / untargeted.
                                               The public API gives counts by region x income group, not by country.
  IMF Investment and Capital Stock Dataset     general government gross fixed capital formation, % of GDP (to 2019),
  (IMF.FAD,ICSD)                               every economy.
  IMF Structural Reform Database (IMF.RES,SRD) liberalisation indices 1973-2014 (Alesina et al. 2024), six SEA economies.
  IMF WEO (IMF.RES,WEO)                        general government primary balance and expenditure, % of GDP.
  IMF Fossil Fuel Subsidies (IMF.STA,FFS)      explicit subsidies, % of GDP (estimates to 2022).
  World Bank WDI via Data360                   education spending, R&D, government health spending, subsidies and
                                               transfers, central government expense, GDP per head; every economy.
  data/policy_measures.csv                    hand-coded measures for past shocks (AFC, GFC, COVID-19, 2022 energy),
                                               IMF tracker scheme plus SEASC codes, one source per row (AI-assisted drafts).
  data/series.csv, breaks.json, diagnostics.json   already on the site.

Analyses
  1. Short-term mix in the 2026 shock (tracker counts).
  2. Long-term effort by economy and a fiscal horizon ratio:
       (public investment + education spending) / subsidies and other transfers, all % of GDP.
  3. Does a longer horizon go with faster growth later? World panel of five-year windows: growth of GDP per head in
     the next five years on the log horizon ratio in the current five, with period effects and initial income
     (and, in a second model, country effects). Standard errors clustered by economy. Association, not cause.
  4. Election cycles: change in fiscal variables in election years and the year before, two-way fixed effects,
     competitive and non-competitive elections separately (election calendar compiled below).
  5. Alignment with the binding constraint (Growth diagnostics): long-term effort on the lever that matches each
     economy's leading constraint, against what economies at the same income spend, now and ten years earlier.
  6. Do structural breaks follow reforms? Reform episodes from the IMF SRD against break years in related indicators.
Standard library only.
"""
import csv, io, json, math, os, re, sys, time, urllib.request
from datetime import date

sys.path.insert(0, os.path.dirname(__file__))
from diagnostics import d360  # noqa: E402  (Data360 fetch for every economy)

ROOT = os.path.join(os.path.dirname(__file__), "..")
D = lambda f: os.path.join(ROOT, "data", f)
SEA = ["BRN", "KHM", "IDN", "LAO", "MYS", "MMR", "PHL", "SGP", "THA", "TLS", "VNM"]
IMF = "https://api.imf.org/external/sdmx/2.1/"
HDR = {"User-Agent": "SEASC-dashboard-data-pipeline/1.0 (+https://seasc.org)",
       "Accept": "application/vnd.sdmx.data+csv;version=1.0.0"}
LAST_ACTUAL = 2025          # WEO values after this are projections

# ---------------------------------------------------------------------------------------------------------
# Election calendar: national legislative and presidential elections, compiled by the SEASC team from
# election-commission records and IFES ElectionGuide (AI-assisted, reviewed). (year, month, kind, competitive)
# competitive = multiparty contest whose result could change the government. Single-party (Vietnam, Laos),
# hegemonic (Cambodia from 1998; Indonesia before 1999) and military-run (Myanmar 2010, 2025-26) contests are
# coded non-competitive. Brunei holds no national elections.
ELECTIONS = {
    "IDN": [(1992, 6, "Legislative", 0), (1997, 5, "Legislative", 0), (1999, 6, "Legislative", 1),
            (2004, 4, "Legislative and presidential", 1), (2009, 4, "Legislative and presidential", 1),
            (2014, 4, "Legislative and presidential", 1), (2019, 4, "General", 1), (2024, 2, "General", 1)],
    "PHL": [(1992, 5, "General", 1), (1995, 5, "Midterm", 1), (1998, 5, "General", 1), (2001, 5, "Midterm", 1),
            (2004, 5, "General", 1), (2007, 5, "Midterm", 1), (2010, 5, "General", 1), (2013, 5, "Midterm", 1),
            (2016, 5, "General", 1), (2019, 5, "Midterm", 1), (2022, 5, "General", 1), (2025, 5, "Midterm", 1)],
    "MYS": [(1990, 10, "General", 1), (1995, 4, "General", 1), (1999, 11, "General", 1), (2004, 3, "General", 1),
            (2008, 3, "General", 1), (2013, 5, "General", 1), (2018, 5, "General", 1), (2022, 11, "General", 1)],
    "THA": [(1992, 3, "General", 1), (1992, 9, "General", 1), (1995, 7, "General", 1), (1996, 11, "General", 1),
            (2001, 1, "General", 1), (2005, 2, "General", 1), (2006, 4, "General (annulled)", 1),
            (2007, 12, "General", 1), (2011, 7, "General", 1), (2014, 2, "General (annulled)", 1),
            (2019, 3, "General", 1), (2023, 5, "General", 1), (2026, 2, "General", 1)],
    "SGP": [(1991, 8, "General", 1), (1997, 1, "General", 1), (2001, 11, "General", 1), (2006, 5, "General", 1),
            (2011, 5, "General", 1), (2015, 9, "General", 1), (2020, 7, "General", 1), (2025, 5, "General", 1)],
    "TLS": [(2001, 8, "Constituent assembly", 1), (2002, 4, "Presidential", 1), (2007, 4, "Presidential and parliamentary", 1),
            (2012, 3, "Presidential and parliamentary", 1), (2017, 3, "Presidential and parliamentary", 1),
            (2018, 5, "Parliamentary (early)", 1), (2022, 3, "Presidential", 1), (2023, 5, "Parliamentary", 1)],
    "KHM": [(1993, 5, "Constituent assembly", 1), (1998, 7, "General", 0), (2003, 7, "General", 0), (2008, 7, "General", 0),
            (2013, 7, "General", 0), (2018, 7, "General", 0), (2023, 7, "General", 0)],
    "MMR": [(1990, 5, "General (result not honoured)", 0), (2010, 11, "General", 0), (2015, 11, "General", 1),
            (2020, 11, "General (annulled by 2021 coup)", 1), (2025, 12, "General (military-run, phased to Jan 2026)", 0)],
    "VNM": [(1992, 7, "National Assembly", 0), (1997, 7, "National Assembly", 0), (2002, 5, "National Assembly", 0),
            (2007, 5, "National Assembly", 0), (2011, 5, "National Assembly", 0), (2016, 5, "National Assembly", 0),
            (2021, 5, "National Assembly", 0), (2026, 3, "National Assembly", 0)],
    "LAO": [(1992, 12, "National Assembly", 0), (1997, 12, "National Assembly", 0), (2002, 2, "National Assembly", 0),
            (2006, 4, "National Assembly", 0), (2011, 4, "National Assembly", 0), (2016, 3, "National Assembly", 0),
            (2021, 2, "National Assembly", 0), (2026, 2, "National Assembly", 0)],
}

# Tracker sub-codes grouped by horizon (SEASC coding on top of the IMF taxonomy; the IMF's own
# temporary/permanent tag is shown separately).
GPT_HORIZON = {
    "relief": ("Short-term relief", ["SFI", "STI", "SOI", "THI", "FEC", "FTC", "ETC", "TTC", "FOETC", "BTC", "FPC", "CIOP",
                                     "RSR", "FRS", "PEC", "RWR", "WHR", "RFS", "EBF", "EBO", "ETF", "NCG", "NBD", "LF", "RF"]),
    "stab": ("Macro stabilisation", ["PRC", "PRH", "PRI", "RRR", "PFC", "SFC", "CSA", "CFM"]),
    "adjust": ("Price adjustment and fiscal repair", ["DPEP", "AFPI", "AOPI", "WTI", "BTR", "OFS"]),
    "build": ("Building for the long term", ["GTS", "GTC", "BSR"]),
}

# Growth-diagnostics branch -> long-term policy lever(s) on this tab
LEVERS = {
    "hc": [("edu", "Education spending"), ("rd", "R&D spending")],
    "inf": [("pubinv", "Public investment")],
    "cd": [("rd", "R&D spending")],
    "mac": [("pb", "Primary balance")],
    "fin": [("srd_domfin", "Financial-sector reform (IMF SRD index)")],
    "app": [], "ext": [], "dem": [("edu", "Education spending")],
}

# SRD areas and the site indicators whose breaks could reflect each reform
SRD_AREAS = {
    "DOMFIN_OVL_NUM": ("Domestic finance", ["FS.AST.PRVT.GD.ZS", "NY.GDP.MKTP.KD.ZG", "NE.GDI.TOTL.ZS"]),
    "EXTFIN_OVL_NUM": ("Capital account", ["BX.KLT.DINV.WD.GD.ZS", "NE.GDI.TOTL.ZS", "BN.CAB.XOKA.GD.ZS"]),
    "TRADE_OVL_NUM": ("Trade", ["NE.TRD.GNFS.ZS", "NE.EXP.GNFS.ZS", "NV.IND.MANF.ZS", "TX.VAL.TECH.MF.ZS"]),
    "PRDM_OVL_NUM": ("Product markets (electricity, telecoms)", ["IT.CEL.SETS.P2", "NV.SRV.TOTL.ZS", "SL.SRV.EMPL.ZS"]),
    "LABOR_OVL_NUM": ("Labour market", ["SL.TLF.CACT.ZS", "SL.IND.EMPL.ZS", "SL.GDP.PCAP.EM.KD"]),
}
# WDI education spending for Indonesia falls from 3.6% to 1.2% of GDP in 2016, a coverage change (transfers to
# regional governments no longer counted), not a policy shift; later values are dropped.
SERIES_BREAKS = {("IDN", "edu"): 2016}
REFORM_STEP = 0.10     # rise in an SRD area index (0-1 scale) within one year that counts as a reform episode
BREAK_WINDOW = (0, 3)  # a break counts as following a reform if it falls 0-3 years after it


def testable(first, last, n, y, lo=0, hi=3):
    """True if a Bai-Perron break could be dated in every year y+lo..y+hi of a series (scripts/breaks.py trims
    max(5, ceil(0.15 n)) years from each end). Without this, indicators that start late add break chances
    only in later years, and raw break counts rise with coverage rather than instability."""
    h = max(5, math.ceil(0.15 * n))
    return first + h <= y + lo and y + hi <= last - h + 1


def get(url, tries=4):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HDR), timeout=240) as r:
                return r.read().decode("utf-8")
        except Exception as exc:  # noqa: BLE001
            print(f"  retry {k + 1} {url[:100]}: {exc}", file=sys.stderr)
            time.sleep(6 * (k + 1))
    return None


def imf(path):
    t = get(IMF + "data/" + path)
    if t is None:
        raise RuntimeError("IMF fetch failed: " + path)
    return list(csv.DictReader(io.StringIO(t)))


def num(v):
    try:
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def r_(v, d=3):
    return None if v is None or not math.isfinite(v) else round(v, d)


def mean(a):
    a = [x for x in a if x is not None]
    return sum(a) / len(a) if a else None


# ---------------------------------------------------------------- small linear algebra (OLS, clustered SEs)
def inv(M):
    n = len(M)
    A = [row[:] + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(M)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(A[r][c]))
        if abs(A[p][c]) < 1e-12:
            raise ValueError("singular matrix")
        A[c], A[p] = A[p], A[c]
        pv = A[c][c]
        A[c] = [x / pv for x in A[c]]
        for r in range(n):
            if r != c and A[r][c]:
                f = A[r][c]
                A[r] = [x - f * y for x, y in zip(A[r], A[c])]
    return [row[n:] for row in A]


def demean(rows, keys, cols, iters=60):
    """Remove fixed effects for each grouping key in `keys` (alternating projections)."""
    out = [dict(r) for r in rows]
    for _ in range(iters if len(keys) > 1 else 1):
        for k in keys:
            g = {}
            for r in out:
                g.setdefault(r[k], []).append(r)
            for grp in g.values():
                for c in cols:
                    m = sum(r[c] for r in grp) / len(grp)
                    for r in grp:
                        r[c] -= m
    return out


def ols(rows, y, xs, fe=(), cluster=None, dummies=()):
    """OLS of y on xs, absorbing fixed effects in `fe` (by demeaning) and adding dummy columns for `dummies`.
    Returns coefficients for xs with cluster-robust (CR1) standard errors."""
    rows = [r for r in rows if all(r.get(c) is not None for c in [y] + list(xs))]
    if len(rows) < len(xs) + 5:
        return None
    dcols = []
    for d in dummies:
        levels = sorted({r[d] for r in rows})[1:]
        for lv in levels:
            nm = f"{d}={lv}"
            dcols.append(nm)
            for r in rows:
                r[nm] = 1.0 if r[d] == lv else 0.0
    cols = list(xs) + dcols
    data = demean(rows, list(fe), [y] + cols) if fe else [dict(r) for r in rows]
    if not fe:
        cols = cols + ["_c"]
        for r in data:
            r["_c"] = 1.0
    X = [[r[c] for c in cols] for r in data]
    Y = [r[y] for r in data]
    k, n = len(cols), len(X)
    XtX = [[sum(X[i][a] * X[i][b] for i in range(n)) for b in range(k)] for a in range(k)]
    XtY = [sum(X[i][a] * Y[i] for i in range(n)) for a in range(k)]
    try:
        B = inv(XtX)
    except ValueError:
        return None
    beta = [sum(B[a][b] * XtY[b] for b in range(k)) for a in range(k)]
    e = [Y[i] - sum(X[i][a] * beta[a] for a in range(k)) for i in range(n)]
    nfe = sum(len({r[f] for r in rows}) for f in fe)
    groups = {}
    for i, r in enumerate(rows):
        groups.setdefault(r[cluster] if cluster else i, []).append(i)
    G = len(groups)
    meat = [[0.0] * k for _ in range(k)]
    for idx in groups.values():
        s = [sum(X[i][a] * e[i] for i in idx) for a in range(k)]
        for a in range(k):
            for b in range(k):
                meat[a][b] += s[a] * s[b]
    adj = (G / max(1, G - 1)) * ((n - 1) / max(1, n - k - nfe))
    V = [[adj * sum(B[a][c] * sum(meat[c][d] * B[d][b] for d in range(k)) for c in range(k)) for b in range(k)] for a in range(k)]
    out = {}
    for j, c in enumerate(xs):
        se = math.sqrt(max(V[j][j], 0))
        out[c] = {"b": r_(beta[j], 4), "se": r_(se, 4), "t": r_(beta[j] / se if se else None, 2)}
    ybar = sum(Y) / n
    sst = sum((v - ybar) ** 2 for v in Y)
    out["_n"], out["_groups"] = n, G
    out["_r2_within" if fe else "_r2"] = r_(1 - sum(v * v for v in e) / sst if sst else None, 3)
    return out


# ---------------------------------------------------------------- 1. IMF Global Policy Tracker
def codelists(xml):
    out = {}
    for m in re.finditer(r'<str:Codelist [^>]*id="([^"]+)".*?</str:Codelist>', xml, re.S):
        codes = {}
        for c in re.finditer(r'<str:Code [^>]*id="([^"]+)"[^>]*>(.*?)</str:Code>', m.group(0), re.S):
            nm = re.search(r'<com:Name xml:lang="en">([^<]+)', c.group(2))
            par = re.search(r'<str:Parent>\s*<Ref id="([^"]+)"', c.group(2))
            codes[c.group(1)] = {"name": nm.group(1) if nm else c.group(1), "parent": par.group(1) if par else None}
        out[m.group(1)] = codes
    return out


def tracker():
    xml = get(IMF + "dataflow/IMF.SPR/GPT/latest?references=all&detail=referencepartial")
    rows = imf("IMF.SPR,GPT/all?detail=dataonly")
    cl = codelists(xml or "")
    ind, reg = cl.get("CL_GPT_INDICATOR", {}), cl.get("CL_GPT_COUNTRY", {})
    inc = cl.get("CL_GPT_INCOME_GROUP", {})
    sub_h = {c: h for h, (_, cs) in GPT_HORIZON.items() for c in cs}
    regions = {}
    for r in rows:
        v = num(r["OBS_VALUE"])
        if not v:
            continue
        code, rg = r["INDICATOR"], r["COUNTRY"]
        top = ind.get(code, {}).get("parent") is None
        R = regions.setdefault(rg, {"name": reg.get(rg, {}).get("name", rg), "total": 0, "duration": {}, "target": {},
                                    "category": {}, "horizon": {}, "sub": {}, "months": {}, "income": {}})
        if top:
            R["total"] += v
            R["duration"][r["DURATION"]] = R["duration"].get(r["DURATION"], 0) + v
            R["target"][r["TARGET"]] = R["target"].get(r["TARGET"], 0) + v
            R["category"][code] = R["category"].get(code, 0) + v
            m = r["TIME_PERIOD"].replace("-M", "-")
            R["months"].setdefault(m, {}).setdefault(r["DURATION"], 0)
            R["months"][m][r["DURATION"]] += v
            ig = inc.get(r["INCOME_GROUP"], {}).get("name", r["INCOME_GROUP"])
            R["income"].setdefault(ig, {}).setdefault(r["DURATION"], 0)
            R["income"][ig][r["DURATION"]] += v
        else:
            h = sub_h.get(code, "other")
            R["horizon"][h] = R["horizon"].get(h, 0) + v
            S = R["sub"].setdefault(code, {"name": ind.get(code, {}).get("name", code), "parent": ind[code]["parent"] if code in ind else None,
                                           "horizon": h, "n": 0, "duration": {}})
            S["n"] += v
            S["duration"][r["DURATION"]] = S["duration"].get(r["DURATION"], 0) + v
    for R in regions.values():
        R["sub"] = sorted(R["sub"].items(), key=lambda kv: -kv[1]["n"])
        R["sub"] = [{"code": k, **v} for k, v in R["sub"] if not v["name"].startswith("Communication")]
        R["months"] = dict(sorted(R["months"].items()))
    cat_names = {c: v["name"] for c, v in ind.items() if v["parent"] is None}
    dur = cl.get("CL_GPT_DURATION", {})
    tgt = cl.get("CL_GPT_TARGET", {})
    last = max((r["TIME_PERIOD"] for r in rows if r["TIME_PERIOD"]), default="")
    print("tracker regions:", {k: v["total"] for k, v in regions.items()})
    return {"regions": regions, "categories": cat_names, "duration_names": {k: v["name"] for k, v in dur.items()},
            "target_names": {k: v["name"] for k, v in tgt.items()}, "last_month": last.replace("-M", "-"),
            "horizon_groups": {k: v[0] for k, v in GPT_HORIZON.items()}}


# ---------------------------------------------------------------- 2. panel of long- and short-term effort
def world_panel():
    P = {}

    def put(src, key):
        for (a, y), v in src.items():
            P.setdefault((a, y), {})[key] = v

    rows = imf("IMF.FAD,ICSD/.P51G_S13_Q_POGDP_PT.A?detail=dataonly")
    put({(r["COUNTRY"], int(r["TIME_PERIOD"][:4])): num(r["OBS_VALUE"]) for r in rows if num(r["OBS_VALUE"]) is not None}, "pubinv")
    print("ICSD economies:", len({r["COUNTRY"] for r in rows}))
    for code, key in [("SE.XPD.TOTL.GD.ZS", "edu"), ("GC.XPN.TRFT.ZS", "trft_exp"), ("GC.XPN.TOTL.GD.ZS", "expense"),
                      ("NY.GDP.PCAP.KD", "gdppc"), ("GB.XPD.RSDV.GD.ZS", "rd"), ("SH.XPD.GHED.GD.ZS", "health")]:
        src = d360("WB_WDI", "WB_WDI_" + code.replace(".", "_"), 1970)
        print(f"WDI {code}: {len(src)} obs, {len({k[0] for k in src})} economies")
        put(src, key)
    # Known series breaks: values from the break year on are not comparable with earlier years or other economies
    for (a, key), y0 in SERIES_BREAKS.items():
        for (aa, y), p in P.items():
            if aa == a and y >= y0 and key in p:
                del p[key]
    for p in P.values():
        if p.get("trft_exp") is not None and p.get("expense") is not None:
            p["trft"] = p["trft_exp"] * p["expense"] / 100
    return P


def sea_extra(P):
    w = imf("IMF.RES,WEO/" + "+".join(SEA) + ".GGXONLB_NGDP+GGX_NGDP.A?detail=dataonly")
    for r in w:
        y, v = int(r["TIME_PERIOD"][:4]), num(r["OBS_VALUE"])
        if v is None or y > LAST_ACTUAL:
            continue
        P.setdefault((r["COUNTRY"], y), {})["pb" if r["INDICATOR"] == "GGXONLB_NGDP" else "ggx"] = v
    f = imf("IMF.STA,FFS/" + "+".join(SEA) + ".EX.ALL.POGDP_PT.A?detail=dataonly")
    for r in f:
        y, v = int(r["TIME_PERIOD"][:4]), num(r["OBS_VALUE"])
        if v is not None and y <= 2022:
            P.setdefault((r["COUNTRY"], y), {})["ffs"] = v
    print("WEO rows:", len(w), "FFS rows:", len(f))


def ratio(p, need_all=True):
    lt = [p.get("pubinv"), p.get("edu")]
    if p.get("trft") in (None, 0) or (need_all and None in lt):
        return None
    return sum(x for x in lt if x is not None) / p["trft"]


# ---------------------------------------------------------------- 3. horizon and later growth (world panel)
def growth_test(P):
    econ = {a for a, _ in P}
    windows = [(y, y + 4) for y in range(1980, 2016, 5)]   # policy windows 1980-84 ... 2015-19
    obs = []
    for a in econ:
        for (y0, y1) in windows:
            yrs = range(y0, y1 + 1)
            def avg(k, need=3):
                v = [P.get((a, y), {}).get(k) for y in yrs]
                v = [x for x in v if x is not None]
                return sum(v) / len(v) if len(v) >= need else None
            pi, ed, tr = avg("pubinv"), avg("edu"), avg("trft")
            g0, g1 = P.get((a, y1), {}).get("gdppc"), P.get((a, y1 + 5), {}).get("gdppc")
            g2 = P.get((a, y1 + 10), {}).get("gdppc")
            if None in (pi, ed, tr, g0, g1) or tr <= 0.2 or g0 <= 0:
                continue
            obs.append({"iso": a, "period": f"{y0}-{y1}", "lr": math.log((pi + ed) / tr), "ratio": (pi + ed) / tr,
                        "pubinv": pi, "edu": ed, "trft": tr, "lny0": math.log(g0),
                        "g": 100 * (math.log(g1) - math.log(g0)) / 5,
                        "g10": 100 * (math.log(g2) - math.log(g0)) / 10 if g2 else None})
    m1 = ols(obs, "g", ["lr", "lny0"], fe=(), cluster="iso", dummies=("period",))
    m2 = ols(obs, "g", ["lr", "lny0"], fe=("iso", "period"), cluster="iso")
    m10 = ols(obs, "g10", ["lr", "lny0"], fe=(), cluster="iso", dummies=("period",))
    m3 = ols([dict(o, lpi=math.log(o["pubinv"]) if o["pubinv"] > 0 else None, led=math.log(o["edu"]) if o["edu"] > 0 else None,
                   ltr=math.log(o["trft"])) for o in obs], "g", ["lpi", "led", "ltr", "lny0"], fe=(), cluster="iso", dummies=("period",))
    # added-variable plot for model 1: residualise g and lr on lny0 + period dummies
    av = []
    if m1:
        rows = demean([dict(o) for o in obs], ["period"], ["g", "lr", "lny0"])
        def resid(col):
            X = [r["lny0"] for r in rows]
            Y = [r[col] for r in rows]
            b = sum(x * y for x, y in zip(X, Y)) / sum(x * x for x in X)
            return [y - b * x for x, y in zip(X, Y)]
        ex, ey = resid("lr"), resid("g")
        for o, x, y in zip(obs, ex, ey):
            av.append([o["iso"], o["period"], round(x, 3), round(y, 3), round(o["ratio"], 2), round(o["g"], 2)])
    sea_obs = [o for o in obs if o["iso"] in SEA]
    print("growth test:", len(obs), "obs;", m1 and m1["lr"], m2 and m2["lr"])
    return {"windows": [f"{a}-{b}" for a, b in windows], "n_obs": len(obs), "n_econ": len({o["iso"] for o in obs}),
            "pooled": m1, "within": m2, "pooled10": m10, "components": m3, "avplot": av,
            "sea": [[o["iso"], o["period"], round(o["ratio"], 2), round(o["g"], 2)] for o in sea_obs]}


# ---------------------------------------------------------------- 4. election cycles
def election_years():
    out = {}
    for c, lst in ELECTIONS.items():
        for (y, m, kind, comp) in lst:
            ey = y if m >= 4 else y - 1        # elections in Jan-Mar: the campaign budget is the previous year's
            cur = out.setdefault((c, ey), 0)
            out[(c, ey)] = max(cur, 1 + comp)  # 1 = non-competitive, 2 = competitive
    return out


def election_test(P):
    ey = election_years()
    rows = []
    for c in SEA:
        if c in ("BRN", "TLS"):   # oil-funded budgets: petroleum revenue swings swamp any election effect
            continue
        for y in range(1990, LAST_ACTUAL + 1):
            p, q = P.get((c, y), {}), P.get((c, y - 1), {})
            e, pre = ey.get((c, y), 0), ey.get((c, y + 1), 0)
            r = {"c": c, "y": y, "E": 1.0 if e == 2 else 0.0, "Pre": 1.0 if pre == 2 else 0.0,
                 "En": 1.0 if e == 1 else 0.0, "Pren": 1.0 if pre == 1 else 0.0}
            for k in ["pb", "ggx", "trft", "pubinv", "edu"]:
                r["d_" + k] = p[k] - q[k] if p.get(k) is not None and q.get(k) is not None else None
            rr, rq = ratio(p), ratio(q)
            r["d_ratio"] = 100 * math.log(rr / rq) if rr and rq else None
            if y in (1998, 2009, 2020, 2021):   # crisis years carry large common swings; year effects absorb most
                r["crisis"] = 1
            rows.append(r)
    outs = {}
    names = {"d_pb": "Primary balance (% of GDP, change)", "d_ggx": "Government expenditure (% of GDP, change)",
             "d_trft": "Subsidies and transfers (% of GDP, change)", "d_pubinv": "Public investment (% of GDP, change; to 2019)",
             "d_edu": "Education spending (% of GDP, change)", "d_ratio": "Horizon ratio (% change)"}
    for k in names:
        outs[k] = {"name": names[k],
                   "competitive": ols(rows, k, ["E", "Pre"], fe=("c", "y"), cluster="c"),
                   "noncompetitive": ols(rows, k, ["En", "Pren"], fe=("c", "y"), cluster="c")}
    # event-study means for the chart: year-demeaned change at t-1, t (election year), t+1, competitive elections
    ev = {}
    for k in names:
        byy = {}
        for r in rows:
            if r[k] is not None:
                byy.setdefault(r["y"], []).append(r[k])
        ym = {y: sum(v) / len(v) for y, v in byy.items()}
        pts = {-1: [], 0: [], 1: []}
        for (c, y), t in ey.items():
            if t != 2:
                continue
            for off in pts:
                rr = next((r for r in rows if r["c"] == c and r["y"] == y + off), None)
                if rr and rr[k] is not None:
                    pts[off].append(rr[k] - ym[rr["y"]])
        ev[k] = {str(o): [r_(mean(v), 3), len(v)] for o, v in pts.items()}
    cal = {c: [{"year": y, "month": m, "kind": kd, "competitive": bool(cp)} for (y, m, kd, cp) in lst] for c, lst in ELECTIONS.items()}
    print("election test:", {k: (v["competitive"] or {}).get("E") for k, v in outs.items()})
    return {"calendar": cal, "models": outs, "event": ev}


# ---------------------------------------------------------------- 5. alignment with the binding constraint
def income_gap(P, key, y_end, span=5, back=10):
    """For each economy: average of `key` over its latest `span` observations in y_end-back+1..y_end, and the gap
    from a cross-country curve (quadratic in log GDP per head), in standard deviations of the spread around it.
    Returns {iso: (value, expected, z)}."""
    pts = {}
    for (a, y), p in P.items():
        if y_end - back < y <= y_end and p.get(key) is not None and p.get("gdppc"):
            pts.setdefault(a, []).append((y, p[key], p["gdppc"]))
    data = []
    for a, l in pts.items():
        l = sorted(l)[-span:]
        data.append((a, sum(v for _, v, _ in l) / len(l), math.log(sum(g for _, _, g in l) / len(l))))
    if len(data) < 20:
        return {}
    xs, ys = [d[2] for d in data], [d[1] for d in data]
    n = len(xs)
    X = [[1, x, x * x] for x in xs]
    XtX = [[sum(r[i] * r[j] for r in X) for j in range(3)] for i in range(3)]
    XtY = [sum(r[i] * y for r, y in zip(X, ys)) for i in range(3)]
    B = inv(XtX)
    b = [sum(B[i][j] * XtY[j] for j in range(3)) for i in range(3)]
    fit = lambda x: b[0] + b[1] * x + b[2] * x * x
    res = [y - fit(x) for x, y in zip(xs, ys)]
    sd = math.sqrt(sum(e * e for e in res) / (n - 3))
    return {a: (v, fit(x), (v - fit(x)) / sd if sd else None) for (a, v, x) in data}


def alignment(P):
    dg = json.load(open(D("diagnostics.json")))
    names = {b["id"]: b.get("name", b["id"]) for b in dg.get("branches", [])}
    out = {}
    year_now = max(y for (a, y), p in P.items() if p.get("edu") is not None and y <= LAST_ACTUAL)
    gaps = {}
    for key in ["edu", "rd", "pubinv", "pb", "trft"]:
        if key in ("pb",):
            continue
        end_now = 2019 if key == "pubinv" else year_now
        gaps[(key, "now")] = (end_now, income_gap(P, key, end_now))
        gaps[(key, "then")] = (end_now - 10, income_gap(P, key, end_now - 10))
    for c in SEA:
        e = dg["economies"].get(c)
        if not e:
            continue
        br = e.get("branches", {})
        first = (e.get("call") or {}).get("first")
        then_rank = sorted([(v.get("score_then"), k) for k, v in br.items() if v.get("score_then") is not None])
        first_then = then_rank[0][1] if then_rank else None
        row = {"first": first, "first_name": names.get(first, first), "first_then": first_then,
               "first_then_name": names.get(first_then, first_then), "levers": []}
        for when, branch in (("now", first), ("then", first_then)):
            for key, nm in LEVERS.get(branch, []):
                if key in ("pb", "srd_domfin"):
                    continue
                yr, g = gaps.get((key, when), (None, {}))
                v = g.get(c)
                row["levers"].append({"when": when, "branch": branch, "key": key, "name": nm, "end_year": yr,
                                      "value": r_(v[0], 2) if v else None, "expected": r_(v[1], 2) if v else None,
                                      "z": r_(v[2], 2) if v else None})
        # all long-term levers, now, for the comparison table
        row["all"] = {}
        for key in ["edu", "rd", "pubinv", "trft"]:
            yr, g = gaps[(key, "now")]
            v = g.get(c)
            row["all"][key] = [r_(v[0], 2), r_(v[1], 2), r_(v[2], 2), yr] if v else None
        out[c] = row
    return {"economies": out, "branch_names": names, "levers": {k: [n for _, n in v] for k, v in LEVERS.items()}}


# ---------------------------------------------------------------- 6. reforms and structural breaks
def reforms_and_breaks():
    rows = imf("IMF.RES,SRD/" + "+".join(SEA) + "?detail=dataonly")
    idx = {}
    for r in rows:
        if r["INDICATOR"] in SRD_AREAS and num(r["OBS_VALUE"]) is not None:
            idx.setdefault((r["COUNTRY"], r["INDICATOR"]), {})[int(r["TIME_PERIOD"][:4])] = num(r["OBS_VALUE"])
    series = {}
    episodes = []
    for (c, a), s in idx.items():
        series.setdefault(c, {})[a] = [[y, round(v, 3)] for y, v in sorted(s.items())]
        for y in sorted(s):
            if y - 1 in s and s[y] - s[y - 1] >= REFORM_STEP - 1e-9:
                episodes.append({"c": c, "area": a, "year": y, "step": round(s[y] - s[y - 1], 3)})
            if y - 1 in s and s[y] - s[y - 1] <= -REFORM_STEP + 1e-9:
                episodes.append({"c": c, "area": a, "year": y, "step": round(s[y] - s[y - 1], 3)})
    br = json.load(open(D("breaks.json")))
    B = {}
    import ast
    for r in br["results"]:
        yrs = set()
        try:
            bp = ast.literal_eval(r["bp"]) if isinstance(r["bp"], str) else r["bp"]
            if bp and bp.get("significant"):
                yrs |= set(bp.get("breaks", []))
        except Exception:  # noqa: BLE001
            pass
        try:
            za = ast.literal_eval(r["za"]) if isinstance(r["za"], str) else r["za"]
            if za and za.get("p") is not None and za["p"] < 0.05 and za.get("year"):
                yrs.add(int(za["year"]))
        except Exception:  # noqa: BLE001
            pass
        B[(r["country"], r["indicator"])] = (sorted(yrs), int(r["first"]), int(r["last"]), int(r["n"]))
    lo, hi = BREAK_WINDOW
    hit = tot = 0
    base_hit = base_tot = 0
    ep_ser = [0, 0]                      # (indicator series with a break 0-3 yrs later, series checked) after reforms
    yr_ser = {}                          # year -> [hits, series] over every covered country-area-year (baseline)
    ep_years = []
    for ep in episodes:
        ep["breaks"] = []
        covered = False
        for ind in SRD_AREAS[ep["area"]][1]:
            b = B.get((ep["c"], ind))
            if not b or not testable(b[1], b[2], b[3], ep["year"], lo, hi):
                continue
            covered = True
            got = [y for y in b[0] if lo <= y - ep["year"] <= hi]
            for y in got:
                ep["breaks"].append([ind, y])
            if ep["step"] > 0:
                ep_ser[0] += 1 if got else 0; ep_ser[1] += 1
        ep["covered"] = covered
        if covered and ep["step"] > 0:
            tot += 1
            hit += 1 if ep["breaks"] else 0
            ep_years.append(ep["year"])
    # baseline: the same check for every covered country-area-year 1975-2014 (any year, reform or not)
    for (c, a), s in idx.items():
        for y in range(1975, 2015):
            if y not in s:
                continue
            inds = [B.get((c, i)) for i in SRD_AREAS[a][1]]
            inds = [b for b in inds if b and testable(b[1], b[2], b[3], y, lo, hi)]
            if not inds:
                continue
            base_tot += 1
            base_hit += 1 if any(lo <= by - y <= hi for b in inds for by in b[0]) else 0
            ys = yr_ser.setdefault(y, [0, 0])
            for b in inds:
                ys[0] += 1 if any(lo <= by - y <= hi for by in b[0]) else 0; ys[1] += 1
    # per-series rates: the any-indicator share rises with the number of indicators covered, and coverage grows
    # over time, so also compare per indicator series, with a baseline weighted to the reform episodes' years
    bs = [sum(v[0] for v in yr_ser.values()), sum(v[1] for v in yr_ser.values())]
    w = [y for y in ep_years if yr_ser.get(y, [0, 0])[1]]
    matched = sum(yr_ser[y][0] / yr_ser[y][1] for y in w) / len(w) if w else None
    print(f"reforms: {len(episodes)} episodes; break follows {hit}/{tot}; baseline {base_hit}/{base_tot}; "
          f"per series {ep_ser[0]}/{ep_ser[1]} vs {bs[0]}/{bs[1]}, same years {matched}")
    return {"areas": {k: {"name": v[0], "indicators": v[1]} for k, v in SRD_AREAS.items()}, "series": series,
            "episodes": episodes, "step": REFORM_STEP, "window": list(BREAK_WINDOW),
            "follow": {"hit": hit, "n": tot, "share": r_(hit / tot if tot else None, 3)},
            "baseline": {"hit": base_hit, "n": base_tot, "share": r_(base_hit / base_tot if base_tot else None, 3)},
            "per_series": {"hit": ep_ser[0], "n": ep_ser[1], "share": r_(ep_ser[0] / ep_ser[1] if ep_ser[1] else None, 3),
                           "base_hit": bs[0], "base_n": bs[1], "base_share": r_(bs[0] / bs[1] if bs[1] else None, 3),
                           "base_same_years": r_(matched, 3)}}



# ---------------------------------------------------------------- 7. coded history of past responses
EPISODES = {"afc": ("Asian Financial Crisis", "1997-99"), "gfc": ("Global Financial Crisis", "2008-10"),
            "covid": ("COVID-19", "2020-21"), "energy22": ("2022 energy price shock", "2022")}
HIST_BREAK_IND = ["NE.GDI.TOTL.ZS", "NY.GDP.MKTP.KD.ZG", "NV.IND.MANF.ZS", "FS.AST.PRVT.GD.ZS", "NE.TRD.GNFS.ZS"]


def history():
    """data/policy_measures.csv: hand-coded measures for past shocks on the IMF tracker scheme (+ SEASC codes)."""
    path = D("policy_measures.csv")
    if not os.path.exists(path):
        return None
    rows = list(csv.DictReader(open(path, newline="", encoding="utf-8")))
    cells = {}
    for r in rows:
        k = (r["episode"], r["country"])
        c = cells.setdefault(k, {"n": 0, "horizon": {}, "duration": {}})
        c["n"] += 1
        c["horizon"][r["horizon"]] = c["horizon"].get(r["horizon"], 0) + 1
        c["duration"][r["duration"]] = c["duration"].get(r["duration"], 0) + 1
    ep = {}
    for e in EPISODES:
        tot = {}
        for (ee, c), v in cells.items():
            if ee == e:
                for h, n in v["horizon"].items():
                    tot[h] = tot.get(h, 0) + n
        ep[e] = tot
    # breaks 0-3 years after long-term (build/reform) measures vs relief measures, same indicators
    import ast
    br = json.load(open(D("breaks.json")))
    B = {}
    for r in br["results"]:
        if r["indicator"] not in HIST_BREAK_IND:
            continue
        yrs = set()
        try:
            bp = ast.literal_eval(r["bp"]) if isinstance(r["bp"], str) else r["bp"]
            if bp and bp.get("significant"):
                yrs |= set(bp.get("breaks", []))
            za = ast.literal_eval(r["za"]) if isinstance(r["za"], str) else r["za"]
            if za and za.get("p") is not None and za["p"] < 0.05 and za.get("year"):
                yrs.add(int(za["year"]))
        except Exception:  # noqa: BLE001
            pass
        B.setdefault(r["country"], []).append((r["indicator"], sorted(yrs), int(r["first"]), int(r["last"]), int(r["n"])))
    test = {}
    for grp in ("build_reform", "relief", "build_reform_exafc", "relief_exafc"):
        hit = n = 0
        for r in rows:
            if grp.endswith("_exafc") and r["episode"] == "afc":
                continue
            g = "build_reform" if r["horizon"] in ("build", "reform") else "relief" if r["horizon"] == "relief" else None
            if g != grp.replace("_exafc", ""):
                continue
            y = int(r["date"][:4])
            inds = [b for b in B.get(r["country"], []) if testable(b[2], b[3], b[4], y)]
            if not inds:
                continue
            n += 1
            hits = [[b[0], by] for b in inds for by in b[1] if 0 <= by - y <= 3]
            r["_breaks"] = hits
            hit += 1 if hits else 0
        test[grp] = {"hit": hit, "n": n, "share": r_(hit / n if n else None, 3)}
    print("history:", len(rows), "measures;", test)
    return {"episodes": {k: {"name": v[0], "years": v[1], "horizon": ep.get(k, {})} for k, v in EPISODES.items()},
            "cells": [{"episode": e, "country": c, **v} for (e, c), v in sorted(cells.items())],
            "measures": [{k: r[k] for k in ("id", "country", "episode", "date", "measure", "code", "duration", "target", "horizon", "size", "date_precision", "source", "source_url", "status")}
                         | {"breaks": r.get("_breaks", [])} for r in rows],
            "break_test": test, "break_indicators": HIST_BREAK_IND,
            "codes": {"PINV": "Public infrastructure investment (SEASC code)", "HCAP": "Education, skills and training (SEASC code)",
                      "DIGI": "Digital economy and innovation (SEASC code)", "BKRS": "Bank restructuring and resolution (SEASC code)",
                      "SREF": "Structural and regulatory reform (SEASC code)", "EQTY": "State equity injection (SEASC code)",
                      "NBD": "Deposit guarantee", "OIFS": "Other increased fiscal spending"}}

# ---------------------------------------------------------------- main
def main():
    out = {"generated": date.today().isoformat()}
    out["tracker"] = tracker()
    P = world_panel()
    sea_extra(P)
    out["growth"] = growth_test(P)
    out["elections"] = election_test(P)
    out["alignment"] = alignment(P)
    out["reforms"] = reforms_and_breaks()
    out["history"] = history()
    keys = ["pubinv", "edu", "rd", "health", "trft", "ratio", "pb", "ggx", "ffs"]
    with open(D("policy_horizons_panel.csv"), "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["country", "year"] + keys)
        for c in SEA:
            for y in range(1980, LAST_ACTUAL + 1):
                p = P.get((c, y), {})
                vals = [p.get(k) for k in keys[:5]] + [ratio(p)] + [p.get(k) for k in keys[6:]]
                if any(v is not None for v in vals):
                    w.writerow([c, y] + ["" if v is None else round(v, 3) for v in vals])
    # world reference for the ratio chart: median by year across economies with all parts
    med = {}
    for (a, y), p in P.items():
        r = ratio(p)
        if r is not None and 1990 <= y <= 2019:
            med.setdefault(y, []).append(r)
    out["world_median_ratio"] = {y: round(sorted(v)[len(v) // 2], 3) for y, v in sorted(med.items()) if len(v) >= 30}
    out["series_breaks"] = [{"country": a, "key": k, "from": y} for (a, k), y in SERIES_BREAKS.items()]
    out["sources"] = {
        "gpt": "IMF Global Policy Tracker (IMF.SPR:GPT), counts by region and income group",
        "icsd": "IMF Investment and Capital Stock Dataset (IMF.FAD:ICSD), general government investment, % of GDP, constant prices",
        "srd": "IMF Structural Reform Database (IMF.RES:SRD; Alesina, Furceri, Ostry, Papageorgiou and Quinn 2024)",
        "weo": "IMF World Economic Outlook (primary balance, expenditure; actual years only)",
        "ffs": "IMF Fossil Fuel Subsidies (explicit, % of GDP; Black, Liu, Parry and Vernon 2023)",
        "wdi": "World Bank WDI via Data360: education spending, R&D, government health spending, subsidies and other transfers, expense, GDP per head",
        "elections": "Election calendar compiled by the SEASC team from election-commission records and IFES ElectionGuide (AI-assisted, reviewed)"}
    json.dump(out, open(D("policy_horizons.json"), "w"), separators=(",", ":"))
    print("wrote policy_horizons.json")


if __name__ == "__main__":
    main()
