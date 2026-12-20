"""Geoeconomics tab: how Southeast Asian economies are tied to the major powers, and whether
the economic data back up what the region's elites perceive.

Partners follow the ISEAS-Yusof Ishak Institute "State of Southeast Asia" survey question on
the most influential economic power: ASEAN, Australia, China, the EU, India, Japan, Korea,
the UK and the US.

Inputs (all already on the site unless marked new):
  trade_bilateral.csv       export and import shares by partner (UN Comtrade)
  geoecon_trade.csv  (new)  shares by end use: intermediate vs final goods (UN Comtrade BEC Rev.4)
  gvc_partners.csv          partner value added in exports, partner final demand absorbing
                            the economy's value added (ADB MRIO)
  net_partners.csv          GDP absorbed by partner final demand (ADB MRIO)
  ext_fdi.csv               inward FDI positions by source (IMF DIP)
  agreements.json           trade agreements in force with each partner
  shock_watch.json          US tariff rates (read by the page directly)
  geoecon_unga.csv   (new)  UN General Assembly vote agreement with each power
  SURVEY below       (hand-coded) State of Southeast Asia survey, transcribed from the reports

Writes data/geoecon.json.
"""
import csv, json, os
from collections import defaultdict
from datetime import date

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
SEA = ["BRN", "KHM", "IDN", "LAO", "MYS", "MMR", "PHL", "SGP", "THA", "TLS", "VNM"]
POW = ["CHN", "USA", "JPN", "EU", "KOR", "IND", "AUS", "GBR", "ASEAN"]
POW_NAME = {"CHN": "China", "USA": "United States", "JPN": "Japan", "EU": "EU", "KOR": "Korea", "IND": "India",
            "AUS": "Australia", "GBR": "UK", "ASEAN": "ASEAN (rest of Southeast Asia)", "RUS": "Russia"}

# ---------------------------------------------------------------- survey (hand-coded)
# ISEAS-Yusof Ishak Institute, The State of Southeast Asia survey reports (ASEAN Studies Centre).
# Respondents are opinion-makers (government, business, academia, civil society, media), not the public.
# Survey year = year the report is released; fieldwork runs from about November of the previous year
# to February of the survey year.
SRC = {
    2019: ("The State of Southeast Asia: 2019 Survey Report", "https://www.iseas.edu.sg/wp-content/uploads/2019/01/TheStateofSEASurveyReport_2019.pdf"),
    2021: ("The State of Southeast Asia: 2021 Survey Report", "https://iseas.edu.sg/wp-content/uploads/2021/01/The-State-of-SEA-2021-v2.pdf"),
    2022: ("The State of Southeast Asia: 2022 Survey Report", "https://www.iseas.edu.sg/wp-content/uploads/2022/02/The-State-of-SEA-2022_FA_Digital_FINAL.pdf"),
    2023: ("The State of Southeast Asia: 2023 Survey Report", "https://iseas.edu.sg/wp-content/uploads/2025/07/The-State-of-SEA-2023-Final-Digital-V4-09-Feb-2023.pdf"),
    2024: ("The State of Southeast Asia: 2024 Survey Report", "https://www.iseas.edu.sg/wp-content/uploads/2024/03/The-State-of-SEA-2024.pdf"),
    2025: ("The State of Southeast Asia: 2025 Survey Report", "https://iseas.edu.sg/wp-content/uploads/2025/03/The-State-of-SEA-2025-1.pdf"),
    2026: ("The State of Southeast Asia: 2026 Survey Report", "https://iseas.edu.sg/wp-content/uploads/2026/03/The-State-of-SEA-2026-Survey-Final-Single.pdf"),
}
ROWS = ["ASEAN", "BRN", "KHM", "IDN", "LAO", "MYS", "MMR", "PHL", "SGP", "THA", "VNM"]
# "If ASEAN were forced to align itself with one of the strategic rivals, which should it choose?"
# % choosing China (the rest chose the US). Values: ASEAN overall, then BRN KHM IDN LAO MYS MMR PHL SGP THA VNM; TLS from 2025.
FORCED = {
    2020: ([46.4, 69.1, 57.7, 52.0, 73.9, 60.7, 61.5, 17.5, 38.7, 52.1, 14.5], None, "2021 report, p. 33"),
    2021: ([43.8, 69.7, 46.2, 35.7, 80.0, 47.0, 51.9, 13.4, 34.2, 43.5, 16.0], None, "2022 report, p. 32"),
    2022: ([43.0, 64.2, 81.5, 44.3, 81.8, 43.0, 8.0, 16.5, 22.1, 42.7, 26.4], None, "2023 report, p. 37"),
    2023: ([38.9, 55.0, 26.9, 53.7, 41.1, 54.8, 32.2, 21.2, 38.9, 43.1, 22.1], None, "2024 report, p. 48"),
    2024: ([50.5, 70.1, 45.0, 73.2, 70.6, 75.1, 42.3, 16.7, 38.5, 52.2, 21.0], None, "2025 report, p. 47"),
    2025: ([47.7, 55.0, 43.0, 72.2, 51.0, 70.8, 42.3, 13.6, 47.1, 55.6, 26.5], 40.9, "2026 report, p. 49"),
    2026: ([52.0, 53.5, 39.0, 80.1, 49.7, 68.0, 38.6, 23.2, 66.3, 55.0, 40.8], 58.2, "2026 report, p. 49"),
}
FORCED_NOTE = ("ASEAN overall is the average of member states with equal weight. The 2021 report printed 38.5% for 2021 "
               "and 46.4% for 2020; the 2022 report reprinted 2021 as 43.8% (the equal-weighted average), which is used here. "
               "The 2020 figure is as printed (the equal-weighted average of the ten rows is 49.8%). From 2026 the overall includes Timor-Leste.")
