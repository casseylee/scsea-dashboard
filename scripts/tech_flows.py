# Supply-chain linkages across countries for three technology chains (UN Comtrade,
# HS as reported, bilateral). For each chain stage and year, the flow from exporter A
# to importer B is B's reported imports from A; where B does not report, A's reported
# exports to B ("mirror"). Taiwan does not report to Comtrade, so its flows are
# mirrored (partner code 490, "Other Asia, nes"). The 27 EU members are one node
# (trade among them dropped). "ROW" = the rest of the world, as the gap between trade
# with the world and with the named partners.
#
# Published values are derived only: each band is a % of the chain's total
# final-stage trade in that year, so no trade values are released.
# Needs COMTRADE_API_KEY; without it the old file is kept.
import json, os, sys, time, urllib.error, urllib.parse, urllib.request
from collections import defaultdict
from datetime import date

D = os.path.join(os.path.dirname(__file__), "..", "data") + "/"
KEY = os.environ.get("COMTRADE_API_KEY", "").strip()

SEA = {"BRN": 96, "KHM": 116, "IDN": 360, "LAO": 418, "MYS": 458, "MMR": 104,
       "PHL": 608, "SGP": 702, "THA": 764, "TLS": 626, "VNM": 704}
PART = {"CHN": 156, "HKG": 344, "JPN": 392, "KOR": 410, "IND": 699, "USA": 842, "MEX": 484}
EU = [40, 56, 100, 191, 196, 203, 208, 233, 246, 251, 276, 300, 348, 372, 381, 428, 440,
      442, 470, 528, 616, 620, 642, 703, 705, 724, 752]
TWN = 490
NODE = {**{v: k for k, v in SEA.items()}, **{v: k for k, v in PART.items()}, **{c: "EU" for c in EU}, TWN: "TWN"}
REPORTERS = list(SEA.values()) + list(PART.values()) + EU
PARTNERS = REPORTERS + [TWN]
# Comtrade uses more than one code for some economies (e.g. Italy 380/381); fold aliases
ALIAS = {380: 381, 250: 251, 356: 699, 840: 842, 757: None}
ASK = sorted(set(REPORTERS) | {k for k, v in ALIAS.items() if v})
ORDER = list(SEA) + ["CHN", "TWN", "HKG", "JPN", "KOR", "IND", "USA", "MEX", "EU", "ROW"]

# chain -> stages: (label, plus codes, minus codes)
CHAINS = {
    "elec": {"label": "Electronics and semiconductors", "years": [2010, 2017, 2023, 2025], "stages": [
        ("Materials (silicon, rare earths)", ["280461", "280469", "280530", "2846"], []),
        ("Wafers and chip-making machines", ["381800", "8486"], []),
        ("Chips and discrete semiconductors", ["8542", "854110", "854121", "854129", "854130", "854160", "854190", "852351", "852352", "852359"], []),
        ("Components (boards, storage, parts)", ["8532", "8533", "8534", "847330", "847170", "847193", "851770", "851771", "851779", "851790", "852990"], []),
        ("Final goods (computers, phones, network gear, TVs)", ["8471", "8517", "8528"], ["847170", "847193", "851770", "851771", "851779", "851790"]),
    ], "end": "Final markets"},
    "ev": {"label": "Batteries and electric cars", "years": [2017, 2023], "stages": [
        ("Battery metals (nickel, lithium)", ["2604", "7501", "7502", "720260", "283691", "282520"], []),
        ("Lithium-ion batteries", ["850760"], []),
        ("Electric and plug-in hybrid cars", ["870360", "870370", "870380"], []),
    ], "end": "Final markets"},
    "solar": {"label": "Solar power", "years": [2010, 2017, 2023], "stages": [
        ("Polysilicon", ["280461"], []),
        ("Silicon wafers (solar and chip)", ["381800"], []),
        ("Solar cells and modules", ["854140", "854142", "854143"], []),
    ], "end": "Installations (importers)"},
}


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
                why = e.read().decode("utf-8", "replace")[:300]   # says whether the key is wrong or the daily quota is used up
                sys.exit(f"Comtrade refused the request ({e.code}): {why or 'no reason given; check the COMTRADE_API_KEY secret'}. Keeping the old file.")
            wait = 60 if e.code == 429 else 10 * (attempt + 1)
            print(f"  HTTP {e.code}, retry in {wait}s"); time.sleep(wait)
        except Exception as e:
            print(f"  {type(e).__name__}: {e}; retry"); time.sleep(10 * (attempt + 1))
    print("  giving up on this request")
    return []


def val(r):
    return r.get("primaryValue") or r.get("fobvalue") or r.get("cifvalue") or 0


