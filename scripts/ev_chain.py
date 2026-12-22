"""EVs and batteries: where each economy sits in the chain from nickel ore to electric
cars, who it trades with at each step, and how much still rests on combustion vehicles.

UN Comtrade, HS 6-digit as reported (needs COMTRADE_API_KEY; without it the old files
are kept). Two parts:
  1. exports and imports with the world, 2007 on, for the product groups in ITEMS
  2. bilateral flows for the steps in STAGES in selected years: importer-reported, or
     exporter-reported where the importer does not report; Taiwan mirrored (partner 490);
     the EU-27 is one node; ROW = trade with the world less trade with the named partners

Only derived indicators are published (shares, ratios, indices), never trade values.
Writes:
  data/ev_trade.csv   country,year,item,xw,xs,ms,ntr,rca,xidx
  data/ev_flows.json  partner flows, % of electric-car trade that year (same layout as tech_flows.json)
  data/ev_meta.json   product groups with HS codes, coverage, notes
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
    "ni_ore":  ("Nickel ore", "mine", ["2604"], [], 2007),
    "ni_fe":   ("Ferronickel and nickel pig iron", "steel", ["720260"], [], 2007),
    "steel":   ("Stainless steel, semi-finished and flat", "steel", ["7218", "7219", "7220"], [], 2007),
    "ni_int":  ("Nickel matte, mixed hydroxide and other intermediates", "process", ["7501"], [], 2007),
    "ni_mat":  ("Nickel matte", "process", ["750110"], [], 2007),
    "ni_mhp":  ("Nickel oxide sinters and mixed hydroxide", "process", ["750120"], [], 2007),
    "ni_ref":  ("Unwrought nickel metal", "process", ["7502"], [], 2007),
    "bchem":   ("Battery chemicals (nickel sulphate, nickel, cobalt and lithium compounds)", "process", ["283324", "282540", "282200", "282520", "283691"], [], 2007),
    "bmat":    ("Electrode materials (precursors, cathode compounds, graphite)", "process", ["285390", "284190", "284290", "380110", "250410"], [], 2017),
    "cell":    ("Lithium-ion batteries", "battery", ["850760"], [], 2012),
    "bpart":   ("Battery parts", "battery", ["850790"], [], 2007),
    "harness": ("Vehicle wiring harnesses", "parts", ["854430"], [], 2007),
    "apart":   ("Vehicle parts", "parts", ["8708"], [], 2007),
    "bev":     ("Battery-electric cars", "ev", ["870380"], [], 2017),
    "phev":    ("Plug-in hybrid cars", "ev", ["870360", "870370"], [], 2017),
    "ev":      ("Electric and plug-in hybrid cars", "ev", ["870360", "870370", "870380"], [], 2017),
    "hev":     ("Hybrid cars without a plug", "ev", ["870340", "870350"], [], 2017),
    "e2w":     ("Electric motorcycles and bicycles", "ev", ["871160"], [], 2017),
    "ebus":    ("Electric buses", "ev", ["870240"], [], 2017),
    "cars":    ("All passenger cars", "ice", ["8703"], [], 2007),
    "ice":     ("Combustion cars, pickups and trucks", "ice", ["8703", "8704"], ["870340", "870350", "870360", "870370", "870380", "870460"], 2007),
    "engine":  ("Piston engines and engine parts", "ice", ["8407", "8408", "840991", "840999"], [], 2007),
}
# groups that do not double count: the battery side of the chain, and the vehicle sector it may replace
GROUPS = {
    "chain":  ("Battery and EV chain (nickel intermediates to electric cars)", ["ni_int", "ni_ref", "bchem", "cell", "ev"]),
    "nickel": ("All nickel products (ore to stainless steel)", ["ni_ore", "ni_fe", "steel", "ni_int", "ni_ref"]),
    "auto":   ("Combustion vehicles, engines and vehicle parts", ["ice", "engine", "apart"]),
}
# steps with partner detail
STAGES = [
    ("ni_ore", "Nickel ore"),
    ("ni_fe", "Ferronickel and nickel pig iron"),
    ("nbat", "Nickel intermediates and battery chemicals"),
    ("cell", "Lithium-ion batteries"),
    ("ev", "Electric and plug-in hybrid cars"),
    ("ice", "Combustion cars, pickups and trucks"),
]
NBAT = ITEMS["ni_int"][2] + ITEMS["bchem"][2]


def codes_of(k):
    if k == "nbat":
        return NBAT, []
    return ITEMS[k][2], ITEMS[k][3]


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
                sys.exit("Comtrade refused the key (401/403); check the COMTRADE_API_KEY secret.")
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
    C = {"label": "Batteries and electric cars, from nickel ore", "stages": [lab for _, lab in STAGES], "keys": [k for k, _ in STAGES],
         "hs": [codes_of(k) for k, _ in STAGES], "years": {}}
    for y in FLOW_YEARS:
        M, X = fetch_flows(y, "M"), fetch_flows(y, "X")
        mats = [matrix(M, X, k) for k, _ in STAGES]
        base = sum(mats[C["keys"].index("ev")][0].values())
        if base <= 0:
            print("  no electric-car trade for", y); continue
        rows = [[i, a, b, round(100 * v / base, 4)] for i, (F, _) in enumerate(mats) for (a, b), v in sorted(F.items(), key=lambda q: -q[1]) if 100 * v / base >= 0.0005]
        C["years"][str(y)] = {"flows": rows, "stage_size": [round(100 * sum(F.values()) / base, 2) for F, _ in mats], "reporters": mats[0][1]}
        print(f"  {y}: {len(rows)} flows")
    return {"updated": date.today().isoformat(), "chains": {"evb": C},
            "note": "flows: [step index, exporter, importer, % of electric-car trade that year]. Importer-reported, or exporter-reported where the importer "
                    "does not report; Taiwan mirrored; EU-27 one node; ROW = residual. Derived shares only."}


if not KEY:
    print("COMTRADE_API_KEY is not set; keeping the old EV files.")
    sys.exit(0)

own, wld, who = world_trade()
rows, cover = build(own, wld)
if not rows:
    sys.exit("No data produced; files left untouched.")
F = flows()
# how complete is each year's world total: exports of its reporters in the year before, % of all exports that year
comp = {y: round(100 * sum(v for r, v in who[y - 1].items() if r in who[y]) / sum(who[y - 1].values()), 1) for y in YEARS if y - 1 in who and who[y - 1] and y in who}
with open(D + "ev_trade.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["country", "year", "item", "xw", "xs", "ms", "ntr", "rca", "xidx"]); w.writerows(rows)
json.dump(F, open(D + "ev_flows.json", "w"), separators=(",", ":"))
json.dump({"updated": date.today().isoformat(), "calls": calls, "coverage": cover, "world_complete": comp,
           "source": "UN Comtrade (HS as reported)",
           "items": {k: {"label": v[0], "step": v[1], "hs": v[2], "less": v[3], "from": v[4]} for k, v in ITEMS.items()},
           "groups": {k: {"label": v[0], "items": v[1]} for k, v in GROUPS.items()},
           "note": "Derived indicators only. xw = % of world exports of the item (Taiwan missing); xs, ms = % of the economy's total goods exports, imports; "
                   "ntr = (X-M)/(X+M); rca = revealed comparative advantage; xidx = export value in current US dollars, 100 = the economy's average total goods exports in 2015-2017. "
                   "SEA is shown only when the six large economies all report."}, open(D + "ev_meta.json", "w"), indent=1)
print("done; Comtrade calls:", calls)
