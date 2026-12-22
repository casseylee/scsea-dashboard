"""Critical minerals: rare earths, tin, nickel, cobalt, tungsten, antimony and aluminium,
from ore to metal (and magnets), for the Critical minerals page.

UN Comtrade, HS 6-digit as reported (needs COMTRADE_API_KEY; without it the old files
are kept). Three parts:
  1. exports and imports with the world, 2007 on, for the product groups in ITEMS
  2. bilateral flows for the steps in STAGES in selected years, built as in ev_chain.py
  3. China's records of what it buys from Southeast Asia, against what the sellers report,
     because Myanmar and Laos report their mineral exports poorly
About 55 calls. Only derived indicators are published (shares, ratios, indices), never trade values.
Writes:
  data/min_trade.csv    country,year,item,xw,xs,ms,ntr,rca,xidx
  data/min_flows.json   partner flows, % of world magnet trade that year (same layout as tech_flows.json)
  data/min_china.json   China's imports by Southeast Asian supplier, and the reporting gap
  data/min_meta.json    product groups with HS codes, coverage, notes
"""
import csv, json, os, sys, time, urllib.error, urllib.parse, urllib.request
from collections import defaultdict
from datetime import date

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data") + "/"
KEY = os.environ.get("COMTRADE_API_KEY", "").strip()

SEA = {"BRN": 96, "KHM": 116, "IDN": 360, "LAO": 418, "MYS": 458, "MMR": 104,
       "PHL": 608, "SGP": 702, "THA": 764, "TLS": 626, "VNM": 704}
ISO = {v: k for k, v in SEA.items()}
BIG6 = ["IDN", "MYS", "PHL", "SGP", "THA", "VNM"]
PART = {"CHN": 156, "HKG": 344, "JPN": 392, "KOR": 410, "IND": 699, "AUS": 36, "USA": 842}
EU = [40, 56, 100, 191, 196, 203, 208, 233, 246, 251, 276, 300, 348, 372, 381, 428, 440,
      442, 470, 528, 616, 620, 642, 703, 705, 724, 752]
TWN = 490
NODE = {**{v: k for k, v in SEA.items()}, **{v: k for k, v in PART.items()}, **{c: "EU" for c in EU}, TWN: "TWN"}
REPORTERS = list(SEA.values()) + list(PART.values()) + EU
PARTNERS = REPORTERS + [TWN]
# Comtrade uses more than one code for some economies; fold aliases
ALIAS = {380: 381, 250: 251, 356: 699, 840: 842}
ASK = sorted(set(REPORTERS) | set(ALIAS))
NOT_COUNTRY = {0, 97, 492, 899, 838, 839, 568, 577, 636, 637, 527, 473, 290, 697}
YEARS = list(range(2007, date.today().year))
FLOW_YEARS = [y for y in (2017, 2020, 2023, 2025) if y in YEARS]

# item: (label, step of the chain, codes added, codes subtracted, first usable year)
ITEMS = {
    "re_cmp":  ("Rare earth compounds", "process", ["2846"], [], 2007),
    "re_met":  ("Rare earth metals", "process", ["280530"], [], 2007),
    "magnet":  ("Permanent magnets of metal", "product", ["850511"], [], 2007),
    "monaz":   ("Thorium ores, including monazite", "mine", ["261220"], [], 2007),
    "tin_ore": ("Tin ore", "mine", ["2609"], [], 2007),
    "tin_met": ("Tin metal", "process", ["8001"], [], 2007),
    "ni_ore":  ("Nickel ore", "mine", ["2604"], [], 2007),
    "ni_proc": ("Processed nickel (ferronickel, matte, hydroxide, metal)", "process", ["720260", "7501", "7502"], [], 2007),
    "co":      ("Cobalt ore, oxides and metal", "process", ["2605", "282200", "8105"], [], 2007),
    "w_ore":   ("Tungsten ore", "mine", ["2611"], [], 2007),
    "w_proc":  ("Tungstates and tungsten metal", "process", ["284180", "8101"], [], 2007),
    "sb_ore":  ("Antimony ore", "mine", ["261710"], [], 2007),
    "sb_proc": ("Antimony oxides and metal", "process", ["282580", "8110"], [], 2007),
    "bauxite": ("Bauxite", "mine", ["2606"], [], 2007),
    "alumina": ("Alumina", "process", ["281820"], [], 2007),
}
GROUPS = {
    "ores":  ("All ores in the list", ["monaz", "tin_ore", "ni_ore", "w_ore", "sb_ore", "bauxite"]),
    "proc":  ("All processed minerals in the list, without magnets", ["re_cmp", "re_met", "tin_met", "ni_proc", "co", "w_proc", "sb_proc", "alumina"]),
}
# steps with partner detail
STAGES = [
    ("rare", "Rare earth compounds and metals"),
    ("magnet", "Permanent magnets"),
    ("tin_ore", "Tin ore"),
    ("tin_met", "Tin metal"),
    ("nickel", "Nickel, ore to metal"),
    ("other", "Cobalt, tungsten and antimony"),
    ("alu", "Bauxite and alumina"),
]
JOIN = {"rare": ["re_cmp", "re_met"], "nickel": ["ni_ore", "ni_proc"], "other": ["co", "w_ore", "w_proc", "sb_ore", "sb_proc"], "alu": ["bauxite", "alumina"]}


