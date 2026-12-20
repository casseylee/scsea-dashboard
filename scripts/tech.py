"""Technology and structural change: where each economy sits in the value chains of
electronics and ICT, automation, the energy transition and AI hardware, plus the
cycles and super-cycles of those industries.

Two parts:
  1. UN Comtrade, HS 6-digit (as reported), exports and imports with the world for a
     basket of technology products, each tagged with a stage of the chain:
       raw   raw materials the technology needs (nickel, tin, copper, bauxite, rare earths, silicon)
       part  parts and components (intermediate goods in BEC terms)
       cap   finished capital goods (machines, computers, network gear, robots)
       cons  finished consumer goods (phones, TVs, electric cars)
     Needs COMTRADE_API_KEY; without it this part is skipped and the old files are kept.
     Only derived indicators are published (shares, ratios, indices), never raw records.
  2. Cycles: Christiano-Fitzgerald band-pass filter on
       - world and each economy's real ICT goods exports (Comtrade, deflated by the
         World Bank MUV index), 1989 on: short cycle 2-8 years, longer swings 8-30 years
       - real metal prices from the World Bank Pink Sheet (CC BY 4.0), 1960 on:
         short cycle 2-8 years, super-cycle 20-70 years (Erten and Ocampo 2013)

Writes:
  data/tech_trade.csv    country,year,item,xw,xs,ms,ntr,rca,xidx
  data/tech_cycles.csv   series,country,year,log,short,long
  data/tech_cycles.json  turning points, amplitudes, synchronisation
  data/tech_series.csv   TEC.* indicators, merged into series.csv for the break tests
  data/tech_meta.json    basket, coverage and notes
"""
import csv, json, math, os, re, sys, time, urllib.parse, urllib.request
from collections import defaultdict
from datetime import date
from io import BytesIO

import numpy as np
import pandas as pd
from statsmodels.tsa.filters.cf_filter import cffilter

D = "data/"
KEY = os.environ.get("COMTRADE_API_KEY", "").strip()
M49 = {"BRN": 96, "KHM": 116, "IDN": 360, "LAO": 418, "MYS": 458, "MMR": 104,
       "PHL": 608, "SGP": 702, "THA": 764, "TLS": 626, "VNM": 704}
ISO = {v: k for k, v in M49.items()}
FIRST, LAST = 1989, date.today().year - 1
YEARS = list(range(FIRST, LAST + 1))
BIG6 = ["IDN", "MYS", "PHL", "SGP", "THA", "VNM"]
NOT_COUNTRY = {0, 97, 492, 899, 838, 839, 568, 577, 636, 637, 527, 473, 290, 697}

