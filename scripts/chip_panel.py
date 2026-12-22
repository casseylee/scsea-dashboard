# Fragmentation of the semiconductor trade, and what it means for Southeast Asia
# (annual bilateral UN Comtrade data, HS as reported, 50 economies from 2010).
# The bloc tests and the gravity benchmark follow the approach of the MyEcons
# semiconductor page (myecons.com), which centres on Malaysia; the data, the bloc
# list, the distances and the estimates here are SEASC's own.
#
#   data/chip_frag.json
#   blocs      which side each economy is on, under three definitions
#   shares     % of trade within and between sides, by year
#   pooled     change in trade between sides, 2019-21 and 2022 on, against 2010-18
#   event      the same year by year (2017 = 0)
#   region     Southeast Asia as a region: trade with the US, China and itself
#   economy    each Southeast Asian economy: trade with the US and with China
#   sides      each economy's suppliers and buyers by side, by year
#   gravity    distance effects, actual / predicted links, supplier strength
#
# Published values are derived only: shares, ratios and estimates; no trade values.
# Needs COMTRADE_API_KEY; without it, or if too little data arrives, the old file is kept.
import json, math, os, sys, time, urllib.error, urllib.parse, urllib.request, warnings
from collections import defaultdict
from datetime import date

import numpy as np
import pandas as pd

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data") + "/"
KEY = os.environ.get("COMTRADE_API_KEY", "").strip()
START, BASE, CAP = 2010, 2017, 100000

# economy -> (Comtrade code, latitude, longitude of the main city, official or widely used languages)
ECON = {
    "MYS": (458, 3.14, 101.69, "ms en zh"), "SGP": (702, 1.35, 103.82, "en zh ms"), "THA": (764, 13.76, 100.50, "th"), "IDN": (360, -6.21, 106.85, "id"),
    "PHL": (608, 14.60, 120.98, "en tl"), "VNM": (704, 10.82, 106.63, "vi"), "KHM": (116, 11.56, 104.92, "km"), "CHN": (156, 31.23, 121.47, "zh"),
    "HKG": (344, 22.32, 114.17, "zh en"), "TWN": (490, 25.03, 121.57, "zh"), "JPN": (392, 35.68, 139.69, "ja"), "KOR": (410, 37.57, 126.98, "ko"),
    "IND": (699, 19.08, 72.88, "en hi"), "USA": (842, 40.71, -74.01, "en"), "CAN": (124, 43.65, -79.38, "en fr"), "MEX": (484, 19.43, -99.13, "es"),
    "BRA": (76, -23.55, -46.63, "pt"), "CRI": (188, 9.93, -84.08, "es"), "CHL": (152, -33.45, -70.67, "es"), "ARG": (32, -34.60, -58.38, "es"),
    "DEU": (276, 50.11, 8.68, "de"), "FRA": (251, 48.86, 2.35, "fr"), "ITA": (381, 45.46, 9.19, "it"), "NLD": (528, 52.37, 4.90, "nl"),
    "BEL": (56, 50.85, 4.35, "nl fr"), "IRL": (372, 53.35, -6.26, "en"), "GBR": (826, 51.51, -0.13, "en"), "ESP": (724, 40.42, -3.70, "es"),
    "POL": (616, 52.23, 21.01, "pl"), "CZE": (203, 50.08, 14.44, "cs"), "HUN": (348, 47.50, 19.04, "hu"), "AUT": (40, 48.21, 16.37, "de"),
    "CHE": (757, 47.38, 8.54, "de fr it"), "SWE": (752, 59.33, 18.07, "sv"), "FIN": (246, 60.17, 24.94, "fi sv"), "DNK": (208, 55.68, 12.57, "da"),
    "SVK": (703, 48.15, 17.11, "sk"), "ROU": (642, 44.43, 26.10, "ro"), "MLT": (470, 35.90, 14.51, "mt en"), "NOR": (579, 59.91, 10.75, "no"),
    "PRT": (620, 38.72, -9.14, "pt"), "ISR": (376, 32.09, 34.78, "he"), "TUR": (792, 41.01, 28.98, "tr"), "ARE": (784, 25.20, 55.27, "ar"),
    "SAU": (682, 24.71, 46.68, "ar"), "MAR": (504, 33.57, -7.59, "ar fr"), "ZAF": (710, -26.20, 28.05, "en"), "AUS": (36, -33.87, 151.21, "en"),
    "NZL": (554, -36.85, 174.76, "en"), "RUS": (643, 55.76, 37.62, "ru"),
}
ALIAS = {380: 381, 250: 251, 356: 699, 840: 842, 756: 757, 578: 579}      # some economies appear under two codes
ISO = {v[0]: k for k, v in ECON.items()}
BORDER = """MYS-SGP MYS-THA MYS-IDN THA-KHM VNM-KHM VNM-CHN CHN-HKG CHN-IND CHN-RUS USA-CAN USA-MEX BRA-ARG CHL-ARG DEU-FRA DEU-NLD DEU-BEL DEU-POL
DEU-CZE DEU-AUT DEU-CHE DEU-DNK FRA-BEL FRA-ESP FRA-ITA FRA-CHE ITA-CHE ITA-AUT NLD-BEL IRL-GBR ESP-PRT POL-CZE POL-SVK POL-RUS CZE-AUT CZE-SVK HUN-AUT
HUN-SVK HUN-ROU AUT-CHE AUT-SVK SWE-NOR SWE-FIN FIN-NOR FIN-RUS NOR-RUS ARE-SAU ESP-MAR""".split()
SEA = ["IDN", "KHM", "MYS", "PHL", "SGP", "THA", "VNM"]

