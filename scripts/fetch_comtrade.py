"""Trade-linkage indicators from UN Comtrade (annual, reported data).

Needs the repository secret COMTRADE_API_KEY (free UN Comtrade API key),
passed in by .github/workflows/update-trade.yml. Without it the script exits
quietly and leaves the files untouched.

Only derived indicators are published (shares, counts, indices), never the raw
Comtrade records. UN Comtrade treats aggregations, shares and new indicators as
transformed data that may be re-disseminated freely; attribution: "Source: UN Comtrade".

Calls (well inside the free tier of 500 calls a day):
  A  each economy's exports to the world by SITC 3-digit product
  B  world exports by SITC 3-digit product (sum over all reporters), for RCA
     Comtrade converts HS data to SITC Rev.3 up to 2006 and SITC Rev.4 from 2007,
     so products use Rev.3 for 1989-2006 and Rev.4 from 2007 (one switch, in 2007).
     Where a reporter has no Rev.4 conversion after 2007 (still reporting in HS2002),
     its Rev.3 data fill the gap, both for its own exports and in the world totals.
  C  each economy's exports and imports by partner (all products)
  D  each economy's exports and imports by BEC Rev.4 category, for intermediate goods
  E  every reporter's total exports and imports, plus everyone's trade with Taiwan (490),
     for trade intensity indices

Writes:
  data/trade_series.csv       country,indicator,year,value (merged into series.csv,
                              so the break tests and common-break chart use it)
  data/trade_composition.csv  country,year,group,share  (Lall technology groups, % of exports)
  data/trade_partners.csv     country,year,flow,partner,share  (% of exports / imports)
  data/trade_bilateral.csv    country,year,partner,export_share,import_share,export_intensity,import_intensity
                              (major economies and the other Southeast Asian economies)
  data/trade_top_partners.csv country,year,flow,rank,partner_code,partner,share  (top 10 partners, all partners ranked)
  data/trade_meta.json        coverage and notes
"""
import csv, json, os, sys, time, urllib.parse, urllib.request
from collections import defaultdict
from datetime import date

KEY = os.environ.get("COMTRADE_API_KEY", "").strip()
if not KEY:
    print("COMTRADE_API_KEY is not set; nothing to do.")
    sys.exit(0)

BASE = "https://comtradeapi.un.org/data/v1/get/C/A/"
M49 = {"BRN": 96, "KHM": 116, "IDN": 360, "LAO": 418, "MYS": 458, "MMR": 104,
       "PHL": 608, "SGP": 702, "THA": 764, "TLS": 626, "VNM": 704}
ISO = {v: k for k, v in M49.items()}
FIRST = 1989
LAST = date.today().year - 1
YEARS = list(range(FIRST, LAST + 1))

ASEAN = {96, 116, 360, 418, 458, 104, 608, 702, 764, 704}   # ASEAN-10 (Timor-Leste joined 2025)
EU27 = {40, 56, 100, 191, 196, 203, 208, 233, 246, 251, 276, 300, 348, 372, 381, 428,
        440, 442, 470, 528, 616, 620, 642, 703, 705, 724, 752}
PARTNERS = [("CHN", "China", {156}), ("ASEAN", "Other ASEAN", None), ("USA", "United States", {842}),
            ("JPN", "Japan", {392}), ("EU", "EU-27", EU27), ("KOR", "Korea", {410}),
            ("HKG", "Hong Kong", {344}), ("TWN", "Taiwan (Other Asia nes)", {490}), ("IND", "India", {699})]

# Optional private copy of the raw records (set RAW_DIR); never committed.
RAW_DIR = os.environ.get("RAW_DIR", "").strip()
RAW_COLS = ["classificationCode", "period", "reporterCode", "flowCode", "partnerCode", "cmdCode",
            "primaryValue", "fobvalue", "cifvalue", "netWgt", "qty", "qtyUnitAbbr", "isReported", "isAggregate"]
raw = defaultdict(list)