# item: (label, family, stage, codes added, codes subtracted, first usable year)
# Codes are HS as reported; where a code changed between HS versions both old and new
# codes are listed (a reporter uses one version a year, so they never overlap).
BASKET = {
    # electronics and ICT
    # Semiconductors follow the SIA (2019) HS list used by the OECD (2024, "Chips, nodes and wafers", Annex A)
    "ic":      ("Integrated circuits (chips)", "ict", "part", ["8542"], [], FIRST),
    "chip_logic": ("Processors and controllers (logic chips)", "ict", "part", ["854231"], [], 2007),
    "chip_mem":   ("Memory chips", "ict", "part", ["854232"], [], 2007),
    "chip_amp":   ("Amplifiers (analog chips)", "ict", "part", ["854233"], [], 2007),
    "chip_oth":   ("Other integrated circuits", "ict", "part", ["854239"], [], 2007),
    "chip_part":  ("Parts of integrated circuits", "ict", "part", ["854290"], [], FIRST),
    "semi":    ("Diodes, transistors and other discrete semiconductors", "ict", "part", ["854110", "854121", "854129", "854130", "854160", "854190"], [], FIRST),
    "memcard": ("Flash storage, smart cards, semiconductor media", "ict", "part", ["852351", "852352", "852359"], [], 2007),
    "epart":   ("Printed circuits, capacitors, resistors", "ict", "part", ["8532", "8533", "8534"], [], FIRST),
    "cpart":   ("Computer parts", "ict", "part", ["847330"], [], FIRST),
    "hdd":     ("Storage units (hard disks)", "ict", "part", ["847170", "847193"], [], FIRST),
    "tpart":   ("Telecom and TV parts", "ict", "part", ["851770", "851771", "851779", "851790", "852990"], [], FIRST),
    "comp":    ("Computers and servers", "ict", "cap", ["8471"], ["847170", "847193"], FIRST),
    "net":     ("Telephone and network equipment", "ict", "cap", ["8517"], ["851712", "851713", "851714", "851770", "851771", "851779", "851790"], FIRST),
    "phone":   ("Mobile phones", "ict", "cons", ["851712", "851713", "851714", "852520"], [], FIRST),
    "tv":      ("TVs and monitors", "ict", "cons", ["8528"], [], FIRST),
    # semiconductor supply chain, segments and HS lists of OECD (2025), "Mapping the semiconductor value chain", Annex D
    "sc_raw":    ("Chip raw materials", "chip", "raw", ["252800", "280421", "280429", "280461", "280480", "281000", "281212", "282560", "283325", "284011", "284019", "284920", "285000", "811292", "811299"], [], FIRST),
    "sc_gas":    ("Argon and other noble gases", "chip", "raw", ["280421", "280429"], [], FIRST),
    "sc_gage":   ("Gallium, germanium and related metals", "chip", "raw", ["811292", "811299", "282560"], [], FIRST),
    "sc_fabin":  ("Wafer-fabrication inputs (photographic plates and goods)", "chip", "part", ["370130", "370199", "370790"], [], FIRST),
    "wafer":     ("Silicon wafers", "chip", "part", ["381800"], [], FIRST),
    "sc_optic":  ("Foundry optics (lenses, filters, polarising sheets)", "chip", "part", ["900120", "900190", "900219", "900220", "900290"], [], FIRST),
    "sc_inspect": ("Electron microscopes and chip inspection instruments", "chip", "cap", ["901210", "901290", "903141"], [], FIRST),
    "sc_equip":  ("Chip manufacturing equipment", "chip", "cap", ["841459", "841950", "842129", "842139", "842199", "848610", "848620", "848630", "848640", "848690", "900699", "903082", "903084", "903300"], [], 2007),
    "sc_front":  ("Wafer and chip fabrication machines", "chip", "cap", ["848610", "848620"], [], 2007),
    "sc_back":   ("Mask, assembly and handling machines; parts", "chip", "cap", ["848640", "848690"], [], 2007),
    "sc_test":   ("Wafer and chip test instruments", "chip", "cap", ["903082"], [], FIRST),
    # automation
    "robot":   ("Industrial robots", "auto", "cap", ["847950"], [], 1996),
    "mtool":   ("Machine tools", "auto", "cap", ["8456", "8457", "8458", "8459", "8460", "8461", "8462", "8463"], [], FIRST),
    "semieq":  ("Chip-making machines", "auto", "cap", ["8486"], [], 2007),
    # energy transition
    "solar":   ("Solar cells and modules", "energy", "cap", ["854140", "854142", "854143"], [], FIRST),
    "battery": ("Lithium-ion batteries", "energy", "part", ["850760"], [], 2012),
    "ev":      ("Electric and plug-in hybrid cars", "energy", "cons", ["870360", "870370", "870380"], [], 2017),
    # AI and data-centre hardware
    "server":  ("Servers and processing units", "ai", "cap", ["847150", "847191"], [], FIRST),
    "switch":  ("Network switches and routers", "ai", "cap", ["851762"], [], 2007),
    # raw materials
    "nickel":  ("Nickel ore, matte and metal, ferronickel", "raw", "raw", ["2604", "7501", "7502", "720260"], [], FIRST),
    "tin":     ("Tin ore and metal", "raw", "raw", ["2609", "8001"], [], FIRST),
    "copper":  ("Copper ore and refined copper", "raw", "raw", ["2603", "7403"], [], FIRST),
    "bauxite": ("Bauxite and alumina", "raw", "raw", ["2606", "281820"], [], FIRST),
    "rare":    ("Rare earths", "raw", "raw", ["280530", "2846"], [], FIRST),
    "silicon": ("Silicon", "raw", "raw", ["280461", "280469"], [], FIRST),
}
# Aggregates shown on the page (sums of items)
# Sub-items already counted inside another item (the chip types sit inside "ic")
SUB = {"chip_logic", "chip_mem", "chip_amp", "chip_oth", "chip_part", "sc_gas", "sc_gage", "sc_front", "sc_back", "sc_test"}
TOP = {k: v for k, v in BASKET.items() if k not in SUB}
GROUPS = {
    "ict":       [k for k, v in TOP.items() if v[1] == "ict"],
    "ict_part":  [k for k, v in TOP.items() if v[1] == "ict" and v[2] == "part"],
    "chips":     ["ic", "semi", "memcard"],
    "ict_cap":   [k for k, v in TOP.items() if v[1] == "ict" and v[2] == "cap"],
    "ict_cons":  [k for k, v in TOP.items() if v[1] == "ict" and v[2] == "cons"],
    "ict_final": [k for k, v in TOP.items() if v[1] == "ict" and v[2] in ("cap", "cons")],
}
GROUP_LABEL = {"chips": "Semiconductors (SIA/OECD list)", "ict": "All electronics and ICT goods", "ict_part": "Electronics parts and components",
               "ict_cap": "Electronics capital goods", "ict_cons": "Electronics consumer goods",
               "ict_final": "Finished electronics (capital and consumer)"}
