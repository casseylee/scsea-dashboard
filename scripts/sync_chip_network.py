# Chip trade network for the Semiconductors page. The network analysis (50 economies,
# annual UN Comtrade data) and the gravity estimates are computed by MyEcons
# (myecons.com, also by Cassey Lee); this script copies the results and keeps only
# the parts the page uses, so both sites show the same numbers. Derived measures only.
#   data/chip_network.json
# If the source cannot be read or looks wrong, the old file is kept.
import json, os, sys, urllib.request

SRC = "https://myecons.com/data/analysis/"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "chip_network.json")
LAYERS = ["hs_all", "hs_equip", "hs_chips", "hs_comp", "hs_final"]
SEA = ["BRN", "KHM", "IDN", "LAO", "MYS", "MMR", "PHL", "SGP", "THA", "TLS", "VNM"]
MEASURES = ["out", "in", "pr_exp", "pr_imp", "btw", "comm"]
NET = ["density", "reciprocity", "hhi_exp", "hhi_imp", "modularity"]


def get(name):
    req = urllib.request.Request(SRC + name, headers={"User-Agent": "seasc-dashboard-bot"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def rank(v, c):
    return 1 + sum((x["pr_exp"] or 0) > v[c]["pr_exp"] for x in v.values())


try:
    N, G = get("network.json"), get("gravity.json")
    eco = sorted(N["names"])
    out = {
        "updated": N["updated"], "source": "MyEcons (myecons.com), from annual UN Comtrade data",
        "names": N["names"], "region": N["region"], "layout": N["layout"], "economies": eco, "measures": MEASURES,
        "layers": {k: N["layers"][k] for k in LAYERS},
        # nodes[layer][year] = one row per economy, in the order of "economies" and "measures"
        "nodes": {k: {y: [[v[c][m] if c in v else None for m in MEASURES] for c in eco] for y, v in N["nodes"][k].items()} for k in LAYERS},
        "net": {k: {y: {m: v[m] for m in NET} for y, v in N["net"][k].items()} for k in LAYERS},
        "edges": {k: N["edges"][k] for k in LAYERS},
        # supplier rank (PageRank) in all industrial parts and components, BEC end-use classes 42 and 53
        "parts_rank": {y: {c: rank(v, c) for c in SEA if c in v and v[c]["pr_exp"]} for y, v in N["nodes"]["bec_parts"].items()},
        "gravity": {"updated": G["updated"], "years": G["years"], "stages": G["stages"],
                    "to_usa": {s: {c: G["structural"][s]["coef"]["to_usa_" + c] for c in SEA if "to_usa_" + c in G["structural"][s]["coef"]} for s in G["stages"]},
                    "from_chn": {s: {c: G["structural"][s]["coef"]["from_chn_" + c] for c in SEA if "from_chn_" + c in G["structural"][s]["coef"]} for s in G["stages"]}},
    }
    if len(eco) < 40 or any(len(out["nodes"][k]) < 10 or not out["edges"][k] for k in LAYERS):
        raise ValueError("fewer economies, years or links than expected")
except Exception as e:
    print(f"{type(e).__name__}: {e}; keeping the old chip_network.json")
    sys.exit(0 if os.path.exists(OUT) else 1)

with open(OUT, "w") as f:
    json.dump(out, f, separators=(",", ":"), ensure_ascii=False)
print("chip_network.json:", len(eco), "economies, MyEcons data of", out["updated"])