calls = 0
def get(cl, **params):
    global calls
    params = dict(params); block = params.pop("_block", None)
    q = {"partner2Code": 0, "customsCode": "C00", "motCode": 0, "includeDesc": "false", **params}
    url = BASE + cl + "?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={"Ocp-Apim-Subscription-Key": KEY, "User-Agent": "seasc-dashboard-bot"})
    for attempt in range(5):
        try:
            calls += 1
            with urllib.request.urlopen(req, timeout=180) as r:
                js = json.load(r)
            time.sleep(1.5)
            data = js.get("data") or []
            if RAW_DIR and params.get("reporterCode"):
                raw[block or cl].extend([[d.get(k) for k in RAW_COLS] for d in data])
            if js.get("error"):
                print("  API error:", str(js["error"])[:200])
            if len(data) >= 100000:
                print("  WARNING: hit the 100,000-record cap; results may be truncated")
            return data
        except urllib.error.HTTPError as e:
            wait = 60 if e.code == 429 else 10 * (attempt + 1)
            print(f"  HTTP {e.code} ({cl} {params.get('period')}), retry in {wait}s")
            if e.code in (401, 403):
                sys.exit("Comtrade refused the key (401/403); check the COMTRADE_API_KEY secret.")
            time.sleep(wait)
        except Exception as e:
            print(f"  {type(e).__name__}: {e}; retry")
            time.sleep(10 * (attempt + 1))
    print("  giving up on this request")
    return []

def chunks(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]

rep = ",".join(str(v) for v in M49.values())
SWITCH = 2007
sitc = lambda y: "S3" if y < SWITCH else "S4"
val = lambda r: r.get("primaryValue") or r.get("fobvalue") or r.get("cifvalue") or 0

# ---- A: own exports by SITC Rev.2 3-digit ----
own = defaultdict(float)          # (iso, year, sitc3) -> value
early, late = [y for y in YEARS if y < SWITCH], [y for y in YEARS if y >= SWITCH]
for ys in list(chunks(early, 4)) + list(chunks(late, 4)):
    print("A exports by product", sitc(ys[0]), ys[0], "-", ys[-1])
    for r in get(sitc(ys[0]), _block="exports_by_product", reporterCode=rep, period=",".join(map(str, ys)), partnerCode=0, flowCode="X", cmdCode="AG3"):
        c = ISO.get(r.get("reporterCode"))
        if c and len(str(r.get("cmdCode"))) == 3:
            own[(c, int(r["period"]), str(r["cmdCode"]))] += val(r)

# Some economies kept reporting in older HS versions after 2007 (e.g. Indonesia, Malaysia and
# the Philippines for a few years), and Comtrade has no SITC Rev.4 conversion for those
# reports. Where Rev.4 is missing for a reporter-year, fall back to SITC Rev.3.
gaps = defaultdict(list)          # year -> [iso]
have = {(c, y) for (c, y, _) in own}
for y in late:
    for c in M49:
        if (c, y) not in have:
            gaps[y].append(c)
fb_years = sorted(gaps)
for ys in chunks(fb_years, 4):
    print("A2 exports by product, S3 fallback", ys[0], "-", ys[-1])
    for r in get("S3", _block="exports_by_product", reporterCode=rep, period=",".join(map(str, ys)), partnerCode=0, flowCode="X", cmdCode="AG3"):
        c, y = ISO.get(r.get("reporterCode")), int(r["period"])
        if c and c in gaps.get(y, []) and len(str(r.get("cmdCode"))) == 3:
            own[(c, y, str(r["cmdCode"]))] += val(r)
filled = {(c, y) for (c, y, _) in own if y in gaps and c in gaps[y]}
print("  filled from S3:", sorted(filled))

# ---- B: world exports by SITC 3-digit (all reporters), for RCA ----
# Each reporter counts once per year: Rev.4 where it exists, otherwise Rev.3 (same as above).
world = defaultdict(float)        # (year, sitc3) -> value
for y in YEARS:
    print("B world exports by product", sitc(y), y)
    seen = set(); rows = get(sitc(y), period=str(y), partnerCode=0, flowCode="X", cmdCode="AG3")
    if y in fb_years:
        rows = [("p", r) for r in rows] + [("f", r) for r in get("S3", period=str(y), partnerCode=0, flowCode="X", cmdCode="AG3")]
    else:
        rows = [("p", r) for r in rows]
    for src, r in rows:
        rc = r.get("reporterCode")
        if rc in (0, 97, 492, 899) or len(str(r.get("cmdCode"))) != 3:
            continue
        if src == "p":
            seen.add(rc)
        elif rc in seen:
            continue
        world[(y, str(r["cmdCode"]))] += val(r)

# ---- C: exports and imports by partner ----
part = defaultdict(float)         # (iso, year, flow, partnerCode) -> value
for ys in chunks(YEARS, 3):
    print("C trade by partner", ys[0], "-", ys[-1])
    for r in get("HS", _block="trade_by_partner", reporterCode=rep, period=",".join(map(str, ys)), flowCode="X,M", cmdCode="TOTAL"):
        c = ISO.get(r.get("reporterCode"))
        if c:
            part[(c, int(r["period"]), r["flowCode"], r.get("partnerCode"))] += val(r)