CODES = sorted({c for v in BASKET.values() for c in v[3] + v[4]})


def http(url, headers=None, timeout=180):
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
            data = js.get("data") or []
            if len(data) >= 100000:
                print("  WARNING: hit the 100,000-record cap; results may be truncated")
            return data
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                sys.exit("Comtrade refused the key (401/403); check the COMTRADE_API_KEY secret.")
            wait = 60 if e.code == 429 else 10 * (attempt + 1)
            print(f"  HTTP {e.code}, retry in {wait}s"); time.sleep(wait)
        except Exception as e:
            print(f"  {type(e).__name__}: {e}; retry"); time.sleep(10 * (attempt + 1))
    print("  giving up on this request")
    return []


def val(r):
    return r.get("primaryValue") or r.get("fobvalue") or r.get("cifvalue") or 0


def item_value(raw, key):
    """raw: code -> value for one reporter-year-flow. Returns the item's value or None."""
    lab, fam, stg, plus, minus, y0 = BASKET[key]
    if not any(c in raw for c in plus):
        return None
    v = sum(raw.get(c, 0) for c in plus) - sum(raw.get(c, 0) for c in minus)
    return max(v, 0.0)


# ------------------------------------------------------------------ part 1: Comtrade
def fetch_trade():
    rep = ",".join(str(v) for v in M49.values())
    cmd = ",".join(CODES + ["TOTAL"])
    own = defaultdict(dict)       # (iso, year, flow) -> {code: value}
    wld = defaultdict(lambda: defaultdict(float))   # year -> code -> world exports
    # value and net weight (kg) for records that report both, for unit values
    ownq = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))   # (iso, year) -> code -> [value, kg], exports
    wldq = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))   # year -> code -> [value, kg]
    for i in range(0, len(YEARS), 5):
        ys = YEARS[i:i + 5]
        print("own trade", ys[0], "-", ys[-1])
        for r in comtrade(reporterCode=rep, period=",".join(map(str, ys)), partnerCode=0, flowCode="X,M", cmdCode=cmd):
            c = ISO.get(r.get("reporterCode"))
            if c and r.get("flowCode") in ("X", "M"):
                d = own[(c, int(r["period"]), r["flowCode"])]
                d[str(r["cmdCode"])] = d.get(str(r["cmdCode"]), 0) + val(r)
                kg = r.get("netWgt") or 0
                if r["flowCode"] == "X" and kg > 0 and val(r) > 0:
                    q = ownq[(c, int(r["period"]))][str(r["cmdCode"])]; q[0] += val(r); q[1] += kg
    for i in range(0, len(YEARS), 3):
        ys = YEARS[i:i + 3]
        print("world exports", ys[0], "-", ys[-1])
        for r in comtrade(period=",".join(map(str, ys)), partnerCode=0, flowCode="X", cmdCode=cmd):
            if r.get("reporterCode") in NOT_COUNTRY:
                continue
            wld[int(r["period"])][str(r["cmdCode"])] += val(r)
            kg = r.get("netWgt") or 0
            if kg > 0 and val(r) > 0:
                q = wldq[int(r["period"])][str(r["cmdCode"])]; q[0] += val(r); q[1] += kg
    return own, wld, ownq, wldq


