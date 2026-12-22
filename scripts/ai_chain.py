"""AI hardware: who buys servers, boards, chips and network equipment from whom.

UN Comtrade, HS 6-digit as reported (needs COMTRADE_API_KEY; without it the old file is
kept). Bilateral flows for the steps in STAGES in selected years: importer-reported, or
exporter-reported where the importer does not report; Taiwan mirrored (partner 490); the
EU-27 is one node; ROW = trade with the world less trade with the named partners. Trade
with the world (shares, net trade) is in data/tech_trade.csv, from scripts/tech.py.

No trade code separates AI hardware: every code also covers ordinary products.
Only derived shares are published, never trade values. About 24 calls.
Writes data/ai_flows.json (same layout as tech_flows.json).
"""
import json, os, sys, time, urllib.error, urllib.parse, urllib.request
from collections import defaultdict
from datetime import date

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "ai_flows.json")
KEY = os.environ.get("COMTRADE_API_KEY", "").strip()

SEA = {"BRN": 96, "KHM": 116, "IDN": 360, "LAO": 418, "MYS": 458, "MMR": 104,
       "PHL": 608, "SGP": 702, "THA": 764, "TLS": 626, "VNM": 704}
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
YEARS = [y for y in (2019, 2022, 2025) if y < date.today().year]   # before the boom, the year ChatGPT came out, latest
STAGES = [
    ("chips", "Processors and memory chips", ["854231", "854232"]),
    ("boards", "Accelerator boards, computer parts and other units", ["847330", "847180"]),
    ("server", "Servers and processing units", ["847150"]),
    ("switch", "Network switches and routers", ["851762"]),
]
CODES = sorted({c for s in STAGES for c in s[2]})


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
                sys.exit(f"Comtrade refused the request ({e.code}): {e.read()[:300]!r}. Files left untouched.")
            wait = 60 if e.code == 429 else 10 * (attempt + 1)
            print(f"  HTTP {e.code}, retry in {wait}s"); time.sleep(wait)
        except Exception as e:
            print(f"  {type(e).__name__}: {e}; retry"); time.sleep(10 * (attempt + 1))
    sys.exit("Comtrade request failed five times; files left untouched.")


def val(r):
    return r.get("primaryValue") or r.get("fobvalue") or r.get("cifvalue") or 0


def fetch(year, flow):
    out = defaultdict(lambda: defaultdict(float))
    print("flows", year, flow)
    for i in range(0, len(ASK), 12):   # in parts, to stay well under the record cap
        for r in comtrade(reporterCode=",".join(map(str, ASK[i:i + 12])), partnerCode=",".join(map(str, sorted(set(ASK) | {TWN, 0}))),
                          period=str(year), flowCode=flow, cmdCode=",".join(CODES)):
            if r.get("flowCode") != flow:
                continue
            rc, pc = ALIAS.get(r["reporterCode"], r["reporterCode"]), ALIAS.get(r["partnerCode"], r["partnerCode"])
            if rc in NODE and (pc in NODE or pc == 0):
                out[(rc, pc)][str(r["cmdCode"])] += val(r)
    return out


def matrix(M, X, codes):
    m = {p: sum(v.get(c, 0) for c in codes) for p, v in M.items()}
    x = {p: sum(v.get(c, 0) for c in codes) for p, v in X.items()}
    rep_m, rep_x = {r for r, _ in M}, {r for r, _ in X}   # reporters of any step that year
    F = defaultdict(float)
    for a in PARTNERS:
        for b in PARTNERS:
            if a == b or (NODE[a] == "EU" and NODE[b] == "EU"):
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


if not KEY:
    print("COMTRADE_API_KEY is not set; keeping the old file.")
    sys.exit(0)

C = {"label": "AI hardware, from chips to servers", "stages": [s[1] for s in STAGES], "keys": [s[0] for s in STAGES], "hs": [s[2] for s in STAGES], "years": {}}
for y in YEARS:
    M, X = fetch(y, "M"), fetch(y, "X")
    mats = [matrix(M, X, s[2]) for s in STAGES]
    base = sum(mats[2][0].values())
    if base <= 0 or len(mats[0][1]) < 8:
        sys.exit(f"Too few reporters in {y}; file left untouched.")
    rows = [[i, a, b, round(100 * v / base, 4)] for i, (F, _) in enumerate(mats) for (a, b), v in sorted(F.items(), key=lambda q: -q[1]) if 100 * v / base >= 0.0005]
    C["years"][str(y)] = {"flows": rows, "stage_size": [round(100 * sum(F.values()) / base, 2) for F, _ in mats], "reporters": mats[0][1]}
    print(f"  {y}: {len(rows)} flows, reporters {mats[0][1]}")
json.dump({"updated": date.today().isoformat(), "calls": calls, "source": "UN Comtrade (HS as reported)", "chains": {"ai": C},
           "note": "flows: [step index, exporter, importer, % of server trade that year]. Importer-reported, or exporter-reported where the importer "
                   "does not report; Taiwan mirrored; EU-27 one node; ROW = residual. Derived shares only."}, open(OUT, "w"), separators=(",", ":"))
print("done; Comtrade calls:", calls)