_comp = ["8532", "8533", "8534", "847330", "847170", "847193", "851770", "851771", "851779", "851790", "852990"]
_sub = ["847170", "847193", "851770", "851771", "851779", "851790"]
STAGES = {     # as in the electronics chain of tech_flows.py: codes added, codes taken out
    "equip": ("Wafers and chip-making machines", ["381800", "8486"], []),
    "chips": ("Chips", ["8542", "854110", "854121", "854129", "854130", "854160", "854190", "852351", "852352", "852359"], []),
    "comp": ("Boards and components", _comp, []),
    "final": ("Computers, phones and network gear", ["8471", "8517", "8528"], _sub),
}
CODES = sorted({c for _, a, b in STAGES.values() for c in a + b})

# ---- sides, checked 2026-12-22 ----
EU = "DEU FRA ITA NLD BEL IRL ESP POL CZE HUN AUT SWE FIN DNK SVK ROU MLT PRT".split()
# Pax Silica: signatories, EU members through the EU, Taiwan as a participant (Canada only observes)
PAX = set("USA JPN KOR SGP PHL IND AUS GBR ISR ARE NOR CRI CHL ARG TWN".split() + EU)
# World AI Cooperation Organization: signatories of July 2026 (Vietnam on 31 July, per China's foreign ministry), Hong Kong with China
WAICO = set("CHN HKG MYS IDN KHM VNM BRA ZAF RUS".split())
# UN General Assembly voting, 2020 on, as classed by MyEcons
WEST = set("ARG AUS AUT BEL CAN CHE CZE DEU DNK ESP FIN FRA GBR HUN IRL ISR ITA JPN KOR MLT NLD NOR NZL POL PRT ROU SVK SWE TUR USA TWN".split())
TECH = {c: "pax" if c in PAX else "waico" if c in WAICO else "neither" for c in ECON}
CN = {"CHN", "HKG"}


