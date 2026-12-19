"""Growth diagnostics: which constraint is most likely binding in each economy.

Follows Hausmann, Rodrik and Velasco (2005) and the practical guide of Hausmann, Klinger and
Wagner (2008). Each branch of the decision tree is read through a few indicators. Every indicator
is compared with what economies worldwide at the same income level show (a cross-country line on
log GDP per head, PPP), so a reading says "worse or better than expected for this income", which is
the first diagnostic signal (a scarce factor is dear or short). Where they exist, the indicators
also carry the other signals: firms naming the factor as their biggest obstacle (World Bank
Enterprise Surveys) and firms working around it (e.g. self-financing investment).

Inputs:  World Bank Data360 API (WDI, WGI and Enterprise Surveys, all economies, CC BY 4.0),
         data/series.csv for the few indicators that exist only for ASEAN here.
Output:  data/diagnostics.json
"""
import csv, json, math, os, sys, time, urllib.request, urllib.parse
from statistics import median

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "diagnostics.json")
SEA = ["BRN", "KHM", "IDN", "LAO", "MYS", "MMR", "PHL", "SGP", "THA", "TLS", "VNM"]
AGG = set("""AFE AFW ARB CEB CSS EAP EAR EAS ECA ECS EMU EUU FCV HIC HPC IBD IBT IDA IDB IDX LAC LCN LDC
LIC LMC LMY LTE MEA MIC MNA NAC OED OSS PRE PSS PST SAS SSA SSF SST TEA TEC TLA TMN TSA TSS UMC WLD INX""".split())
WINDOW = 10          # years of data used for the world line, counted back from the latest year
STALE = 6            # values older than this (years before the latest) are shown but flagged
ZCAP = 2.5
BIND = -0.5          # a branch reads as binding when its average gap is at or below this
MARGIN = 0.3         # and is this far below the next branch to be called on its own

ES_NAMES = {1: "access to finance", 2: "access to land", 3: "business licensing and permits", 4: "corruption",
            5: "courts", 6: "crime, theft and disorder", 7: "customs and trade regulations", 8: "electricity",
            9: "an inadequately educated workforce", 10: "labour regulations", 11: "political instability",
            12: "practices of the informal sector", 13: "tax administration", 14: "tax rates", 15: "transport"}