def codes_of(k):
    return [c for q in JOIN.get(k, [k]) for c in ITEMS[q][2]], []


calls = 0
def comtrade(**params):
    global calls
    q = {"partner2Code": 0, "customsCode": "C00", "motCode": 0, "includeDesc": "false", **params}
    url = "https://comtradeapi.un.org/data/v1/get/C/A/HS?" + urllib.parse.urlencode(q)
    for attempt in range(5):
        try:
            calls += 1
            req = urllib.request.Request(url, headers={"User-Agent": "seasc-dashboard-bot", "Ocp-Apim-Subscription-Key": KEY})
            with urllib.request.urlopen(req, timeout=180) as r:
                js = json.loads(r.read())
            time.sleep(1.5)
            if js.get("error"):
                print("  API error:", str(js["error"])[:200])
            data = js.get("data") or []
            if len(data) >= 100000:
                sys.exit("Hit the 100,000-record cap; split the request. Files left untouched.")
            return data
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                sys.exit(f"Comtrade refused the call (HTTP {e.code}): {e.read()[:300]!r}. 'Out of call volume quota' means the daily quota is used up, not a bad key.")
            wait = 60 if e.code == 429 else 10 * (attempt + 1)
            print(f"  HTTP {e.code}, retry in {wait}s"); time.sleep(wait)
        except Exception as e:
            print(f"  {type(e).__name__}: {e}; retry"); time.sleep(10 * (attempt + 1))
    sys.exit("Comtrade request failed five times; files left untouched.")


def val(r):
    return r.get("primaryValue") or r.get("fobvalue") or r.get("cifvalue") or 0


def value(raw, plus, minus):
    if not any(c in raw for c in plus):
        return None
    return max(sum(raw.get(c, 0) for c in plus) - sum(raw.get(c, 0) for c in minus), 0.0)


# ------------------------------------------------------------------ part 1: trade with the world
def world_trade():
    codes = sorted({c for v in ITEMS.values() for c in v[2] + v[3]})
    cmd = ",".join(codes + ["TOTAL"])
    own, wld, who = defaultdict(dict), defaultdict(lambda: defaultdict(float)), defaultdict(dict)
    for i in range(0, len(YEARS), 5):
        ys = ",".join(map(str, YEARS[i:i + 5])); print("own trade", ys)
        for r in comtrade(reporterCode=",".join(map(str, SEA.values())), period=ys, partnerCode=0, flowCode="X,M", cmdCode=cmd):
            c = ISO.get(r.get("reporterCode"))
            if c and r.get("flowCode") in ("X", "M"):
                d = own[(c, int(r["period"]), r["flowCode"])]
                d[str(r["cmdCode"])] = d.get(str(r["cmdCode"]), 0) + val(r)
    for i in range(0, len(YEARS), 3):
        ys = ",".join(map(str, YEARS[i:i + 3])); print("world exports", ys)
        for r in comtrade(period=ys, partnerCode=0, flowCode="X", cmdCode=cmd):
            if r.get("reporterCode") in NOT_COUNTRY:
                continue
            wld[int(r["period"])][str(r["cmdCode"])] += val(r)
            if str(r["cmdCode"]) == "TOTAL":
                who[int(r["period"])][r["reporterCode"]] = val(r)
    return own, wld, who


