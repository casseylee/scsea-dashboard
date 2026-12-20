"""Shock watch: Taiwan crisis scenarios (a blockade or quarantine, and a conflict).

Forward-looking scenarios, not events. Each Southeast Asian economy's exposure is measured from data
already on the site, and a first-round income effect is built from published scenario assumptions that
the user can change on the page:

  chips and electronics   Taiwan's share of each economy's imports by electronics chain stage
                          (data/tech_flows.json, UN Comtrade, Taiwan mirrored), electronics and
                          transport-equipment value added (data/net_sectors.csv, ADB MRIO c14, c15),
                          cost-push from a rise in Taiwan's electronics prices (data/net_shock.csv,
                          source TWN = ADB code TAP, Leontief price model)
  partner demand          value added absorbed by final demand in Taiwan, China, the US, Japan, Korea,
                          the EU and others (data/net_partners.csv demand_gdp)
  shipping                merchandise imports from Northeast Asia (IMF IMTS), % of GDP
  sanctions, alignment    exports to the US and China (IMF IMTS), FDI positions by source (data/ext_fdi.csv)
  financial risk-off      currency fall in the Global Financial Crisis (history case gfc-2008), buffers
  proximity               migrant workers in Taiwan by nationality (Taiwan Ministry of Labor), labour force
                          (World Bank WDI SL.TLF.TOTL.IN via Data360)

Default partner GDP losses and chip output cuts follow Bloomberg Economics (Welch, Leonard, Cousin,
Orlik; January 2024, updated February 2026). Freight and risk-off settings are SEASC assumptions.
Standard library only. Run on its own to refresh the Taiwan case inside an existing shock_watch.json.
"""
import csv, json, os, sys

sys.path.insert(0, os.path.dirname(__file__))
import shock_watch as sw  # noqa: E402

D, SEA, num, r2 = sw.D, sw.SEA, sw.num, sw.r2
NEA = ["CHN", "HKG", "JPN", "KOR", "TWN"]
DEMAND_PARTNERS = ["TWN", "CHN", "HKG", "USA", "JPN", "KOR", "EU", "IND", "AUS"]

# Migrant workers in Taiwan with valid permits, end of October 2026 (industrial + social welfare).
# Taiwan Ministry of Labor, Workforce Development Agency, Table 12-3 "Foreign workers in Taiwan by
# nationality" (statdb.mol.gov.tw), checked 2026-12-20. Update when the table is next released.
WORKERS_TW = {"as_of": "2026-10", "IDN": 318554, "PHL": 193313, "THA": 71978, "VNM": 247339,
              "source": "Taiwan Ministry of Labor, Workforce Development Agency, foreign workers in Taiwan by nationality (end of October 2026)"}