# id: (name, unit, source spec, direction (+1 higher is better), transform, signal)
# source spec: ("wdi", code) | ("es", [obstacle numbers]) | ("sum", [wdi codes]) | ("permn", code)
#              | ("asean", series.csv id)
IND = {
    "FR.INR.RINR": ("Real lending interest rate", "%", ("wdi", "FR.INR.RINR"), -1, "lvl", "price"),
    "FR.INR.LNDP": ("Lending minus deposit rate", "percentage points", ("wdi", "FR.INR.LNDP"), -1, "lvl", "price"),
    "FS.AST.PRVT.GD.ZS": ("Domestic credit to the private sector", "% of GDP", ("wdi", "FS.AST.PRVT.GD.ZS"), 1, "log", "quantity"),
    "IC.FRM.BNKS.ZS": ("Firms using banks to finance investment", "% of firms", ("wdi", "IC.FRM.BNKS.ZS"), 1, "lvl", "workaround"),
    "ES.FIN": ("Firms naming finance as their biggest obstacle", "% of firms", ("es", [1]), -1, "lvl", "complaint"),

    "SE.TER.ENRR": ("Tertiary enrolment", "% gross", ("wdi", "SE.TER.ENRR"), 1, "lvl", "quantity"),
    "SE.SEC.CMPT.LO.ZS": ("Lower-secondary completion rate", "% of relevant age group", ("wdi", "SE.SEC.CMPT.LO.ZS"), 1, "lvl", "quantity"),
    "GB.XPD.RSDV.GD.ZS": ("R&D expenditure", "% of GDP", ("wdi", "GB.XPD.RSDV.GD.ZS"), 1, "log1p", "quantity"),
    "SP.POP.SCIE.RD.P6": ("Researchers in R&D", "per million people", ("wdi", "SP.POP.SCIE.RD.P6"), 1, "log1p", "quantity"),
    "PAT.PM": ("Resident patent applications", "per million people", ("permn", "IP.PAT.RESD"), 1, "log1p", "quantity"),
    "ES.HC": ("Firms naming workforce skills as their biggest obstacle", "% of firms", ("es", [9]), -1, "lvl", "complaint"),

    "EG.ELC.ACCS.ZS": ("Access to electricity", "% of population", ("wdi", "EG.ELC.ACCS.ZS"), 1, "lvl", "quantity"),
    "IT.NET.USER.ZS": ("Internet users", "% of population", ("wdi", "IT.NET.USER.ZS"), 1, "lvl", "quantity"),
    "IT.NET.BBND.P2": ("Fixed broadband subscriptions", "per 100 people", ("wdi", "IT.NET.BBND.P2"), 1, "log1p", "quantity"),
    "LP.LPI.OVRL.XQ": ("Logistics Performance Index", "1 (low) to 5 (high)", ("wdi", "LP.LPI.OVRL.XQ"), 1, "lvl", "quantity"),
    "IC.FRM.OUTG.ZS": ("Sales lost to power outages", "% of sales", ("wdi", "IC.FRM.OUTG.ZS"), -1, "log1p", "price"),
    "ES.INF": ("Firms naming electricity or transport as their biggest obstacle", "% of firms", ("es", [8, 15]), -1, "lvl", "complaint"),

    "WGI.RL": ("Rule of law", "estimate, -2.5 to 2.5", ("wdi", "GOV_WGI_RL.EST"), 1, "lvl", "quantity"),
    "WGI.CC": ("Control of corruption", "estimate, -2.5 to 2.5", ("wdi", "GOV_WGI_CC.EST"), 1, "lvl", "quantity"),
    "WGI.RQ": ("Regulatory quality", "estimate, -2.5 to 2.5", ("wdi", "GOV_WGI_RQ.EST"), 1, "lvl", "quantity"),
    "IC.FRM.CORR.ZS": ("Firms expected to give gifts to public officials", "% of firms", ("wdi", "IC.FRM.CORR.ZS"), -1, "lvl", "price"),
    "ES.APP": ("Firms naming rules, courts, corruption, taxes, crime or instability as their biggest obstacle", "% of firms",
               ("es", [2, 3, 4, 5, 6, 7, 10, 11, 12, 13, 14]), -1, "lvl", "complaint"),

    "TX.VAL.TECH.MF.ZS": ("High-technology exports", "% of manufactured exports", ("wdi", "TX.VAL.TECH.MF.ZS"), 1, "lvl", "quantity"),
    "TX.VAL.MANF.ZS.UN": ("Manufactures exports", "% of merchandise exports", ("wdi", "TX.VAL.MANF.ZS.UN"), 1, "lvl", "quantity"),
    "IC.BUS.NDNS.ZS": ("New business density", "per 1,000 people aged 15-64", ("wdi", "IC.BUS.NDNS.ZS"), 1, "log1p", "quantity"),
    "TRD.RCA.N": ("Products with comparative advantage", "count of SITC products", ("asean", "TRD.RCA.N"), 1, "log1p", "quantity"),

    "COMMOD": ("Primary commodity exports (fuel, ores and metals, food, raw farm goods)", "% of merchandise exports",
               ("sum", ["TX.VAL.FUEL.ZS.UN", "TX.VAL.MMTL.ZS.UN", "TX.VAL.FOOD.ZS.UN", "TX.VAL.AGRI.ZS.UN"]), -1, "lvl", "quantity"),
    "TM.VAL.FUEL.ZS.UN": ("Fuel imports", "% of merchandise imports", ("wdi", "TM.VAL.FUEL.ZS.UN"), -1, "lvl", "quantity"),
    "TRD.HHI": ("Export concentration (HHI)", "0 to 1", ("asean", "TRD.HHI"), -1, "lvl", "quantity"),

    "NV.IND.MANF.ZS": ("Manufacturing, value added", "% of GDP", ("wdi", "NV.IND.MANF.ZS"), 1, "lvl", "quantity"),
    "SL.IND.EMPL.ZS": ("Employment in industry", "% of employment", ("wdi", "SL.IND.EMPL.ZS"), 1, "lvl", "quantity"),
    "SI.POV.GINI": ("Gini index", "0 to 100", ("wdi", "SI.POV.GINI"), -1, "lvl", "quantity"),

    "INFL5": ("Consumer price inflation, 5-year average", "% a year", ("wdi", "FP.CPI.TOTL.ZG"), -1, "avg5", "price"),
    "GVOL": ("Volatility of real GDP growth, 10 years", "standard deviation, pp", ("wdi", "NY.GDP.MKTP.KD.ZG"), -1, "sd10", "quantity"),
    "CA5": ("Current account balance, 5-year average", "% of GDP", ("wdi", "BN.CAB.XOKA.GD.ZS"), 1, "avg5", "quantity"),
    "FI.RES.TOTL.MO": ("Total reserves", "months of imports", ("wdi", "FI.RES.TOTL.MO"), 1, "log", "quantity"),
    "DT.DOD.DSTC.IR.ZS": ("Short-term external debt", "% of reserves", ("wdi", "DT.DOD.DSTC.IR.ZS"), -1, "log1p", "quantity"),
    "FB.AST.NPER.ZS": ("Bank non-performing loans", "% of gross loans", ("wdi", "FB.AST.NPER.ZS"), -1, "log1p", "quantity"),
    "IMF.GGXWDG_NGDP": ("General government gross debt", "% of GDP", ("asean", "IMF.GGXWDG_NGDP"), -1, "lvl", "quantity"),
    "CLM.NDGAIN.VUL": ("ND-GAIN climate vulnerability", "0 (low) to 1", ("asean", "CLM.NDGAIN.VUL"), -1, "lvl", "quantity"),
}