def item_codes(k):
    """HS codes whose unit values describe an item or group (the 'plus' codes; minus codes are ignored)."""
    if k in BASKET:
        return BASKET[k][3]
    return sorted({c for m in GROUPS[k] for c in BASKET[m][3]})


def ruv(oq, wq, k):
    """Relative export unit value: export-weighted geometric mean over HS codes of (own $/kg) / (world $/kg)."""
    num = den = 0.0
    for c in item_codes(k):
        o, w = oq.get(c), wq.get(c)
        if not o or not w or o[1] <= 0 or w[1] <= 0 or o[0] <= 0 or w[0] <= 0:
            continue
        num += o[0] * math.log((o[0] / o[1]) / (w[0] / w[1])); den += o[0]
    return round(math.exp(num / den), 3) if den > 0 else None


def build_trade(own, wld, ownq=None, wldq=None):
    ownq, wldq = ownq or {}, wldq or {}
    keys = list(BASKET) + list(GROUPS)
    def values(raw):
        out = {k: item_value(raw, k) for k in BASKET}
        for g, members in GROUPS.items():
            vs = [out[m] for m in members if out[m] is not None]
            out[g] = sum(vs) if vs else None
        out["TOTAL"] = raw.get("TOTAL")
        return out
    V = {k: values(raw) for k, raw in own.items()}
    W = {y: values(raw) for y, raw in wld.items()}
    # Southeast Asia aggregate: economies reporting that year
    for y in YEARS:
        for f in ("X", "M"):
            parts = [V[(c, y, f)] for c in M49 if (c, y, f) in V]
            if all((c, y, f) in V for c in BIG6):   # the aggregate needs all six large economies
                V[("SEA", y, f)] = {k: (sum(p[k] for p in parts if p.get(k) is not None) if any(p.get(k) is not None for p in parts) else None) for k in keys + ["TOTAL"]}
    rows, cover = [], defaultdict(list)
    base = {}
    for (c, y, f) in sorted(V):
        if f != "X":
            continue
        X, M, w = V[(c, y, "X")], V.get((c, y, "M"), {}), W.get(y, {})
        cover[c].append(y)
        for k in keys:
            y0 = BASKET[k][5] if k in BASKET else FIRST
            if y < y0:
                continue
            x, m = X.get(k), M.get(k)
            if x is None and m is None:
                continue
            x, m = x or 0.0, m or 0.0
            xt, mt, wx, wt = X.get("TOTAL"), M.get("TOTAL"), w.get(k), w.get("TOTAL")
            r = lambda v, n=3: "" if v is None else round(v, n)
            xw = 100 * x / wx if wx else None
            xs = 100 * x / xt if xt else None
            ms = 100 * m / mt if mt else None
            ntr = (x - m) / (x + m) if x + m > 0 else None
            rca = (x / xt) / (wx / wt) if xt and wx and wt else None
            u = ruv(ownq.get((c, y), {}), wldq.get(y, {}), k) if c != "SEA" else None
            rows.append([c, y, k, r(xw), r(xs), r(ms), r(ntr), r(rca, 2), x, "" if u is None else u])
    # export index 2015 = 100 (no dollar values published)
    b = {(row[0], row[2]): row[8] for row in rows if row[1] == 2015}
    for row in rows:
        bb = b.get((row[0], row[2]))
        row[8] = round(100 * row[8] / bb, 1) if bb else ""
    return rows, V, W, {c: [min(v), max(v), len(v)] for c, v in cover.items()}


# ------------------------------------------------------------------ part 2: cycles
def pink_sheet():
    page = http("https://www.worldbank.org/en/research/commodity-markets", timeout=60).decode("utf-8", "ignore")
    url = re.search(r'https://thedocs\.worldbank\.org/[^"\']*CMO-Historical-Data-Annual\.xlsx', page).group(0)
    x = pd.read_excel(BytesIO(http(url, timeout=120)), "Annual Prices (Real)", header=None)
    head = [str(h).strip() for h in x.iloc[6]]
    body = x[pd.to_numeric(x[0], errors="coerce").notna()]
    out = {}
    for name, col in [("nickel", "Nickel"), ("tin", "Tin"), ("copper", "Copper"), ("aluminum", "Aluminum"), ("muv", "MUV Index")]:
        j = head.index(col)
        out[name] = pd.Series(pd.to_numeric(body[j], errors="coerce").values, index=body[0].astype(int)).dropna()
    return out


