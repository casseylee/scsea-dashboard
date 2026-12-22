# Malaysia's trade in AI hardware, for the AI page. The monthly analysis is computed by
# MyEcons (myecons.com, also by Cassey Lee) from UN Comtrade data; this script copies the
# parts the page uses, so both sites show the same numbers. Indices and shares only.
#   data/ai_malaysia.json
# If the source cannot be read or looks wrong, the old file is kept.
import json, os, sys, urllib.request

SRC = "https://myecons.com/data/analysis/ai_hardware.json"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "ai_malaysia.json")
STAGES = ["logic", "boards", "servers", "network"]

try:
    req = urllib.request.Request(SRC, headers={"User-Agent": "seasc-dashboard-bot"})
    with urllib.request.urlopen(req, timeout=60) as r:
        D = json.loads(r.read())
    keep = lambda rows: [x for x in rows if x["stage"] in STAGES]
    out = {"updated": D["updated"], "source": "MyEcons (myecons.com), from monthly UN Comtrade data",
           "latest12": D["latest12"], "base_year": D["base_year"], "permit": D["permit"],
           "stages": [s for s in D["stages"] if s["id"] in STAGES],
           "index": keep(D["index"]), "multiples": keep(D["multiples"]),
           "retained": [{k: x[k] for k in ("stage", "base", "latest")} for x in keep(D["retained"])],
           "shares": keep(D["shares"]), "permit_test": keep(D["permit_test"]["results"])}
    if len(out["index"]) < 8 or any(len(x["points"]) < 60 for x in out["index"]) or not out["permit_test"]:
        raise ValueError("fewer series or months than expected")
except Exception as e:
    print(f"{type(e).__name__}: {e}; keeping the old ai_malaysia.json")
    sys.exit(0 if os.path.exists(OUT) else 1)

with open(OUT, "w") as f:
    json.dump(out, f, separators=(",", ":"), ensure_ascii=False)
print("ai_malaysia.json: MyEcons data of", out["updated"])