# Branches of the tree. hrv: where the branch sits in Hausmann-Rodrik-Velasco; prop: proposal §7 branch.
BRANCHES = [
    ("fin", "Cost of finance", "High cost of finance (bad local or international finance)",
     "Not a separate branch in the proposal; added from Hausmann, Rodrik and Velasco",
     ["FR.INR.RINR", "FR.INR.LNDP", "FS.AST.PRVT.GD.ZS", "IC.FRM.BNKS.ZS", "ES.FIN"]),
    ("hc", "Human capital and innovation", "Low social returns: human capital",
     "Capability constraints (§6.2, §6.10)",
     ["SE.TER.ENRR", "SE.SEC.CMPT.LO.ZS", "GB.XPD.RSDV.GD.ZS", "SP.POP.SCIE.RD.P6", "PAT.PM", "ES.HC"]),
    ("inf", "Infrastructure", "Low social returns: infrastructure",
     "Not a separate branch in the proposal; added from Hausmann, Rodrik and Velasco",
     ["EG.ELC.ACCS.ZS", "IT.NET.USER.ZS", "IT.NET.BBND.P2", "LP.LPI.OVRL.XQ", "IC.FRM.OUTG.ZS", "ES.INF"]),
    ("app", "Appropriability and contracting", "Low appropriability: government failures (micro risks)",
     "Appropriability and contracting constraints (§6.3, §6.4)",
     ["WGI.RL", "WGI.CC", "WGI.RQ", "IC.FRM.CORR.ZS", "ES.APP"]),
    ("cd", "Coordination and discovery", "Low appropriability: market failures (self-discovery, coordination)",
     "Coordination and discovery failures (§6.3, §6.6)",
     ["TX.VAL.TECH.MF.ZS", "TX.VAL.MANF.ZS.UN", "IC.BUS.NDNS.ZS", "TRD.RCA.N"]),
    ("ext", "External shocks and GVC exposure", "Extension (proposal §7)",
     "External-shock and GVC-exposure constraints (§5, §6.2)",
     ["COMMOD", "TM.VAL.FUEL.ZS.UN", "TRD.HHI"]),
    ("dem", "Demand side", "Extension (proposal §7)",
     "Demand-side constraints (§6.11, §6.12)",
     ["NV.IND.MANF.ZS", "SL.IND.EMPL.ZS", "SI.POV.GINI"]),
    ("mac", "Macro risks and resilience", "Low appropriability: government failures (macro risks); resilience extension",
     "Resilience constraints (§5.3, §6.2, §6.6)",
     ["INFL5", "GVOL", "CA5", "FI.RES.TOTL.MO", "DT.DOD.DSTC.IR.ZS", "FB.AST.NPER.ZS", "IMF.GGXWDG_NGDP", "CLM.NDGAIN.VUL"]),
]
SYMPTOM = [("NE.GDI.TOTL.ZS", "Investment (gross capital formation)", "% of GDP", 1),
           ("NY.GDP.MKTP.KD.ZG", "Real GDP growth, 5-year average", "% a year", 1)]