cache = {}
def fetch(codes, year, flow):
    """(reporter code, partner code) -> {hs code: value}"""
    k = (tuple(codes), year, flow)
    if k not in cache:
        out = defaultdict(lambda: defaultdict(float))
        rows = comtrade(reporterCode=",".join(map(str, ASK)), partnerCode=",".join(map(str, sorted(set(ASK) | {TWN, 0}))),
                        period=str(year), flowCode=flow, cmdCode=",".join(codes))
        for r in rows:
            if r.get("flowCode") != flow:
                continue
            rc, pc = ALIAS.get(r["reporterCode"], r["reporterCode"]), ALIAS.get(r["partnerCode"], r["partnerCode"])
            if rc not in NODE or (pc not in NODE and pc != 0):
                continue
            out[(rc, pc)][str(r["cmdCode"])] += val(r)
        cache[k] = out
    return cache[k]


def stage_value(raw, plus, minus):
    if not any(c in raw for c in plus):
        return 0.0
    return max(sum(raw.get(c, 0) for c in plus) - sum(raw.get(c, 0) for c in minus), 0.0)


def stage_matrix(plus, minus, year):
    codes = sorted(set(plus + minus))
    M, X = fetch(codes, year, "M"), fetch(codes, year, "X")
    m = {k: stage_value(v, plus, minus) for k, v in M.items()}
    x = {k: stage_value(v, plus, minus) for k, v in X.items()}
    rep_m = {r for (r, p) in M}          # economies that reported imports of this stage
    flows = defaultdict(float)
    # named exporter -> named importer
    for a in PARTNERS:
        for b in REPORTERS + [TWN]:
            if a == b or (NODE[a] == "EU" and NODE[b] == "EU"):
                continue
            if b in rep_m:
                v = m.get((b, a), 0.0)
            elif a != TWN:
                v = x.get((a, b), 0.0)
            else:
                v = 0.0
            if v > 0:
                flows[(NODE[a], NODE[b])] += v
    # rest of the world: importer side (b reports imports) and exporter side (a reports exports)
    for b in rep_m:
        named = sum(m.get((b, a), 0.0) for a in PARTNERS if not (NODE[a] == "EU" and NODE[b] == "EU") and a != b)
        intra = sum(m.get((b, a), 0.0) for a in EU if NODE[b] == "EU" and a != b)
        rest = m.get((b, 0), 0.0) - named - intra
        if rest > 0:
            flows[("ROW", NODE[b])] += rest
    rep_x = {r for (r, p) in X}
    for a in rep_x:
        named = sum(x.get((a, b), 0.0) for b in PARTNERS if not (NODE[a] == "EU" and NODE[b] == "EU") and a != b)
        intra = sum(x.get((a, b), 0.0) for b in EU if NODE[a] == "EU" and a != b)
        rest = x.get((a, 0), 0.0) - named - intra
        if rest > 0:
            flows[(NODE[a], "ROW")] += rest
    return flows, sorted(NODE[r] for r in rep_m)


if not KEY:
    print("COMTRADE_API_KEY is not set; keeping the old data/tech_flows.json.")
    sys.exit(0)

out = {"updated": date.today().isoformat(), "order": ORDER, "chains": {}}
for cid, ch in CHAINS.items():
    print("chain", cid)
    C = {"label": ch["label"], "stages": [s[0] for s in ch["stages"]], "end": ch["end"], "years": {}}
    for y in ch["years"]:
        mats, reps = [], set()
        for (lab, plus, minus) in ch["stages"]:
            f, r = stage_matrix(plus, minus, y)
            mats.append(f); reps |= set(r)
        base = sum(mats[-1].values())
        if base <= 0:
            print("  no final-stage data for", y); continue
        rows = []
        for si, f in enumerate(mats):
            for (a, b), v in sorted(f.items(), key=lambda kv: -kv[1]):
                p = round(100 * v / base, 3)
                if p >= 0.005:
                    rows.append([si, a, b, p])
        C["years"][str(y)] = {"flows": rows, "stage_size": [round(100 * sum(f.values()) / base, 2) for f in mats], "reporters": sorted(reps)}
        print(f"  {y}: {len(rows)} bands")
    out["chains"][cid] = C
out["calls"] = calls
out["note"] = ("Bands: [stage index, exporter, importer, % of the chain's final-stage trade that year]. Exporter-to-importer flows are importer-reported "
               "imports, or exporter-reported exports where the importer does not report; Taiwan mirrored; EU-27 as one node, intra-EU trade dropped; "
               "ROW = trade with the world less trade with the named partners. Derived shares only.")
json.dump(out, open(D + "tech_flows.json", "w"), indent=0, separators=(",", ":"))
print("done; Comtrade calls:", calls)