# "Which country/regional organisation is the most influential economic power in Southeast Asia?" (% of respondents)
# Columns: ASEAN AUS CHN EU IND JPN KOR GBR USA (None = not offered that year)
IC = ["ASEAN", "AUS", "CHN", "EU", "IND", "JPN", "KOR", "GBR", "USA"]
N = None
INFL = {
    2019: ("2019 report, p. 21 (overall only; Russia 0.1%)", {"ASEAN": [10.7, N, 73.3, 1.7, 0.1, 6.2, N, N, 7.9]}),
    2021: ("2021 report, p. 21", {
        "ASEAN": [9.8, 0.3, 76.3, 1.3, 0.1, 4.4, 0.6, N, 7.4], "BRN": [24.2, 0, 66.7, 0, 0, 3.0, 3.0, N, 3.0],
        "KHM": [3.8, 3.8, 80.8, 7.7, 0, 0, 0, N, 3.8], "IDN": [13.2, 0, 70.5, 2.3, 0, 6.2, 1.6, N, 6.2],
        "LAO": [2.5, 0, 87.5, 0, 0, 0, 5.0, N, 5.0], "MYS": [9.4, 0.9, 76.9, 2.6, 0, 3.4, 0, N, 6.8],
        "MMR": [5.8, 0, 83.3, 1.3, 0, 5.1, 0, N, 4.5], "PHL": [14.9, 0, 59.7, 1.5, 0, 13.4, 0, N, 10.4],
        "SGP": [5.7, 0, 83.5, 0.6, 0.6, 2.5, 0, N, 7.0], "THA": [4.6, 0.8, 84.7, 0.8, 0, 3.8, 0, N, 5.3],
        "VNM": [16.6, 0, 65.7, 0, 0, 3.4, 0.6, N, 13.7]}),
    2022: ("2022 report, p. 21", {
        "ASEAN": [7.6, 0.5, 76.7, 1.7, 0.1, 2.6, 0.5, 0.5, 9.8], "BRN": [9.4, 0, 84.9, 0, 0, 1.9, 0, 1.9, 1.9],
        "KHM": [9.9, 0, 84.0, 1.2, 0, 0, 0, 0, 4.9], "IDN": [13.7, 1.5, 67.9, 0, 0, 5.3, 1.5, 1.5, 8.4],
        "LAO": [2.3, 0, 86.4, 6.8, 0, 0, 0, 0, 4.5], "MYS": [11.1, 0, 72.6, 1.5, 0, 3.0, 0, 0, 11.9],
        "MMR": [2.6, 0, 83.4, 1.4, 0, 4.3, 1.4, 0.9, 6.0], "PHL": [6.3, 0.8, 65.8, 2.8, 0, 5.3, 0.8, 0.3, 18.3],
        "SGP": [3.6, 0, 81.1, 1.4, 0, 1.8, 0, 0, 12.2], "THA": [7.7, 1.7, 69.2, 0.9, 0.9, 4.3, 1.7, 0, 13.7],
        "VNM": [9.7, 0.7, 71.5, 0.7, 0, 0.7, 0, 0, 16.7]}),
    2023: ("2023 report, p. 25", {
        "ASEAN": [15.0, 2.7, 59.9, 4.2, 0.7, 4.6, 1.0, 1.3, 10.5], "BRN": [10.0, 5.8, 44.2, 7.5, 4.2, 12.5, 2.5, 6.7, 6.7],
        "KHM": [19.4, 0.7, 75.4, 1.5, 0, 0, 0, 0.7, 2.2], "IDN": [19.0, 0, 71.1, 1.7, 0, 3.3, 0, 0, 5.0],
        "LAO": [29.9, 16.8, 20.6, 16.8, 0, 6.5, 1.9, 1.9, 5.6], "MYS": [12.1, 0.8, 65.3, 2.4, 0, 2.4, 1.6, 1.6, 13.7],
        "MMR": [4.3, 0.9, 72.2, 1.7, 0.9, 5.2, 0, 0.9, 13.9], "PHL": [25.3, 1.0, 36.4, 2.0, 0, 7.1, 1.0, 1.0, 26.3],
        "SGP": [10.6, 0.5, 70.7, 1.4, 1.0, 1.9, 0.5, 0, 13.5], "THA": [8.3, 0.7, 74.3, 2.8, 0.7, 3.5, 0, 0.7, 9.0],
        "VNM": [11.0, 0, 69.1, 4.4, 0, 3.7, 2.2, 0, 9.6]}),
    2024: ("2024 report, p. 35", {
        "ASEAN": [16.8, 0.5, 59.5, 2.8, 0.6, 3.7, 1.0, 0.8, 14.3], "BRN": [18.2, 1.3, 63.6, 1.3, 1.3, 2.6, 0, 3.9, 7.8],
        "KHM": [11.1, 0.5, 59.8, 4.8, 1.1, 1.1, 0, 1.6, 20.1], "IDN": [28.3, 1.1, 54.0, 1.1, 0, 5.3, 2.3, 0, 7.9],
        "LAO": [8.1, 0, 77.5, 4.4, 0, 0.6, 1.3, 0, 8.1], "MYS": [16.9, 0, 66.7, 0.4, 1.3, 4.4, 0.4, 0.4, 9.3],
        "MMR": [6.9, 0, 59.8, 5.8, 0.5, 5.8, 1.6, 0, 19.6], "PHL": [26.0, 0, 30.7, 3.7, 0.5, 8.8, 1.9, 0.5, 27.9],
        "SGP": [14.7, 1.1, 59.7, 0.4, 0.4, 2.6, 0, 0.7, 20.5], "THA": [8.5, 1.0, 70.6, 3.5, 0.5, 2.5, 1.5, 0.5, 11.4],
        "VNM": [29.0, 0, 53.0, 3.0, 0.5, 3.0, 1.0, 0, 10.5]}),
    2025: ("2025 report, p. 33", {
        "ASEAN": [14.8, 0.9, 56.4, 2.6, 1.9, 5.5, 1.5, 1.0, 15.4], "BRN": [16.1, 0.7, 51.7, 2.0, 3.4, 9.4, 4.0, 1.3, 11.4],
        "KHM": [11.0, 1.7, 45.9, 5.2, 3.5, 7.6, 2.9, 1.7, 20.3], "IDN": [27.8, 0.8, 56.0, 1.2, 0.4, 4.8, 0.4, 0.4, 8.3],
        "LAO": [11.3, 3.3, 49.0, 4.6, 6.6, 4.6, 2.6, 2.0, 15.9], "MYS": [13.8, 0.8, 69.6, 0.8, 0.4, 3.3, 0.8, 0.8, 9.6],
        "MMR": [12.9, 1.0, 59.3, 5.7, 1.0, 4.6, 1.0, 2.1, 12.4], "PHL": [18.4, 0, 36.9, 1.0, 0, 11.7, 1.0, 0.5, 30.6],
        "SGP": [10.3, 0, 68.6, 0.8, 1.7, 1.7, 0.8, 0, 16.1], "THA": [6.6, 0.5, 70.9, 2.0, 0.5, 5.1, 1.0, 1.5, 11.7],
        "VNM": [20.0, 0, 56.1, 2.6, 1.3, 2.6, 0, 0, 17.4], "TLS": [31.8, 0, 51.5, 1.5, 0, 1.5, 0, 0, 13.6]}),
    2026: ("2026 report, p. 37", {
        "ASEAN": [13.2, 1.8, 55.9, 3.0, 1.5, 7.1, 1.5, 0.7, 15.3], "BRN": [10.3, 2.6, 56.8, 2.6, 2.6, 10.3, 0.6, 1.3, 12.9],
        "KHM": [8.0, 3.0, 55.5, 8.0, 3.0, 7.5, 1.5, 0.0, 13.5], "IDN": [19.9, 2.5, 59.7, 1.7, 0.4, 5.9, 0.8, 0.0, 8.9],
        "LAO": [11.6, 4.5, 48.4, 6.5, 2.6, 5.8, 1.3, 1.9, 17.4], "MYS": [12.4, 0.5, 67.5, 0.0, 2.1, 3.6, 1.5, 0.0, 12.4],
        "MMR": [7.4, 1.6, 58.7, 5.3, 2.6, 7.9, 1.6, 2.6, 12.2], "PHL": [17.5, 0.0, 36.5, 0.9, 0.5, 14.7, 1.4, 0.9, 27.5],
        "SGP": [13.8, 0.8, 58.9, 1.2, 1.6, 3.3, 0.4, 0.8, 19.1], "THA": [8.8, 1.2, 56.1, 3.5, 1.2, 7.6, 2.9, 0.6, 18.1],
        "VNM": [17.4, 1.1, 57.1, 3.3, 0.0, 4.3, 1.1, 0.0, 15.8], "TLS": [17.9, 1.5, 59.7, 0.0, 0.0, 7.5, 3.0, 0.0, 10.4]}),
}
TRUST_2026 = {"JPN": 65.6, "EU": 55.9, "USA": 44.0, "CHN": 39.8, "IND": 38.5}   # 2026 report, p. 5 (highlights): % expressing trust