def decompose(s, short=(2, 8), long=(8, 30)):
    s = s.dropna()
    lg = np.log(s.values)
    a, _ = cffilter(lg, short[0], short[1], drift=True)
    b, _ = cffilter(lg, long[0], long[1], drift=True)
    return pd.DataFrame({"log": lg, "short": a, "long": b}, index=s.index)


def turning(series, min_gap=2):
    """Peaks and troughs of a cyclical component: local extremes with the right sign."""
    v, idx = series.values, list(series.index)
    pk, tr = [], []
    for i in range(1, len(v) - 1):
        if v[i] > v[i - 1] and v[i] >= v[i + 1] and v[i] > 0:
            pk.append(int(idx[i]))
        if v[i] < v[i - 1] and v[i] <= v[i + 1] and v[i] < 0:
            tr.append(int(idx[i]))
    return pk, tr


def cycles(V, W):
    ps = pink_sheet()
    muv = ps.pop("muv")
    rows, summ = [], {"metals": {}, "ict": {}}
    for name, s in ps.items():
        dcp = decompose(s, (2, 8), (20, 70))
        pk, tr = turning(dcp["long"])
        spk, stro = turning(dcp["short"])
        summ["metals"][name] = {"years": [int(dcp.index[0]), int(dcp.index[-1])], "super_peaks": pk, "super_troughs": tr,
                                "short_peaks": spk, "short_troughs": stro,
                                "super_amplitude_pct": round(100 * (np.exp(dcp["long"].max() - dcp["long"].min()) - 1), 0),
                                "latest_super": round(float(dcp["long"].iloc[-1]), 3), "latest_short": round(float(dcp["short"].iloc[-1]), 3)}
        rows += [[name, "WLD", int(y), round(r.log, 4), round(r.short, 4), round(r.long, 4)] for y, r in dcp.iterrows()]
    if W:
        def real(get):
            s = pd.Series({y: get(y) for y in YEARS}).dropna()
            s = s[s > 0]
            return (s / muv.reindex(s.index) * 100).dropna()
        world = real(lambda y: W.get(y, {}).get("ict") if y >= 1994 else None)   # world totals before 1994 miss many reporters
        dw = decompose(world)
        rows += [["ict_x", "WLD", int(y), round(r.log, 4), round(r.short, 4), round(r.long, 4)] for y, r in dw.iterrows()]
        pk, tr = turning(dw["short"]); lpk, ltr = turning(dw["long"])
        summ["ict"]["WLD"] = {"years": [int(dw.index[0]), int(dw.index[-1])], "short_peaks": pk, "short_troughs": tr,
                              "long_peaks": lpk, "long_troughs": ltr}
        gdp = pd.read_csv(D + "series.csv")
        gdp = gdp[gdp.indicator == "NY.GDP.MKTP.KD.ZG"]
        for c in list(M49) + ["SEA"]:
            s = real(lambda y: (V.get((c, y, "X")) or {}).get("ict"))
            if len(s) < 15 or (s.index.to_series().diff() > 1).any():
                continue
            dc = decompose(s)
            rows += [["ict_x", c, int(y), round(r.log, 4), round(r.short, 4), round(r.long, 4)] for y, r in dc.iterrows()]
            j = dc.join(dw, rsuffix="_w", how="inner")
            ent = {"years": [int(dc.index[0]), int(dc.index[-1])], "sync_world": round(float(j["short"].corr(j["short_w"])), 2) if len(j) > 10 else None}
            pk, tr = turning(dc["short"]); ent["short_peaks"], ent["short_troughs"] = pk, tr
            g = gdp[gdp.country == c].set_index("year")["value"].sort_index()
            if len(g) > 20:
                lg = np.log((1 + g / 100).cumprod())
                gc, _ = cffilter(lg.values, 2, 8, drift=True)
                gc = pd.Series(gc, index=lg.index)
                jj = dc[["short"]].join(gc.rename("gdp"), how="inner")
                if len(jj) > 10:
                    ent["sync_gdp"] = round(float(jj["short"].corr(jj["gdp"])), 2)
            sh = [(V.get((c, y, "X")) or {}) for y in YEARS[-3:]]
            sh = [100 * x["ict"] / x["TOTAL"] for x in sh if x.get("ict") and x.get("TOTAL")]
            ent["ict_share_latest"] = round(sum(sh) / len(sh), 1) if sh else None
            summ["ict"][c] = ent
    return rows, summ