def build(own, wld):
    def values(raw):
        out = {k: value(raw, v[2], v[3]) for k, v in ITEMS.items()}
        for g, (_, m) in GROUPS.items():
            vs = [out[k] for k in m if out[k] is not None]
            out[g] = sum(vs) if vs else None
        out["TOTAL"] = raw.get("TOTAL")
        return out
    keys = list(ITEMS) + list(GROUPS)
    V = {k: values(raw) for k, raw in own.items()}
    W = {y: values(raw) for y, raw in wld.items()}
    for y in YEARS:   # the regional sum needs all six large economies
        for f in ("X", "M"):
            if all((c, y, f) in V for c in BIG6):
                parts = [V[(c, y, f)] for c in SEA if (c, y, f) in V]
                V[("SEA", y, f)] = {k: (sum(p[k] for p in parts if p[k] is not None) if any(p[k] is not None for p in parts) else None) for k in keys + ["TOTAL"]}
    rows, cover = [], defaultdict(list)
    r = lambda v, n=3: "" if v is None else round(v, n)
    for (c, y, f) in sorted(V):
        if f != "X":
            continue
        cover[c].append(y)
        X, M, w = V[(c, y, "X")], V.get((c, y, "M"), {}), W.get(y, {})
        xt, mt, wt = X.get("TOTAL"), M.get("TOTAL"), w.get("TOTAL")
        for k in keys:
            if k in ITEMS and y < ITEMS[k][4]:
                continue
            x, m = X.get(k), M.get(k)
            if x is None and m is None:
                continue
            x, m, wx = x or 0.0, m or 0.0, w.get(k)
            rows.append([c, y, k, r(100 * x / wx if wx else None), r(100 * x / xt if xt else None), r(100 * m / mt if mt else None),
                         r((x - m) / (x + m) if x + m > 0 else None), r((x / xt) / (wx / wt) if xt and wx and wt else None, 2), x, xt])
    # value index: 100 = the economy's average total goods exports in 2015-2017, so items can be
    # added up and compared within an economy without publishing any trade value
    base = {}
    for c in {q[0] for q in rows}:
        t = {q[1]: q[9] for q in rows if q[0] == c and q[9]}
        v = [t[y] for y in (2015, 2016, 2017) if y in t] or list(t.values())[:3]
        base[c] = sum(v) / len(v) if v else None
    return [q[:8] + [round(100 * q[8] / base[q[0]], 4) if base[q[0]] else ""] for q in rows], {c: [min(v), max(v), len(v)] for c, v in cover.items()}


# ------------------------------------------------------------------ part 2: who trades with whom
def fetch_flows(year, flow):
    codes = sorted({c for k, _ in STAGES for part in codes_of(k) for c in part})
    out = defaultdict(lambda: defaultdict(float))
    print("flows", year, flow)
    for i in range(0, len(ASK), 12):   # in parts, to stay well under the record cap
        for r in comtrade(reporterCode=",".join(map(str, ASK[i:i + 12])), partnerCode=",".join(map(str, sorted(set(ASK) | {TWN, 0}))),
                          period=str(year), flowCode=flow, cmdCode=",".join(codes)):
            if r.get("flowCode") != flow:
                continue
            rc, pc = ALIAS.get(r["reporterCode"], r["reporterCode"]), ALIAS.get(r["partnerCode"], r["partnerCode"])
            if rc in NODE and (pc in NODE or pc == 0):
                out[(rc, pc)][str(r["cmdCode"])] += val(r)
    return out


def matrix(M, X, k):
    plus, minus = codes_of(k)
    m = {p: value(v, plus, minus) or 0.0 for p, v in M.items()}
    x = {p: value(v, plus, minus) or 0.0 for p, v in X.items()}
    rep_m, rep_x = {r for r, _ in M}, {r for r, _ in X}   # reporters of any step that year
    eu2 = lambda a, b: NODE[a] == "EU" and NODE[b] == "EU"
    F = defaultdict(float)
    for a in PARTNERS:
        for b in PARTNERS:
            if a == b or eu2(a, b):
                continue
            v = m.get((b, a), 0.0) if b in rep_m else x.get((a, b), 0.0)
            if v > 0:
                F[(NODE[a], NODE[b])] += v
    for tab, reps, imp in ((m, rep_m, True), (x, rep_x, False)):
        for b in reps:
            rest = tab.get((b, 0), 0.0) - sum(tab.get((b, a), 0.0) for a in PARTNERS if a != b)
            if rest > 0:
                F[("ROW", NODE[b]) if imp else (NODE[b], "ROW")] += rest
    return F, sorted({NODE[r] for r in rep_m})


def flows():
    C = {"label": "Critical minerals, from ore to metal and magnets", "stages": [lab for _, lab in STAGES], "keys": [k for k, _ in STAGES],
         "hs": [codes_of(k) for k, _ in STAGES], "years": {}}
    for y in FLOW_YEARS:
        M, X = fetch_flows(y, "M"), fetch_flows(y, "X")
        mats = [matrix(M, X, k) for k, _ in STAGES]
        base = sum(mats[C["keys"].index("magnet")][0].values())
        if base <= 0:
            print("  no magnet trade for", y); continue
        rows = [[i, a, b, round(100 * v / base, 4)] for i, (F, _) in enumerate(mats) for (a, b), v in sorted(F.items(), key=lambda q: -q[1]) if 100 * v / base >= 0.0005]
        C["years"][str(y)] = {"flows": rows, "stage_size": [round(100 * sum(F.values()) / base, 2) for F, _ in mats], "reporters": mats[0][1]}
        print(f"  {y}: {len(rows)} flows")
    return {"updated": date.today().isoformat(), "chains": {"min": C},
            "note": "flows: [step index, exporter, importer, % of world trade in permanent magnets that year]. Importer-reported, or exporter-reported where the importer "
                    "does not report; Taiwan mirrored; EU-27 one node; ROW = residual. Derived shares only."}