BBG = "Bloomberg Economics (Welch, Leonard, Cousin and Orlik), 'The $10 trillion fight', January 2024, updated February 2026"
CASE = {
    "id": "taiwan-scenarios", "title": "Taiwan crisis scenarios", "type": "Scenario", "kind": "scenario",
    "summary": ("What a crisis over Taiwan could mean for Southeast Asia. Two scenarios: a blockade or quarantine "
                "of Taiwan by China, and a war that draws in the United States. Neither has happened; these are "
                "scenarios, not forecasts. Taiwan sits inside the region's production networks rather than at their "
                "edge: it makes most of the world's leading-edge chips and supplies components to factories in "
                "Malaysia, Vietnam, the Philippines, Singapore and Thailand. The shock would also reach the region "
                "through shipping lanes in the Taiwan Strait and the South China Sea, through sanctions and a "
                "collapse in demand in China and the United States at the same time, through a global flight from "
                "risk, and, for the Philippines above all, through proximity."),
    "scenarios": {
        "blockade": {
            "label": "Blockade or quarantine (one year)",
            "text": ("China cuts Taiwan off from trade by a blockade or a customs 'quarantine' for a year. "
                     "Taiwan's chips stop reaching the world; tariffs and sanctions rise but there is no fighting "
                     "between China and the US. Bloomberg Economics assumes advanced-electronics output falls 60% and "
                     "lagging-edge chip users 30-35%, US-China tariffs of 50%, and a two-standard-deviation rise in "
                     "global market volatility."),
            "demand": {"TWN": 12.5, "CHN": 8.9, "HKG": 8.9, "USA": 3.2, "JPN": 5.3, "KOR": 5.3, "EU": 5.3, "IND": 5.3, "AUS": 5.3},
            "demand_src": {"TWN": "BBG", "CHN": "BBG", "USA": "BBG", "HKG": "as China", "JPN": "world", "KOR": "world",
                           "EU": "world", "IND": "world", "AUS": "world"},
            "elec_cut": 60, "lag_cut": 35, "freight": 3, "risk": 0.5, "tw_price": 50,
            "cut_tw": 50, "cut_cn": 0, "tour": 10},
        "conflict": {
            "label": "Conflict: war over Taiwan (one year)",
            "text": ("A war in which China invades Taiwan and the United States is drawn in, lasting a year. "
                     "US-China trade stops, US allies impose heavy tariffs and sanctions on China, and shipping in "
                     "the Western Pacific is disrupted. Bloomberg Economics assumes advanced-electronics output "
                     "outside China falls 75-85% and lagging-edge chip users 62%, and a five-standard-deviation rise "
                     "in global market volatility; Taiwan's GDP falls about 40%."),
            "demand": {"TWN": 40, "CHN": 11, "HKG": 11, "USA": 6.6, "JPN": 14.7, "KOR": 23, "EU": 10.9, "IND": 8, "AUS": 9.6},
            "demand_src": {"TWN": "BBG", "CHN": "BBG", "USA": "BBG", "HKG": "as China", "JPN": "BBG", "KOR": "BBG",
                           "EU": "BBG", "IND": "BBG", "AUS": "world"},
            "elec_cut": 85, "lag_cut": 62, "freight": 8, "risk": 1.0, "tw_price": 100,
            "cut_tw": 100, "cut_cn": 60, "tour": 60}},
    "assumption_sources": [
        BBG + ": first-year GDP losses (war: Taiwan −40%, China −11%, US −6.6%, Korea −23%, Japan −14.7%, EU −10.9%, "
              "India −8%, world −9.6%; blockade: Taiwan −12.5%, China −8.9%, US −3.2%, world −5.3%) and chip output cuts.",
        "Rhodium Group, 'Eyes on the Prize: The Global Economic Costs of a Taiwan Blockade' (2022): more than US$2 trillion "
        "of economic activity at risk in a blockade.",
        "IISS (Foo, Nouwens and Shagina), 'The Impact of a Taiwan Strait Crisis or Conflict on the Malaysian Economy: "
        "Possible Scenarios', June 2026, for Malaysia only: in a year-long quarantine, air and sea links with Taiwan run at "
        "50% and tourists from Taiwan stop; in a war, exports to Taiwan stop, trade between China and its regional neighbours "
        "falls 40-80% and tourism from East Asia stops. SEASC uses these as defaults for the trade cut-off and tourism "
        "settings for all economies.",
        "SEASC assumptions: partners without a published figure take the world loss (Hong Kong follows China); freight and "
        "insurance surcharge on imports from Northeast Asia (normal freight and insurance are about 5-7% of import value); "
        "risk-off as a multiple of each currency's fall in the Global Financial Crisis; rise in Taiwan's electronics prices."],
    "benchmarks": {"MYS": {"source": "IISS (June 2026)", "crisis": [2.1, 4.1], "conflict": [24, 41],
                           "note": ("IISS adds gross losses of exports, tourism-industry value added (including domestic "
                                    "tourism) and FDI inflows, and its maximum war case assumes world trade halves. SEASC counts "
                                    "lost value added only. In a quarantine SEASC is a little higher, because it also counts "
                                    "weaker partner demand, chips and freight; in a war it is lower, mainly because of the gross "
                                    "counting and the smaller world-trade shock.")}},
    "philippines": [
        "The northernmost Philippine islands (Batanes) lie less than 200 km from Taiwan across the Bashi Channel, one of the "
        "routes Chinese and US naval forces would use to enter or leave the Western Pacific.",
        "Four of the nine sites under the 2014 US-Philippines Enhanced Defense Cooperation Agreement were added in April 2023, "
        "three of them in northern Luzon (two in Cagayan, one in Isabela) facing Taiwan, so a US-China war would raise the "
        "risk of the Philippines being drawn in."],
}