def get(url, tries=4):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (SEASC dashboard)", "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            print(f"  retry {k + 1}: {e}", file=sys.stderr)
            time.sleep(3 * (k + 1))
    return None


def d360(db, ind, y0):
    """All observations from y0 on for one Data360 indicator, every economy. {(iso, year): value}."""
    out, skip = {}, 0
    q = urllib.parse.urlencode({"DATABASE_ID": db, "INDICATOR": ind, "timePeriodFrom": y0})
    while True:
        d = get(f"https://data360api.worldbank.org/data360/data?{q}&skip={skip}")
        if d is None:
            raise RuntimeError(f"Data360 fetch failed for {ind}")
        vals = d.get("value", [])
        for r in vals:
            if r.get("SEX", "_T") not in ("_T", "_Z") or r.get("AGE", "_T") not in ("_T", "_Z") or r.get("URBANISATION", "_T") not in ("_T", "_Z"):
                continue
            a = r["REF_AREA"]
            if a in AGG or len(a) != 3:
                continue
            try:
                v = float(r["OBS_VALUE"])
            except (TypeError, ValueError):
                continue
            out[(a, int(str(r["TIME_PERIOD"])[:4]))] = v
        skip += len(vals)
        if not vals or skip >= d.get("count", 0):
            return out


def wdi(code, y0):
    return d360("WB_WDI", "WB_WDI_" + code.replace(".", "_"), y0)


def asean_series():
    s = {}
    with open(os.path.join(ROOT, "data", "series.csv"), newline="") as f:
        for r in csv.DictReader(f):
            try:
                s.setdefault(r["indicator"], {})[(r["country"], int(float(r["year"])))] = float(r["value"])
            except ValueError:
                pass
    return s


def transform(kind, v):
    if v is None:
        return None
    if kind == "log":
        return math.log(v) if v > 0 else None
    if kind == "log1p":
        return math.log1p(v) if v > -1 else None
    return v


def rolling(data, kind):
    """avg5 / sd10 built per economy-year from annual values."""
    by = {}
    for (a, y), v in data.items():
        by.setdefault(a, {})[y] = v
    out = {}
    n = 5 if kind == "avg5" else 10
    for a, yy in by.items():
        for y in yy:
            w = [yy[t] for t in range(y - n + 1, y + 1) if t in yy]
            if len(w) < n - 1:
                continue
            if kind == "avg5":
                out[(a, y)] = sum(w) / len(w)
            else:
                m = sum(w) / len(w)
                out[(a, y)] = math.sqrt(sum((x - m) ** 2 for x in w) / (len(w) - 1))
    return out


def latest(data, a, y_hi, y_lo):
    for y in range(y_hi, y_lo - 1, -1):
        if (a, y) in data:
            return y, data[(a, y)]
    return None


def solve(X, y):
    """Least squares via normal equations (small k)."""
    k = len(X[0])
    A = [[sum(r[i] * r[j] for r in X) for j in range(k)] for i in range(k)]
    b = [sum(r[i] * t for r, t in zip(X, y)) for i in range(k)]
    for i in range(k):  # Gauss-Jordan
        p = max(range(i, k), key=lambda r: abs(A[r][i]))
        A[i], A[p], b[i], b[p] = A[p], A[i], b[p], b[i]
        if abs(A[i][i]) < 1e-12:
            return None
        for r in range(k):
            if r != i:
                f = A[r][i] / A[i][i]
                A[r] = [x - f * z for x, z in zip(A[r], A[i])]
                b[r] -= f * b[i]
    return [b[i] / A[i][i] for i in range(k)]