# ------------------------------------------------------------------ part 3: what China records and what sellers report
CHINA_ITEMS = {"rare": ["2846", "280530"], "tin_ore": ["2609"], "sb_ore": ["261710"], "w_ore": ["2611"]}


def china():
    """Share of each Southeast Asian supplier in China's imports (by value and by weight), and the
    supplier's own reported exports to China as % of what China records."""
    ys_all = [y for y in YEARS if y >= 2012]
    codes = ",".join(c for v in CHINA_ITEMS.values() for c in v)
    imp, wgt, exp, reps = defaultdict(float), defaultdict(float), defaultdict(float), set()
    item = {c: k for k, v in CHINA_ITEMS.items() for c in v}
    sea = ",".join(map(str, SEA.values()))
    for i in range(0, len(ys_all), 5):
        ys = ",".join(map(str, ys_all[i:i + 5])); print("China's records", ys)
        for r in comtrade(reporterCode=156, partnerCode="0," + sea, period=ys, flowCode="M", cmdCode=codes):
            k = (item.get(str(r["cmdCode"])), int(r["period"]), "WLD" if r["partnerCode"] == 0 else ISO.get(r["partnerCode"]))
            if k[0] and k[2]:
                imp[k] += val(r); wgt[k] += r.get("netWgt") or 0
        for r in comtrade(reporterCode=sea, partnerCode="0,156", period=ys, flowCode="X", cmdCode="TOTAL," + codes):
            c = ISO.get(r.get("reporterCode"))
            if str(r["cmdCode"]) == "TOTAL":
                reps.add((c, int(r["period"])))
            elif r["partnerCode"] == 156 and str(r["cmdCode"]) in item:
                exp[(item[str(r["cmdCode"])], int(r["period"]), c)] += val(r)
    rows = []
    for (k, y, c), v in sorted(imp.items()):
        t, w = imp.get((k, y, "WLD")), wgt.get((k, y, "WLD"))
        if c == "WLD" or not t:
            continue
        rows.append([k, y, c, round(100 * v / t, 3), round(100 * wgt[(k, y, c)] / w, 3) if w else None,
                     round(100 * exp.get((k, y, c), 0.0) / v, 1) if v and (c, y) in reps else None])
    return {"updated": date.today().isoformat(), "columns": ["item", "year", "supplier", "share_value", "share_weight", "reported"], "rows": rows,
            "note": "share_value, share_weight = % of China's imports of the item from the world; reported = the supplier's own reported exports to China as % of "
                    "what China records (exports exclude freight, so about 90 to 100 is normal; blank = the supplier did not report that year)."}


if not KEY:
    print("COMTRADE_API_KEY is not set; keeping the old mineral files.")
    sys.exit(0)

own, wld, who = world_trade()
rows, cover = build(own, wld)
if not rows:
    sys.exit("No data produced; files left untouched.")
F = flows()
CN = china()
# how complete is each year's world total: exports of its reporters in the year before, % of all exports that year
comp = {y: round(100 * sum(v for r, v in who[y - 1].items() if r in who[y]) / sum(who[y - 1].values()), 1) for y in YEARS if y - 1 in who and who[y - 1] and y in who}
with open(D + "min_trade.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["country", "year", "item", "xw", "xs", "ms", "ntr", "rca", "xidx"]); w.writerows(rows)
json.dump(F, open(D + "min_flows.json", "w"), separators=(",", ":"))
json.dump(CN, open(D + "min_china.json", "w"), separators=(",", ":"))
json.dump({"updated": date.today().isoformat(), "calls": calls, "coverage": cover, "world_complete": comp,
           "source": "UN Comtrade (HS as reported)",
           "items": {k: {"label": v[0], "step": v[1], "hs": v[2], "less": v[3], "from": v[4]} for k, v in ITEMS.items()},
           "groups": {k: {"label": v[0], "items": v[1]} for k, v in GROUPS.items()},
           "note": "Derived indicators only. xw = % of world exports of the item (Taiwan missing); xs, ms = % of the economy's total goods exports, imports; "
                   "ntr = (X-M)/(X+M); rca = revealed comparative advantage; xidx = export value in current US dollars, 100 = the economy's average total goods exports in 2015-2017. "
                   "SEA is shown only when the six large economies all report."}, open(D + "min_meta.json", "w"), indent=1)
print("done; Comtrade calls:", calls)