def wb_labour():
    """Latest labour force (WDI SL.TLF.TOTL.IN) for economies with workers in Taiwan, via World Bank Data360."""
    out = {}
    for c in WORKERS_TW:
        if c in ("as_of", "source"):
            continue
        t = sw.get(f"https://data360api.worldbank.org/data360/data?DATABASE_ID=WB_WDI&INDICATOR=WB_WDI_SL_TLF_TOTL_IN"
                   f"&REF_AREA={c}&timePeriodFrom=2018", tries=2, accept="application/json")
        vals = sorted((int(r["TIME_PERIOD"]), num(r["OBS_VALUE"])) for r in (json.loads(t).get("value", []) if t else [])
                      if num(r["OBS_VALUE"]))
        if vals:
            out[c] = vals[-1]
    return out


def latest(rows, key):
    """Latest-year row per key from a list of dicts with 'year'."""
    out = {}
    for r in rows:
        k = key(r)
        if k not in out or int(r["year"]) > int(out[k]["year"]):
            out[k] = r
    return out


def build(weo_, gfc=None, old=None):
    old = old or {}
    # IMF IMTS annual trade with Northeast Asia, the US and the world
    parts = "+".join(NEA + ["USA", "G001"])
    rows = sw.imf(f"IMF.STA,IMTS/{'+'.join(SEA)}.XG_FOB_USD+MG_CIF_USD.{parts}.A?startPeriod=2022")
    tr = {}
    for r in rows:
        v = num(r["OBS_VALUE"])
        if v is not None:
            tr.setdefault(r["COUNTRY"], {}).setdefault(int(r["TIME_PERIOD"][:4]), {})[(r["INDICATOR"][:1], r["COUNTERPART_COUNTRY"])] = v / 1e6
    # ADB MRIO outputs already on the site
    npart = latest([r for r in csv.DictReader(open(D("net_partners.csv")))], lambda r: (r["country"], r["partner"]))
    nsec = latest([r for r in csv.DictReader(open(D("net_sectors.csv"))) if r["sector"] in ("c14", "c15")], lambda r: (r["country"], r["sector"]))
    shock = [r for r in csv.DictReader(open(D("net_shock.csv"))) if r["source"] == "TWN"]
    sy = max(int(r["year"]) for r in shock) if shock else None
    shock = [r for r in shock if int(r["year"]) == sy]
    fdi = latest([r for r in csv.DictReader(open(D("ext_fdi.csv"))) if r["share"] and r["source"] in ("CHN", "HKG", "USA", "TWN")],
                 lambda r: (r["country"], r["source"]))
    # Comtrade electronics chain: Taiwan's share of each economy's imports, and of its exports, by stage
    tf = json.load(open(D("tech_flows.json")))
    elec = tf["chains"]["elec"]
    chain = {"stages": elec["stages"], "years": {}}
    for y, Y in elec["years"].items():
        fl = Y["flows"]
        m, x = {}, {}
        for c in SEA:
            for st in range(len(elec["stages"])):
                tot = sum(f[3] for f in fl if f[0] == st and f[2] == c)
                tw = sum(f[3] for f in fl if f[0] == st and f[2] == c and f[1] == "TWN")
                if tot >= 0.01:
                    m.setdefault(c, {})[st] = round(100 * tw / tot, 1)
                tot = sum(f[3] for f in fl if f[0] == st and f[1] == c)
                tw = sum(f[3] for f in fl if f[0] == st and f[1] == c and f[2] == "TWN")
                if tot >= 0.01:
                    x.setdefault(c, {})[st] = round(100 * tw / tot, 1)
        chain["years"][y] = {"imp": m, "exp": x}
    cy = max(chain["years"])
    lab = wb_labour() or old.get("labour", {})
    gv = latest([r for r in csv.DictReader(open(D("gvc.csv"))) if num(r["exports"])], lambda r: r["country"])
    tour = {}
    for r in sw.imf(f"IMF.STA,BOP/{'+'.join(SEA)}.CD_T.SD.USD.A?startPeriod=2019"):   # travel credits, US$
        v = num(r["OBS_VALUE"])
        y = int(r["TIME_PERIOD"][:4])
        if v and (r["COUNTRY"] not in tour or y > tour[r["COUNTRY"]][0]):
            tour[r["COUNTRY"]] = (y, v)
    for c in SEA:                                   # fall back to WDI tourism receipts (to 2019, before COVID)
        if c in tour:
            continue
        t = sw.get(f"https://data360api.worldbank.org/data360/data?DATABASE_ID=WB_WDI&INDICATOR=WB_WDI_ST_INT_RCPT_CD"
                   f"&REF_AREA={c}&timePeriodFrom=2015&timePeriodTo=2019", tries=2, accept="application/json")
        vals = sorted((int(r["TIME_PERIOD"]), num(r["OBS_VALUE"])) for r in (json.loads(t).get("value", []) if t else []) if num(r["OBS_VALUE"]))
        if vals:
            tour[c] = vals[-1]
    if not tour:
        tour = {c: tuple(e["tour_raw"]) for c, e in (old.get("econ") or {}).items() if e.get("tour_raw")}
    buf = sw.buffers()
    econ = {}
    for c in SEA:
        e = {}
        ty = max(tr.get(c, {}) or [0])
        t = tr.get(c, {}).get(ty, {})
        gdp = ((weo_.get(c, {}).get("NGDPD") or {}).get(str(ty)))
        if t and gdp:
            g = gdp / 1e6
            e["trade_year"] = ty
            e["m_nea"] = r2(100 * sum(t.get(("M", p), 0) for p in NEA) / g)
            if ("M", "TWN") in t:                # some economies do not report trade with Taiwan to the IMF
                e["m_tw"] = r2(100 * t[("M", "TWN")] / g)
            if ("X", "TWN") in t:
                e["x_tw"] = r2(100 * t[("X", "TWN")] / g)
            e["x_us"] = r2(100 * t.get(("X", "USA"), 0) / g)
            e["x_cn"] = r2(100 * (t.get(("X", "CHN"), 0) + t.get(("X", "HKG"), 0)) / g)
            if t.get(("M", "G001")) and ("M", "TWN") in t:
                e["m_tw_sh"] = r2(100 * t.get(("M", "TWN"), 0) / t[("M", "G001")], 1)
        dem = {p: r2(num(npart[(c, p)]["demand_gdp"]), 3) for p in DEMAND_PARTNERS if (c, p) in npart}
        if dem:
            e["demand"] = dem
            e["demand_year"] = int(npart[(c, "TWN")]["year"]) if (c, "TWN") in npart else None
            e["va_tw"] = r2(num(npart[(c, "TWN")]["va_origin"]), 3) if (c, "TWN") in npart else None
        for k, s in (("va14", "c14"), ("va15", "c15")):
            if (c, s) in nsec:
                e[k] = r2(num(nsec[(c, s)]["va_share"]), 3)
        sh = {r["sector"]: num(r["impact"]) for r in shock if r["country"] == c}
        if sh:
            e["cp_tw14"] = r2(sh.get("c14"), 4)
            e["cp_tw"] = {k: r2(v, 4) for k, v in sh.items()}
        ch = chain["years"][cy]["imp"].get(c, {})
        if ch:
            e["chip_tw"] = ch.get(2)
            e["comp_tw"] = ch.get(3)
        f = {s: num(fdi[(c, s)]["share"]) for s in ("CHN", "HKG", "USA", "TWN") if (c, s) in fdi}
        if f:
            e["fdi_cn"] = r2((f.get("CHN") or 0) + (f.get("HKG") or 0), 1)
            e["fdi_us"] = r2(f.get("USA"), 1)
            e["fdi_tw"] = r2(f.get("TWN"), 1)
        if gfc and (gfc.get("channels") or {}).get(c, {}).get("fx_max") is not None:
            e["gfc_fx"] = gfc["channels"][c]["fx_max"]
        if c in WORKERS_TW:
            e["workers_tw"] = WORKERS_TW[c]
            if c in lab:
                e["workers_tw_lf"] = r2(100 * WORKERS_TW[c] / lab[c][1], 2)
        if c in gv:
            e["dva_x"] = r2(num(gv[c]["dva"]) / num(gv[c]["exports"]), 3)
        if c in tour:
            g = ((weo_.get(c, {}).get("NGDPD") or {}).get(str(tour[c][0])))
            e["tour_raw"] = list(tour[c])
            if g:
                e["tour"], e["tour_year"] = r2(100 * tour[c][1] / g), tour[c][0]
        b = buf.get(c, {})
        if b.get("reserves_m"):
            e["reserves_m"] = b["reserves_m"]
        if b.get("severe_loss5") is not None:
            e["severe_loss5"] = b["severe_loss5"]
        w = weo_.get(c, {})
        for k, i in (("debt", "GGXWDG_NGDP"), ("fb", "GGXCNL_NGDP"), ("ca", "BCA_NGDPD")):
            v = (w.get(i) or {}).get("2026")
            if v is not None:
                e[k] = r2(v, 1)
        econ[c] = e
    print("Taiwan scenarios: economies", sorted(c for c in econ if econ[c]), "cost-push year", sy, "chain year", cy)
    return {**CASE, "econ": econ, "chain": chain, "chain_year": cy, "io_year": sy, "workers": WORKERS_TW,
            "labour": {c: list(v) for c, v in lab.items()},
            "sources": ["ADB Multiregional Input-Output Tables (data/net_partners.csv, net_sectors.csv, net_shock.csv)",
                        "UN Comtrade via data/tech_flows.json (electronics chain; Taiwan mirrored)",
                        "IMF International Trade in Goods by partner (IMF.STA:IMTS)", "IMF World Economic Outlook",
                        "IMF Direct Investment Positions (data/ext_fdi.csv)", WORKERS_TW["source"],
                        "World Bank WDI labour force (SL.TLF.TOTL.IN)", "IMF Balance of Payments, travel credits (IMF.STA:BOP)",
                        "ADB MRIO domestic value added in exports (data/gvc.csv)", BBG,
                        "IISS, 'The Impact of a Taiwan Strait Crisis or Conflict on the Malaysian Economy', June 2026"]}


def main():
    """Refresh only the Taiwan case inside data/shock_watch.json."""
    out = json.load(open(D("shock_watch.json")))
    w, _ = sw.weo()
    gfc = next((c for c in out["cases"] if c["id"] == "gfc-2008"), None)
    old = next((c for c in out["cases"] if c["id"] == CASE["id"]), None)
    case = build(w, gfc, old)
    cs = [c for c in out["cases"] if c["id"] != CASE["id"]]
    k = next((i for i, c in enumerate(cs) if c.get("kind") == "history"), len(cs))
    out["cases"] = cs[:k] + [case] + cs[k:]
    json.dump(out, open(D("shock_watch.json"), "w"), indent=0, separators=(",", ":"))
    print("updated Taiwan case in data/shock_watch.json")


if __name__ == "__main__":
    main()