# ---- E: every reporter's total exports and imports (for trade intensity) ----
# Taiwan does not report, so its totals are mirrored from what others report with partner 490.
tot = defaultdict(float)          # (m49, year, flow) -> value
NOT_COUNTRY = {0, 97, 492, 899}
for ys in chunks(YEARS, 4):
    print("E world totals", ys[0], "-", ys[-1])
    for r in get("HS", period=",".join(map(str, ys)), partnerCode=0, flowCode="X,M", cmdCode="TOTAL"):
        rc = r.get("reporterCode")
        if rc not in NOT_COUNTRY and r.get("flowCode") in ("X", "M"):
            tot[(rc, int(r["period"]), r["flowCode"])] += val(r)
    for r in get("HS", period=",".join(map(str, ys)), partnerCode=490, flowCode="X,M", cmdCode="TOTAL"):
        rc = r.get("reporterCode")
        if rc not in NOT_COUNTRY and rc != 490 and r.get("flowCode") in ("X", "M"):
            # others' exports to Taiwan = Taiwan's imports; others' imports from Taiwan = Taiwan's exports
            tot[(490, int(r["period"]), "M" if r["flowCode"] == "X" else "X")] += val(r)

# ---- D: BEC Rev.4 (intermediate goods) ----
INTERMEDIATE = {"111", "121", "21", "22", "31", "322", "42", "53"}
CAPITAL = {"41", "521"}
CONSUMPTION = {"112", "122", "51", "522", "61", "62", "63"}
bec = defaultdict(float)          # (iso, year, flow, class) -> value
for ys in chunks(YEARS, 6):
    print("D BEC categories", ys[0], "-", ys[-1])
    for r in get("B4", _block="trade_by_BEC", reporterCode=rep, period=",".join(map(str, ys)), partnerCode=0, flowCode="X,M", cmdCode="ALL"):
        c = ISO.get(r.get("reporterCode")); code = str(r.get("cmdCode"))
        if not c:
            continue
        cls = "int" if code in INTERMEDIATE else "cap" if code in CAPITAL else "con" if code in CONSUMPTION else None
        if cls:
            bec[(c, int(r["period"]), r["flowCode"], cls)] += val(r)