def rows(name):
    p = os.path.join(D, name)
    if not os.path.exists(p):
        return []
    with open(p, newline="") as f:
        return list(csv.DictReader(f))


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def series_from(recs, key_country, key_year, key_partner, fields, partner_map=None):
    """-> out[country][partner][field] = {year: value}; ASEAN = sum over other SEA partners."""
    out = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    for r in recs:
        c, y, p = r[key_country], int(r[key_year]), r[key_partner]
        if c not in SEA:
            continue
        if p in SEA:
            if p == c:
                continue
            p = "ASEAN"
        elif partner_map:
            p = partner_map.get(p, p)
        if p not in POW:
            continue
        for f in fields:
            v = num(r[f])
            if v is None:
                continue
            d = out[c][p][f]
            d[y] = d.get(y, 0.0) + v if p == "ASEAN" else v
    return out


def pack(d, nd=2):
    ys = sorted(d)
    return [ys, [round(d[y], nd) for y in ys]]


def main():
    out = {"updated": date.today().isoformat(), "powers": POW, "names": POW_NAME, "economies": SEA}
    # --- trade (gross, all goods)
    tb = series_from(rows("trade_bilateral.csv"), "country", "year", "partner", ["export_share", "import_share"])
    # --- trade by end use (new pull; may not exist yet)
    et = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    for r in rows("geoecon_trade.csv"):
        if r["partner"] in POW and r["country"] in SEA:
            et[r["country"]][r["partner"]][r["flow"] + "_" + r["cls"]][int(r["year"])] = float(r["share"])
    # --- value added (ADB MRIO)
    gv = series_from(rows("gvc_partners.csv"), "country", "year", "partner", ["fva_from_share", "vax_to_share"])
    npart = series_from(rows("net_partners.csv"), "country", "year", "partner", ["demand_gdp", "va_origin"])
    gtot = {(r["country"], int(r["year"])): num(r["fva_share"]) for r in rows("gvc.csv")}
    # --- FDI positions (IMF DIP); negative positions set to 0 for shares
    fdi = defaultdict(lambda: defaultdict(dict))
    for r in rows("ext_fdi.csv"):
        if r["source"] in POW and r["country"] in SEA and num(r["share"]) is not None:
            fdi[r["country"]][r["source"]][int(r["year"])] = max(0.0, num(r["share"]))
    # --- UN voting (new pull; may not exist yet)
    un = defaultdict(lambda: defaultdict(dict))
    for r in rows("geoecon_unga.csv"):
        un[r["country"]][r["partner"]][int(r["year"])] = float(r["agree"])

    E = {}
    for c in SEA:
        e = {}
        for p in POW:
            m = {}
            if tb[c][p]["export_share"]: m["x"] = pack(tb[c][p]["export_share"])
            if tb[c][p]["import_share"]: m["m"] = pack(tb[c][p]["import_share"])
            for k in ("X_int", "X_fin", "M_int", "M_fin"):
                if et[c][p][k]: m[k.lower()] = pack(et[c][p][k])
            if gv[c][p]["fva_from_share"]:
                # partner share of all foreign value added in exports
                d = {y: 100 * v / gtot[(c, y)] for y, v in gv[c][p]["fva_from_share"].items() if gtot.get((c, y))}
                m["vsrc"] = pack(d)
            if gv[c][p]["vax_to_share"]: m["vdst"] = pack(gv[c][p]["vax_to_share"])
            if npart[c][p]["demand_gdp"]: m["dgdp"] = pack(npart[c][p]["demand_gdp"])
            if fdi[c][p]: m["fdi"] = pack(fdi[c][p])
            if un[c].get(p): m["un"] = pack(un[c][p], 3)
            e[p] = m
        if un[c].get("RUS"):
            e["RUS"] = {"un": pack(un[c]["RUS"], 3)}
        E[c] = e
    out["series"] = E

    # --- data-based economic weight: each measure normalised to shares among the nine partners, then averaged
    COMP = [("x", "Exports"), ("m", "Imports"), ("vsrc", "Foreign value added in exports"), ("vdst", "Final demand absorbing value-added exports"), ("fdi", "Inward FDI positions")]
    out["index_components"] = COMP

    def comp_at(c, k, y, lag_max=0):
        vals = {}
        for p in POW:
            s = E[c][p].get(k)
            if not s:
                continue
            ys, vs = s
            best = None
            for yy, vv in zip(ys, vs):
                if yy <= y and y - yy <= lag_max:
                    best = vv
            if best is not None:
                vals[p] = best
        tot = sum(vals.values())
        if len(vals) < 5 or tot <= 0:
            return None
        return {p: 100 * v / tot for p, v in vals.items()}

    def index_at(c, y, lag=0):
        parts = {k: comp_at(c, k, y, lag) for k, _ in COMP}
        have = {k: v for k, v in parts.items() if v}
        if "x" not in have or "m" not in have:
            return None, []
        idx = {p: sum(v.get(p, 0) for v in have.values()) / len(have) for p in POW}
        return idx, list(have)

    IDX = {}
    for c in SEA:
        IDX[c] = {}
        for y in range(1995, date.today().year):
            idx, used = index_at(c, y)
            if idx:
                IDX[c][y] = {"w": {p: round(v, 2) for p, v in idx.items()}, "used": used}
    out["index"] = IDX

    # --- survey, and survey vs data (data year = survey year - 1; each measure may lag up to 2 more years)
    forced = {}
    for y, (vals, tls, src) in FORCED.items():
        forced[y] = {"src": src, "v": dict(zip(ROWS, vals))}
        if tls is not None:
            forced[y]["v"]["TLS"] = tls
    infl = {y: {"src": src, "v": {r: {IC[i]: v for i, v in enumerate(vals) if v is not None} for r, vals in tab.items()}} for y, (src, tab) in INFL.items()}
    out["survey"] = {"sources": {y: {"title": t, "url": u} for y, (t, u) in SRC.items()}, "forced": forced, "forced_note": FORCED_NOTE,
                     "influence": infl, "trust_2026": TRUST_2026}

    cmp_ = {}
    for sy, blk in infl.items():
        dy = sy - 1
        cmp_[sy] = {"data_year": dy, "rows": {}}
        region = defaultdict(list)
        # regional data average: the economies the survey's ASEAN overall covers (ASEAN-10; Timor-Leste from 2026)
        for r in SEA:
            if r == "TLS" and sy < 2026:
                continue
            idx, _ = index_at(r, dy, lag=2)
            if idx:
                for p in POW:
                    region[p].append(idx[p])
        for r, pv in blk["v"].items():
            if r == "ASEAN":
                continue
            idx, used = index_at(r, dy, lag=2)
            if not idx:
                continue
            keys = [p for p in POW if p in pv]
            tp = sum(pv[p] for p in keys)
            td = sum(idx[p] for p in keys)
            if tp <= 0 or td <= 0:
                continue
            cmp_[sy]["rows"][r] = {"used": used, "p": {p: round(100 * pv[p] / tp, 1) for p in keys}, "d": {p: round(100 * idx[p] / td, 1) for p in keys}}
        if region and "ASEAN" in blk["v"]:
            pv = blk["v"]["ASEAN"]; keys = [p for p in POW if p in pv]
            dm = {p: sum(region[p]) / len(region[p]) for p in keys}
            tp, td = sum(pv[p] for p in keys), sum(dm.values())
            cmp_[sy]["rows"]["ASEAN"] = {"used": [], "n": len(region["CHN"]), "p": {p: round(100 * pv[p] / tp, 1) for p in keys}, "d": {p: round(100 * dm[p] / td, 1) for p in keys}}
    out["compare"] = cmp_

    # --- agreements in force with each partner
    ag = json.load(open(os.path.join(D, "agreements.json")))
    AG = {c: {p: [] for p in POW} for c in SEA}
    for a in ag["agreements"]:
        if a["group"].startswith("Cooperation") or a["id"] == "E08":
            continue
        targets = set(a.get("pc") or []) & set(POW)
        if a["group"] == "ASEAN internal":
            targets = {"ASEAN"}
        for c, m in a["members"].items():
            if c not in SEA or not targets:
                continue
            if m["s"] == "P" and m.get("f"):
                st, yr = "in force", int(m["f"][:4])
            elif m["s"] == "S":
                st, yr = "signed", None
            else:
                continue
            for p in targets:
                AG[c][p].append({"id": a["id"], "short": a["short"], "year": yr, "status": st, "group": a["group"]})
    out["agreements"] = AG

    with open(os.path.join(D, "geoecon.json"), "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print("geoecon.json written:", sum(len(v) for v in IDX.values()), "economy-years in the index;",
          "end-use trade", "yes" if os.path.exists(os.path.join(D, "geoecon_trade.csv")) else "not yet",
          "; UN votes", "yes" if os.path.exists(os.path.join(D, "geoecon_unga.csv")) else "not yet")


if __name__ == "__main__":
    main()