# ------------------------------------------------------------------ run
def write(path, header, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(rows)


meta = {"updated": date.today().isoformat()}
V, W = {}, {}
if KEY:
    own, wld, ownq, wldq = fetch_trade()
    rows, V, W, cover = build_trade(own, wld, ownq, wldq)
    if not rows:
        sys.exit("No Comtrade technology data produced; leaving files untouched.")
    write(D + "tech_trade.csv", ["country", "year", "item", "xw", "xs", "ms", "ntr", "rca", "xidx", "ruv"], rows)
    ser = []
    pick = {("ict", "xs"): "TEC.ICT.X", ("ict_part", "xs"): "TEC.ICTPART.X", ("ict", "xw"): "TEC.ICT.WS", ("ict_part", "ntr"): "TEC.ICTPART.NTR"}
    for r in rows:
        for (it, col), ind in pick.items():
            if r[2] == it and r[0] in M49:
                v = r[{"xw": 3, "xs": 4, "ntr": 6}[col]]
                if v != "":
                    ser.append([r[0], ind, r[1], round(v * 100, 2) if col == "ntr" else v])
    ser.sort(key=lambda r: (r[0], r[1], r[2]))
    write(D + "tech_series.csv", ["country", "indicator", "year", "value"], ser)
    with open(D + "series.csv") as f:
        old = [r for r in list(csv.reader(f))[1:] if not r[1].startswith("TEC.")]
    old += [[str(x) for x in r] for r in ser]
    old.sort(key=lambda r: (r[0], r[1], int(r[2])))
    write(D + "series.csv", ["country", "indicator", "year", "value"], old)
    meta.update({"calls": calls, "coverage": cover})
else:
    print("COMTRADE_API_KEY is not set; skipping the trade part (cycles of metal prices only).")
    try:
        meta.update({k: v for k, v in json.load(open(D + "tech_meta.json")).items() if k in ("calls", "coverage")})
    except FileNotFoundError:
        pass

crow, csum = cycles(V, W)
if not W:   # keep earlier ICT cycle rows when the trade part did not run
    try:
        old = pd.read_csv(D + "tech_cycles.csv")
        crow += old[old.series == "ict_x"].values.tolist()
        csum["ict"] = json.load(open(D + "tech_cycles.json")).get("ict", {})
    except FileNotFoundError:
        pass
write(D + "tech_cycles.csv", ["series", "country", "year", "log", "short", "long"], crow)
json.dump({"updated": date.today().isoformat(), **csum}, open(D + "tech_cycles.json", "w"), indent=1)

meta.update({
    "source": "UN Comtrade (HS as reported, exports and imports with the world); World Bank Pink Sheet (real 2010 US$ prices, MUV index)",
    "basket": {k: {"label": v[0], "family": v[1], "stage": v[2], "hs": v[3], "less": v[4], "from": v[5], "sub": k in SUB} for k, v in BASKET.items()},
    "groups": {g: {"label": GROUP_LABEL[g], "items": m} for g, m in GROUPS.items()},
    "note": "Derived indicators only. xw = % of world exports of the item; xs, ms = % of the economy's total exports, imports; "
            "ntr = net trade ratio (X-M)/(X+M); rca = revealed comparative advantage (Balassa); xidx = export value index, 2015 = 100; ruv = relative export unit value (own $/kg over world $/kg, export-weighted geometric mean over HS codes; 1 = world average). "
            "SEA = sum of the economies reporting that year, shown only when Indonesia, Malaysia, the Philippines, Singapore, Thailand and Vietnam all report.",
})
json.dump(meta, open(D + "tech_meta.json", "w"), indent=1)
print("done; Comtrade calls:", calls)