print(f"{calls} API calls")
if RAW_DIR:
    os.makedirs(RAW_DIR, exist_ok=True)
    for name, rows_ in raw.items():
        with open(os.path.join(RAW_DIR, name + ".csv"), "w", newline="") as f:
            w = csv.writer(f); w.writerow(RAW_COLS); w.writerows(rows_)
        print(f"raw {name}: {len(rows_)} records")
    with open(os.path.join(RAW_DIR, "world_exports_by_product.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["year", "sitc3", "world_exports_usd"])
        w.writerows([[y, k, round(v)] for (y, k), v in sorted(world.items())])

# ---- Lall (2000) technology classification of SITC Rev.2 3-digit ----
LALL = {
 "PP": "001 011 022 025 034 036 041 042 043 044 045 054 057 071 072 074 075 081 091 121 211 212 222 223 232 244 245 246 261 263 268 271 273 274 277 278 291 292 322 333 341 681 682 683 684 685 686 687",
 "RB": "012 014 023 024 035 037 046 047 048 056 058 061 062 073 098 111 112 122 233 247 248 251 264 265 269 423 424 431 621 625 628 633 634 635 641 "
       "281 282 286 287 288 289 323 334 335 411 511 514 515 516 522 523 531 532 551 592 661 662 663 664 667 688 689",
 "LT": "611 612 613 651 652 654 655 656 657 658 659 831 842 843 844 845 846 847 848 851 "
       "642 665 666 673 674 675 676 677 679 691 692 693 694 695 696 697 699 821 893 894 895 897 898 899",
 "MT": "781 782 783 784 785 266 267 512 513 533 553 554 562 572 582 583 584 585 591 598 653 671 672 678 786 791 882 "
       "711 713 714 721 722 723 724 725 726 727 728 736 737 741 742 743 744 745 749 762 763 772 773 775 793 812 872 873 884 885 951",
 "HT": "716 718 751 752 759 761 764 771 774 776 778 524 541 712 792 871 874 881",
}
grp = {code: g for g, s in LALL.items() for code in s.split()}
# SITC Rev.3/Rev.4 3-digit codes that do not exist in Rev.2 (following UNCTAD's Rev.3 version of Lall)
grp.update({"016": "RB", "017": "RB", "342": "PP", "343": "PP", "344": "RB", "345": "RB", "525": "MT",
            "571": "MT", "572": "MT", "573": "MT", "574": "MT", "575": "MT", "579": "RB", "581": "MT",
            "593": "MT", "597": "MT", "811": "LT", "813": "LT", "891": "HT"})
GROUPS = ["PP", "RB", "LT", "MT", "HT", "OT"]

series, comp, partners, cover = [], [], [], {}
def add(c, iid, y, v):
    if v is not None and v == v:
        series.append([c, iid, y, round(v, 3)])

for c in M49:
    yrs = sorted({y for (cc, y, _) in own if cc == c})
    cover[c] = {"exports_by_product": [yrs[0], yrs[-1], len(yrs)] if yrs else None}
    for y in yrs:
        prod = {k: v for (cc, yy, k), v in own.items() if cc == c and yy == y and v > 0}
        X = sum(prod.values())
        if X <= 0:
            continue
        g = defaultdict(float)
        for k, v in prod.items():
            g[grp.get(k, "OT")] += v
        for k in GROUPS:
            comp.append([c, y, k, round(100 * g[k] / X, 3)])
        add(c, "TRD.X.HT", y, 100 * g["HT"] / X)
        add(c, "TRD.X.MHT", y, 100 * (g["MT"] + g["HT"]) / X)
        add(c, "TRD.X.PPRB", y, 100 * (g["PP"] + g["RB"]) / X)
        add(c, "TRD.HHI", y, sum((v / X) ** 2 for v in prod.values()) * 10000)
        W = sum(v for (yy, _), v in world.items() if yy == y)
        if W > 0:
            n = sum(1 for k, v in prod.items() if world.get((y, k), 0) > 0 and (v / X) / (world[(y, k)] / W) >= 1)
            add(c, "TRD.RCA.N", y, n)
    for flow, pre in (("X", "TRD.X"), ("M", "TRD.M")):
        pyrs = sorted({y for (cc, y, f, _) in part if cc == c and f == flow})
        for y in pyrs:
            ptot = part.get((c, y, flow, 0), 0)
            if ptot <= 0:
                continue
            row = {}
            for key, name, codes in PARTNERS:
                cs = (ASEAN - {M49[c]}) if key == "ASEAN" else codes
                row[key] = 100 * sum(part.get((c, y, flow, p), 0) for p in cs) / ptot
                partners.append([c, y, flow, key, round(row[key], 3)])
            partners.append([c, y, flow, "ROW", round(max(0, 100 - sum(row.values())), 3)])
            add(c, pre + ".CHN", y, row["CHN"]); add(c, pre + ".ASEAN", y, row["ASEAN"]); add(c, pre + ".USA", y, row["USA"])
        cover[c][f"partners_{flow}"] = [pyrs[0], pyrs[-1], len(pyrs)] if pyrs else None
    for flow, iid in (("X", "TRD.X.INT"), ("M", "TRD.M.INT")):
        byrs = sorted({y for (cc, y, f, _) in bec if cc == c and f == flow})
        for y in byrs:
            t = sum(bec.get((c, y, flow, k), 0) for k in ("int", "cap", "con"))
            if t > 0:
                add(c, iid, y, 100 * bec.get((c, y, flow, "int"), 0) / t)

# ---- Bilateral linkages: shares and trade intensity with major and Southeast Asian partners ----
BILAT = [("CHN", {156}), ("USA", {842}), ("JPN", {392}), ("KOR", {410}), ("TWN", {490}), ("HKG", {344}),
         ("IND", {699}), ("AUS", {36}), ("GBR", {826}), ("FRA", {251}), ("DEU", {276}), ("NLD", {528}),
         ("EU", EU27)] + [(k, {v}) for k, v in M49.items()]
bilat = []
for c in M49:
    me = M49[c]
    for y in sorted({y for (cc, y, f, _) in part if cc == c}):
        X, M = part.get((c, y, "X", 0), 0), part.get((c, y, "M", 0), 0)
        WX = sum(v for (r, yy, f), v in tot.items() if yy == y and f == "X" and r != 490)
        WM = sum(v for (r, yy, f), v in tot.items() if yy == y and f == "M" and r != 490)
        WX += tot.get((490, y, "X"), 0); WM += tot.get((490, y, "M"), 0)
        WXo, WMo = WX - tot.get((me, y, "X"), X), WM - tot.get((me, y, "M"), M)
        for key, codes in BILAT:
            if codes == {me}:
                continue
            x = sum(part.get((c, y, "X", p), 0) for p in codes)
            m = sum(part.get((c, y, "M", p), 0) for p in codes)
            pm = sum(tot.get((p, y, "M"), 0) for p in codes)   # partner's total imports
            px = sum(tot.get((p, y, "X"), 0) for p in codes)   # partner's total exports
            xs = 100 * x / X if X > 0 else None
            ms = 100 * m / M if M > 0 else None
            # Trade intensity: share of i's exports going to j / j's share of world imports (world excl. i); same for imports.
            tix = (x / X) / (pm / WMo) if X > 0 and pm > 0 and WMo > 0 else None
            tim = (m / M) / (px / WXo) if M > 0 and px > 0 and WXo > 0 else None
            if xs is None and ms is None:
                continue
            r3 = lambda v: "" if v is None else round(v, 3)
            bilat.append([c, y, key, r3(xs), r3(ms), r3(tix), r3(tim)])

# ---- Top partners (all partners, ranked by share), each year ----
names = {}
try:
    req = urllib.request.Request("https://comtradeapi.un.org/files/v1/app/reference/partnerAreas.json", headers={"User-Agent": "seasc-dashboard-bot"})
    with urllib.request.urlopen(req, timeout=60) as r:
        for d in json.load(r).get("results", []):
            names[int(d["id"])] = d.get("text", "")
except Exception as e:
    print("  partner names not available:", e)
names.update({490: "Taiwan*", 344: "Hong Kong", 410: "Korea", 842: "United States", 826: "United Kingdom", 699: "India",
              156: "China", 704: "Viet Nam", 418: "Lao PDR", 96: "Brunei", 410: "Korea", 643: "Russia", 784: "United Arab Emirates"})
SKIP = {0, 97, 899, 838, 839, 568, 577, 636, 637, 527, 473, 492, 290, 697}   # world, regions, areas nes, bunkers, free zones
top, byk = [], defaultdict(list)
for (c, y, f, p), v in part.items():
    if p not in SKIP and v > 0:
        byk[(c, y, f)].append((v, p))
for (c, y, f) in sorted(byk):
    T = part.get((c, y, f, 0), 0)
    if T <= 0:
        continue
    pv = sorted(byk[(c, y, f)], reverse=True)[:10]
    for rank, (v, p) in enumerate(pv, 1):
        top.append([c, y, f, rank, p, names.get(p, str(p)).replace(",", ""), round(100 * v / T, 3)])

if not series:
    sys.exit("No Comtrade indicators produced; leaving files untouched.")

def write(path, header, rows):
    rows.sort(key=lambda r: tuple(r[:3]))
    with open(path, "w", newline="") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(rows)

write("data/trade_series.csv", ["country", "indicator", "year", "value"], series)
write("data/trade_composition.csv", ["country", "year", "group", "share"], comp)
write("data/trade_partners.csv", ["country", "year", "flow", "partner", "share"], partners)
write("data/trade_top_partners.csv", ["country", "year", "flow", "rank", "partner_code", "partner", "share"], top)
write("data/trade_bilateral.csv", ["country", "year", "partner", "export_share", "import_share", "export_intensity", "import_intensity"], bilat)

with open("data/series.csv") as f:
    rows = [r for r in list(csv.reader(f))[1:] if not r[1].startswith("TRD.")]
rows += [[str(x) for x in r] for r in series]
rows.sort(key=lambda r: (r[0], r[1], int(r[2])))
with open("data/series.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["country", "indicator", "year", "value"]); w.writerows(rows)

json.dump({"updated": date.today().isoformat(), "source": "UN Comtrade (reported data; SITC Rev.3 to 2006, SITC Rev.4 from 2007, HS totals for partners, BEC Rev.4)",
           "calls": calls, "coverage": cover, "reporters_with_totals": len({r for (r, _, _) in tot}),
           "note": "Derived indicators only. Trade intensity = share of exports (imports) going to (coming from) a partner divided by that partner's share of world imports (exports), world excluding the reporter; Taiwan totals mirrored from partner reports. Technology groups follow Lall (2000). RCA uses world exports summed over all reporters."},
          open("data/trade_meta.json", "w"), indent=1)
for c, v in cover.items():
    print(c, v)