def http(url, headers=None, timeout=240):
    req = urllib.request.Request(url, headers={"User-Agent": "seasc-dashboard-bot", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


calls = 0
def comtrade(**params):
    global calls
    q = {"partner2Code": 0, "customsCode": "C00", "motCode": 0, "includeDesc": "false", **params}
    url = "https://comtradeapi.un.org/data/v1/get/C/A/HS?" + urllib.parse.urlencode(q)
    for attempt in range(5):
        try:
            calls += 1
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


def fetch(years):
    """(year, flow, reporter, partner) -> {code: value}"""
    out = defaultdict(lambda: defaultdict(float))
    who = sorted(set(ISO) | set(ALIAS))
    def ask(y, fl, codes):
        rows = comtrade(reporterCode=",".join(str(c) for c in who if c != 490), partnerCode=",".join(map(str, who)), period=str(y), flowCode=fl, cmdCode=",".join(codes))
        if len(rows) >= CAP:       # the answer was cut off: ask again in two halves
            h = len(codes) // 2
            return ask(y, fl, codes[:h]) + ask(y, fl, codes[h:])
        return rows
    for y in years:
        for fl in "MX":
            rows = ask(y, fl, CODES)
            print(f"  {y} {fl}: {len(rows)} rows")
            for r in rows:
                a, b = (ISO.get(ALIAS.get(r[k], r[k])) for k in ("reporterCode", "partnerCode"))
                v = r.get("primaryValue") or 0
                if a and b and a != b and v > 0 and r.get("flowCode") == fl:
                    out[(y, fl, a, b)][str(r["cmdCode"])] += float(v)
    return out


def build(raw, years):
    """one row per exporter, importer, year: v_<stage>. An importer that reported in nearly every
    year is measured by its own imports; one with longer gaps (and Taiwan) by its partners' exports
    in every year, so that a change of source never looks like a change in trade. A pair whose
    source did not report that year is missing, not zero."""
    rep = {(y, fl, a) for (y, fl, a, _) in raw}
    years = [y for y in years if sum((y, "M", c) in rep for c in ECON) >= 0.7 * len(ECON)]
    gaps = {c: [y for y in years if (y, "M", c) not in rep] for c in ECON}
    mirror = sorted(c for c in ECON if len(gaps[c]) > 1)
    print("years", years[0], "to", years[-1], "| measured by partners' exports:", mirror, "| single gaps:", {c: g for c, g in gaps.items() if len(g) == 1})
    def val(d, plus, minus):
        return max(sum(d.get(c, 0) for c in plus) - sum(d.get(c, 0) for c in minus), 0.0)
    rows = []
    for y in years:
        for i in ECON:
            for j in ECON:
                if i == j: continue
                k, src = ((y, "X", i, j), (y, "X", i)) if j in mirror else ((y, "M", j, i), (y, "M", j))
                if src not in rep: continue
                d = raw.get(k, {})
                rows.append((i, j, y, *[val(d, p, m) for _, p, m in STAGES.values()]))
    P = pd.DataFrame(rows, columns=["i", "j", "y", *STAGES])
    P["all"] = P[list(STAGES)].sum(axis=1)
    return P, years, mirror


# ---- estimation ----
def est(P, stage, X, extra=""):
    """PPML with exporter-year, importer-year and pair effects; X = {name: 0/1 column}; clustered by pair"""
    import pyfixest as pf
    d = P[["i", "j", "y"]].copy()
    d["v"] = P[stage] / P[stage].mean()
    keep = []
    for k, x in X.items():
        x = np.asarray(x, float)
        if x.any():
            d[k] = x; keep.append(k)
    d["ey"], d["iy"], d["pr"] = d.i + d.y.astype(str), d.j + d.y.astype(str), d.i + d.j
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m = pf.fepois("v ~ " + " + ".join(keep) + (" | ey + iy + pr" if not extra else extra), data=d, vcov={"CRV1": "pr"})
    b, s, p = m.coef(), m.se(), m.pvalue()
    return {k: {"b": round(float(b[k]), 4), "se": round(float(s[k]), 4), "p": round(float(p[k]), 4)} for k in keep if k in b.index and np.isfinite(b[k])}


PER = {"p1": lambda y: (y >= 2019) & (y <= 2021), "p2": lambda y: y >= 2022}


def by_period(P, G):
    return {f"{g}_{p}": x & f(P.y) for g, x in G.items() for p, f in PER.items()}


def groups(P, tech=TECH):
    ti, tj = P.i.map(tech), P.j.map(tech)
    two = lambda a, b: ((ti == a) & (tj == b)) | ((ti == b) & (tj == a))
    wi, wj = P.i.isin(WEST), P.j.isin(WEST)
    us = ((P.i == "USA") & P.j.isin(CN)) | ((P.j == "USA") & P.i.isin(CN))
    return {"tech": {"pw": two("pax", "waico"), "pn": two("pax", "neither"), "wn": two("waico", "neither")},
            "un": {"between": wi != wj}, "uscn": {"between": us}}


def fragmentation(P, years, stages):
    G = groups(P); us = G["uscn"]["between"]; sea = P.i.isin(SEA) | P.j.isin(SEA)
    shares, pooled, event = {}, {}, {}
    for s in stages:
        tot = P.groupby("y")[s].sum()
        sh = lambda x: [round(float(v), 2) for v in (100 * P[s].where(x, 0).groupby(P.y).sum() / tot)]
        ti, tj = P.i.map(TECH), P.j.map(TECH)
        shares[s] = {"pw": sh(G["tech"]["pw"]), "pax": sh((ti == "pax") & (tj == "pax")), "waico": sh((ti == "waico") & (tj == "waico")),
                     "neither": sh((ti == "neither") | (tj == "neither")), "un": sh(G["un"]["between"]), "uscn": sh(us)}
        q = {d: est(P, s, by_period(P, g)) for d, g in G.items()}
        q["tech_no_uscn"] = est(P, s, by_period(P, {**G["tech"], "us": us}))        # the US-China pair set apart
        alt = groups(P, {**TECH, "VNM": "neither"})["tech"]
        q["tech_vnm_neither"] = est(P, s, by_period(P, alt))
        t = G["tech"]                                                              # cross-side trade with and without a Southeast Asian partner
        q["tech_sea"] = est(P, s, by_period(P, {"pw_sea": t["pw"] & sea, "pw_rest": t["pw"] & ~sea & ~us, "us": us, "pn": t["pn"], "wn": t["wn"]}))
        pooled[s] = q
        ev = lambda g: est(P, s, {f"{k}_{y}": x & (P.y == y) for k, x in g.items() for y in years if y != BASE})
        pick = lambda r, k: [[y, 0, 0] if y == BASE else [y, r[f"{k}_{y}"]["b"], r[f"{k}_{y}"]["se"]] for y in years if y == BASE or f"{k}_{y}" in r]
        event[s] = {"tech": pick(ev(G["tech"]), "pw"), "un": pick(ev(G["un"]), "between"), "uscn": pick(ev(G["uscn"]), "between")}
        e = ev({"pw_sea": t["pw"] & sea, "pw_rest": t["pw"] & ~sea & ~us, "us": us, "pn": t["pn"], "wn": t["wn"]})
        event[s]["sea"], event[s]["rest"] = pick(e, "pw_sea"), pick(e, "pw_rest")
        print("  fragmentation", s, {k: v["b"] for k, v in q["tech"].items() if k.startswith("pw")})
    return shares, pooled, event


def links(P, members):
    """trade of a group with the US, with China (incl. Hong Kong) and within itself"""
    a, b = P.i.isin(members), P.j.isin(members)
    G = {"to_us": a & (P.j == "USA"), "from_us": b & (P.i == "USA"), "to_cn": a & P.j.isin(CN), "from_cn": b & P.i.isin(CN)}
    if len(members) > 1: G["within"] = a & b
    return G


def region(P, years, stages):
    us = groups(P)["uscn"]["between"]
    out = {}
    for s in stages:
        G = {**links(P, SEA), "us": us}
        e = est(P, s, {f"{k}_{y}": x & (P.y == y) for k, x in G.items() for y in years if y != BASE})
        out[s] = {"pooled": est(P, s, by_period(P, G)),
                  "event": {k: [[y, 0, 0] if y == BASE else [y, e[f"{k}_{y}"]["b"], e[f"{k}_{y}"]["se"]] for y in years if y == BASE or f"{k}_{y}" in e] for k in G if k != "us"}}
        print("  region", s, {k: v["b"] for k, v in out[s]["pooled"].items() if k.endswith("p2")})
    return out


def economy(P, stages, pool=24):
    """The same four links for one economy at a time. One economy's link with the US is a single pair,
    so clustered standard errors are not reliable; instead its change is ranked against the changes
    of the other large traders at that stage, each estimated in the same way (a placebo test)."""
    us = groups(P)["uscn"]["between"]
    out = {}
    for s in stages:
        size = (P.groupby("i")[s].sum() + P.groupby("j")[s].sum()).drop(["USA", "CHN", "HKG"]).sort_values(ascending=False)
        who = list(dict.fromkeys(list(size.index[:pool]) + SEA)); est_ = {}
        for c in who:
            try:
                r = est(P, s, by_period(P, {**links(P, [c]), "us": us}))
            except Exception as e:
                print("   ", s, c, type(e).__name__, str(e)[:120]); continue
            est_[c] = {k: v for k, v in r.items() if not k.startswith("us_")}
        out[s] = {}
        for c in SEA:
            if c not in est_: continue
            q = {}
            for k, v in est_[c].items():
                o = [est_[z][k]["b"] for z in size.index[:pool] if z != c and z in est_ and k in est_[z]]
                if len(o) >= 15:
                    q[k] = {"b": v["b"], "rank": 1 + sum(x > v["b"] for x in o), "of": len(o) + 1}
            out[s][c] = q
        print("  economies", s, len(est_))
    return out


def sides(P, years, stages):
    """each economy's suppliers (m) and buyers (x) by side, % by year"""
    lab = {"us": lambda o: o == "USA", "cn": lambda o: o.isin(CN), "pax": lambda o: o.map(TECH).eq("pax") & (o != "USA") & ~o.isin(SEA),
           "sea": lambda o: o.isin(SEA)}
    out = {}
    for s in stages:
        out[s] = {}
        for c in SEA:
            r = {}
            for d, me, o in (("m", "j", "i"), ("x", "i", "j")):
                q = P[P[me] == c]; t = q.groupby("y")[s].sum()
                if (t > 0).sum() < 5 or t.sum() < 5e-4 * P[s].sum(): continue
                r[d] = {k: [None if not t.get(y) else round(100 * float(q.loc[f(q[o]) & (q.y == y), s].sum() / t[y]), 1) for y in years] for k, f in lab.items()}
            if r: out[s][c] = r
    return out


def km(a, b):
    (la, lo), (lb, lp) = ECON[a][1:3], ECON[b][1:3]
    p, q = math.radians(la), math.radians(lb)
    h = math.sin((q - p) / 2) ** 2 + math.cos(p) * math.cos(q) * math.sin(math.radians(lp - lo) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def gravity(P, years, stages):
    """what size, distance, a shared border and a shared language predict"""
    bd = {tuple(x.split("-")) for x in BORDER}; bd |= {(b, a) for a, b in bd}
    Z = P[["i", "j"]].drop_duplicates()
    cov = {(a, b): (math.log(km(a, b)), float((a, b) in bd), float(bool(set(ECON[a][3].split()) & set(ECON[b][3].split())))) for a, b in zip(Z.i, Z.j)}
    C = np.array([cov[k] for k in zip(P.i, P.j)])
    n, ix, last = len(ECON), {c: k for k, c in enumerate(ECON)}, years[-3:]
    out = {}
    for s in stages:
        co = est(P, s, {"ldist": C[:, 0], "border": C[:, 1], "lang": C[:, 2]}, extra=" | ey + iy")
        phi = np.exp(C @ np.array([co[k]["b"] for k in ("ldist", "border", "lang")]))
        pred, strength = np.full(len(P), np.nan), {}
        for y in years:           # with the coefficients given, the exporter and importer effects solve row and column totals
            w = (P.y == y).to_numpy(); i, j = P.i[w].map(ix).to_numpy(), P.j[w].map(ix).to_numpy(); v = P[s].to_numpy()[w]
            F, V = np.zeros((n, n)), np.zeros((n, n)); F[i, j] = phi[w]; V[i, j] = v
            a, b = np.ones(n), np.ones(n)
            for _ in range(2000):
                a0 = a
                a = np.divide(V.sum(1), F @ b, out=np.zeros(n), where=F @ b > 0); b = np.divide(V.sum(0), F.T @ a, out=np.zeros(n), where=F.T @ a > 0)
                if np.allclose(a, a0, rtol=1e-9, atol=0): break
            pred[w] = a[i] * F[i, j] * b[j]
            strength[y] = 100 * a / a.sum()
        w = P.y.isin(last); q = pd.DataFrame({"i": P.i[w], "j": P.j[w], "v": P[s][w], "p": pred[w]}).groupby(["i", "j"]).sum()
        tot = q.v.sum(); ratio = {}
        for c in SEA:
            r = {}
            for d, lev in (("x", 0), ("m", 1)):
                z = q.xs(c, level=lev); z = z[(z.p > 0)].sort_values("p", ascending=False).head(12)
                if z.v.sum() > 2e-4 * tot: r[d] = [[o, round(float(z.v[o] / z.p[o]), 2)] for o in z.index]
            if r: ratio[c] = r
        out[s] = {"coef": co, "ratio": ratio, "strength": {c: [round(float(strength[y][ix[c]]), 3) for y in years] for c in SEA + ["CHN", "TWN", "KOR", "JPN", "USA"]}}
        print("  gravity", s, {k: v["b"] for k, v in co.items()})
    return out, last


def analyse(P, years, mirror):
    S = [*STAGES, "all"]
    shares, pooled, event = fragmentation(P, years, S)
    grav, last = gravity(P, years, S)
    return {"years": years, "base": BASE, "stages": {**{k: v[0] for k, v in STAGES.items()}, "all": "Whole chain"}, "economies": len(ECON), "mirrored": mirror,
            "blocs": {"tech": TECH, "un": {c: "west" if c in WEST else "south" for c in ECON}, "checked": "2026-12-22"},
            "shares": shares, "pooled": pooled, "event": event, "region": region(P, years, S), "economy": economy(P, S), "sides": sides(P, years, S), "gravity": grav, "gravity_years": last}


def main():
    if not KEY:
        print("COMTRADE_API_KEY is not set; keeping the old data/chip_frag.json.")
        return
    years = list(range(START, date.today().year))
    P, years, mirror = build(fetch(years), years)
    if len(years) < 12 or P.i.nunique() < 45 or years[-1] < 2024:
        sys.exit("Too little data; keeping the old file.")
    out = {"updated": date.today().isoformat(), **analyse(P, years, mirror), "calls": calls,
           "note": "b = log change; percentage = 100 x (exp(b) - 1). p1 = 2019-21, p2 = 2022 on, both against 2010-18. PPML with exporter-year, importer-year and pair effects, "
                   "standard errors clustered by pair. economy: rank of the change among the largest traders (1 = largest rise). Method after MyEcons (myecons.com). Derived results only."}
    json.dump(out, open(D + "chip_frag.json", "w"), separators=(",", ":"))
    print("written; Comtrade calls:", calls)


if __name__ == "__main__":
    main()