def fit(points):
    """Quadratic (linear if few points) in log GDP per head; robust SD of residuals."""
    if len(points) < 12:
        return None
    quad = len(points) >= 40
    ts = sorted(t for _, t in points)          # winsorise at the 3rd and 97th percentiles so a few
    lo, hi = ts[int(0.03 * len(ts))], ts[int(0.97 * len(ts)) - 1]   # extreme economies don't bend the line
    points = [(g, min(hi, max(lo, t))) for g, t in points]
    X = [[1, g, g * g] if quad else [1, g] for g, _ in points]
    coef = solve(X, [t for _, t in points])
    if coef is None:
        return None
    if not quad:
        coef = coef + [0.0]
    res = [t - (coef[0] + coef[1] * g + coef[2] * g * g) for g, t in points]
    sd = 1.4826 * median([abs(r - median(res)) for r in res]) or (sum(r * r for r in res) / len(res)) ** 0.5
    return {"a": coef[0], "b": coef[1], "c": coef[2], "sd": sd, "n": len(points)}


def pred(f, g):
    return f["a"] + f["b"] * g + f["c"] * g * g


def main():
    y0 = 1995
    print("GDP per head (PPP)…")
    gdp = wdi("NY.GDP.PCAP.PP.KD", y0)
    pop = wdi("SP.POP.TOTL", y0)
    S = asean_series()
    raw = {}            # indicator id -> {(iso, year): value in natural units}
    for iid, (name, unit, src, d, kind, sig) in IND.items():
        print(iid, "…")
        t, arg = src
        try:
            if t == "wdi":
                data = wdi(arg, y0)
            elif t == "permn":
                p = wdi(arg, y0)
                data = {k: 1e6 * v / pop[k] for k, v in p.items() if pop.get(k)}
            elif t == "sum":
                parts = [wdi(c, y0) for c in arg]
                keys = set(parts[0]).intersection(*parts[1:])
                data = {k: sum(p[k] for p in parts) for k in keys}
            elif t == "es":
                parts = [d360("WB_ES", f"WB_ES_T_OBST{i}", 2006) for i in arg]
                keys = set(parts[0]).intersection(*parts[1:])
                data = {k: sum(p[k] for p in parts) for k in keys}
            else:
                data = S.get(arg, {})
        except RuntimeError as e:
            print("  ", e)
            data = S.get(arg, {}) if t == "wdi" else {}
        if kind in ("avg5", "sd10"):
            data = rolling(data, kind)
        if t == "wdi" and not any(a in SEA for a, _ in data):   # fall back to the site's own ASEAN series
            data.update(S.get(arg, {}))
        raw[iid] = data

    sym = {}
    for code, *_ in SYMPTOM:
        try:
            d = wdi(code, y0)
        except RuntimeError:
            d = S.get(code, {})
        sym[code] = rolling(d, "avg5") if code == "NY.GDP.MKTP.KD.ZG" else d

    inds, world = {}, {}
    zt = {}             # (iid, iso) -> {"now": (...), "then": (...)}
    for iid, (name, unit, src, d, kind, sig) in IND.items():
        data = raw[iid]
        if not data:
            print("  no data:", iid)
            continue
        ylast = max(y for _, y in data)
        asean_only = src[0] == "asean"
        pts, wp = [], []
        for a in sorted({a for a, _ in data}):
            if asean_only and a not in SEA:
                continue
            if asean_only:   # ASEAN-only series: pool every economy-year since 1995 for the line
                for (aa, y), v in data.items():
                    if aa == a and (a, y) in gdp:
                        tv = transform(kind, v)
                        if tv is not None:
                            pts.append((math.log(gdp[(a, y)]), tv))
                continue
            L = latest(data, a, ylast, ylast - WINDOW + 1)
            if not L or (a, L[0]) not in gdp:
                continue
            tv = transform(kind, L[1])
            if tv is None:
                continue
            g = math.log(gdp[(a, L[0])])
            pts.append((g, tv))
            wp.append([round(gdp[(a, L[0])]), round(L[1], 3), a])
        f = fit(pts)
        if not f:
            print("  too few points:", iid, len(pts))
            continue
        gs = sorted(p[0] for p in pts)
        lo, hi = gs[max(0, int(0.02 * len(gs)))], gs[min(len(gs) - 1, int(0.98 * len(gs)))]
        curve = []
        for i in range(31):
            g = lo + (hi - lo) * i / 30
            yv = pred(f, g)
            if kind == "log":
                yv = math.exp(yv)
            elif kind == "log1p":
                yv = math.expm1(yv)
            curve.append([round(math.exp(g)), round(yv, 3)])
        inds[iid] = {"name": name, "unit": unit, "dir": d, "transform": kind, "signal": sig,
                     "bench": "asean" if asean_only else "world", "source": src[0], "n": f["n"],
                     "latest_year": ylast, "curve": curve}
        if not asean_only:
            world[iid] = wp
        for a in SEA:
            rec = {}
            for tag, yh in (("now", ylast), ("then", ylast - 10)):
                L = latest(data, a, yh, yh - (WINDOW - 1 if tag == "now" else 4))
                if not L or (a, L[0]) not in gdp:
                    continue
                tv = transform(kind, L[1])
                if tv is None:
                    continue
                g = math.log(gdp[(a, L[0])])
                z = (tv - pred(f, g)) / f["sd"] if f["sd"] else 0.0
                z = max(-ZCAP, min(ZCAP, z)) * d
                exp_v = pred(f, g)
                exp_v = math.exp(exp_v) if kind == "log" else math.expm1(exp_v) if kind == "log1p" else exp_v
                rec[tag] = {"y": L[0], "v": round(L[1], 3), "g": round(gdp[(a, L[0])]), "exp": round(exp_v, 3), "z": round(z, 2),
                            "stale": ylast - L[0] > STALE}
            if rec:
                zt[(iid, a)] = rec

    econ = {}
    for a in SEA:
        gy = latest(gdp, a, 2100, 1990)
        e = {"gdp_pc": round(gy[1]) if gy else None, "gdp_year": gy[0] if gy else None, "ind": {}, "branches": {}}
        for code, name, unit, d in SYMPTOM:
            L = latest(sym[code], a, 2100, 2015)
            if L:
                e.setdefault("symptom", {})[code] = {"y": L[0], "v": round(L[1], 2)}
        for iid in inds:
            if (iid, a) in zt:
                e["ind"][iid] = zt[(iid, a)]
        for bid, bname, hrv, prop, members in BRANCHES:
            now = [e["ind"][i]["now"]["z"] for i in members if i in e["ind"] and "now" in e["ind"][i]]
            then = [e["ind"][i]["then"]["z"] for i in members if i in e["ind"] and "then" in e["ind"][i]]
            b = {"n": len(now), "of": len([i for i in members if i in inds])}
            if len(now) >= 2:
                b["score"] = round(sum(now) / len(now), 2)
                b["worst"] = min((i for i in members if i in e["ind"] and "now" in e["ind"][i]), key=lambda i: e["ind"][i]["now"]["z"])
                b["best"] = max((i for i in members if i in e["ind"] and "now" in e["ind"][i]), key=lambda i: e["ind"][i]["now"]["z"])
            if len(then) >= 2:
                b["score_then"] = round(sum(then) / len(then), 2)
            e["branches"][bid] = b
        ranked = sorted(((b["score"], k) for k, b in e["branches"].items() if "score" in b))
        scored = len(ranked)
        if scored < 5:
            e["call"] = {"status": "thin", "first": None}
        else:
            s1, k1 = ranked[0]
            s2, k2 = ranked[1]
            if s1 > BIND:
                st = "none"
            elif s2 <= BIND and s2 - s1 < MARGIN:
                st = "close"
            else:
                st = "clear"
            e["call"] = {"status": st, "first": k1, "second": k2, "margin": round(s2 - s1, 2)}
        econ[a] = e

    out = {
        "method": {"window": WINDOW, "stale": STALE, "zcap": ZCAP, "bind": BIND, "margin": MARGIN,
                   "benchmark": "Cross-country line on log GDP per head (PPP, constant 2021 $): quadratic where 40+ economies, "
                                "latest value in the last 10 years per economy; residuals scaled by a robust SD."},
        "es_names": ES_NAMES,
        "branches": [{"id": b[0], "name": b[1], "hrv": b[2], "prop": b[3], "ind": [i for i in b[4] if i in inds]} for b in BRANCHES],
        "symptom": [{"id": s[0], "name": s[1], "unit": s[2]} for s in SYMPTOM],
        "indicators": inds,
        "world": world,
        "economies": econ,
        "generated": time.strftime("%Y-%m-%d"),
    }
    with open(OUT, "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print("wrote", OUT, os.path.getsize(OUT), "bytes")
    for a in SEA:
        c = econ[a]["call"]
        print(a, c, {k: v.get("score") for k, v in econ[a]["branches"].items()})


if __name__ == "__main__":
    main()
