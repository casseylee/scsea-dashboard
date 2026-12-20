"""Shock watch: data for dated case studies of external shocks (Shock watch tab).

Each case in CASES gets a block in data/shock_watch.json. The first case is the 2026 Middle East
conflict (US-Israel war with Iran, from 28 February 2026; Strait of Hormuz disrupted). The tab
presents exposure and scenarios, not measured impacts: annual national accounts for 2026 are not
yet available. Monthly signals (prices, trade with the Gulf, consumer inflation) show what has
happened so far.

Inputs (all public, reuse allowed with attribution):
  data/ext_fin.csv            IMF Primary Commodity Prices (from fetch_external.py)
  IMF CPI (IMF.STA,CPI)       monthly consumer prices, year-on-year %, headline and COICOP groups
  IMF IMTS (IMF.STA,IMTS)     monthly merchandise trade by partner (Gulf economies and world)
  IMF WEO (IMF.RES,WEO)       GDP in US$, fiscal balance, government debt, current account, inflation
  IMF FFS (IMF.STA,FFS)       fossil-fuel subsidies (Black et al. 2023), explicit subsidies % of GDP,
                              retail price vs supply cost by fuel
  World Bank/KNOMAD (Data360) remittance inflows (WB_KNOMAD_MRI) and Bilateral Remittance
                              Estimates (WB_KNOMAD_BRE, 2021), CC BY 4.0; earlier values kept on failure
  data/series.csv, imf_series.csv, turning_points.json   buffers already on the site
  Russia-Ukraine war 2022 (WAR_CASE): IMF PCPS prices of energy, grains, vegetable oils, fertiliser and metals;
                              IMF IMTS trade with Russia and Ukraine; World Bank WDI fuel and food shares of
                              merchandise trade (via Data360, CC BY 4.0); data/fx.json (gross inflows);
                              data/policy_measures.csv (2022 energy-shock measures); through Europe:
                              IMF IMTS exports to the EU, data/net_partners.csv (EU final demand),
                              data/ext_fdi.csv (EU FDI), data/ext_partners.csv (EU growth), BIS consolidated
                              banking statistics (stats.bis.org, claims of European banks)
The input-output scenario (data/shock_energy*.csv) comes from mrio_network.energy() in the ADB MRIO
workflow. Standard library only.
"""
import csv, io, json, os, time, urllib.request
from datetime import date

ROOT = os.path.join(os.path.dirname(__file__), "..")
D = lambda f: os.path.join(ROOT, "data", f)
SEA = ["BRN", "KHM", "IDN", "LAO", "MYS", "MMR", "PHL", "SGP", "THA", "TLS", "VNM"]
IMF = "https://api.imf.org/external/sdmx/2.1/data/"
HDR = {"User-Agent": "SEASC-dashboard-data-pipeline/1.0 (+https://seasc.org)",
       "Accept": "application/vnd.sdmx.data+csv;version=1.0.0"}
GULF = {"SAU": "Saudi Arabia", "ARE": "United Arab Emirates", "QAT": "Qatar", "KWT": "Kuwait",
        "OMN": "Oman", "BHR": "Bahrain", "IRN": "Iran", "IRQ": "Iraq"}
COMMOD = {"POILAPSP": "Crude oil (average of Brent, WTI, Dubai)", "PNGASJP": "LNG, Asia (Japan import price)",
          "PCOALAU": "Coal (Australia)", "PNRG": "Energy index", "PFOOD": "Food index"}
CPI_GROUPS = {"_T": "Headline", "CP01": "Food and non-alcoholic beverages",
              "CP04": "Housing, water, electricity, gas and other fuels", "CP07": "Transport"}

CASES = [{
    "id": "mideast-2026",
    "title": "Middle East conflict 2026", "type": "Temporary shock",
    "start": "2026-02-28",
    "first_month": "2026-03",                       # first full month of the shock
    "baseline": ["2025-12", "2026-01", "2026-02"],  # pre-shock months for price and inflation comparisons
    "trade_base_year": 2025,
    "summary": ("US and Israeli strikes on Iran from 28 February 2026, retaliation across the Gulf and "
                "disruption of shipping through the Strait of Hormuz, through which about a fifth of "
                "world oil and LNG trade passes. A ceasefire collapsed in July and attacks continue. "
                "Southeast Asia is exposed mainly through energy import bills, pass-through to prices, "
                "fuel subsidies, trade with the Gulf and remittances from workers there."),
    "events": ["2026-02-28", "2026-03-24", "2026-07-08"],
}]


# Historical cases: realised transmission, compared across economies. Output losses and scars for the
# same episodes are on the Crises tab (data/crisis.json), which these entries link to.
HIST_CASES = [
    {"id": "covid-2020", "crisis": "covid", "title": "COVID-19 2020", "type": "Temporary shock", "start": "2020-01-30", "first_month": "2020-02",
     "baseline": ["2019-08", "2019-09", "2019-10", "2019-11", "2019-12", "2020-01"], "pre_year": 2019, "hit_year": 2020,
     "summary": ("The pandemic hit through lockdowns at home and abroad, a collapse in tourism and travel, a brief "
                 "fall in demand for manufactures followed by a boom in electronics, and a short spell of capital "
                 "outflows in March 2020. Oil prices collapsed. Governments and central banks eased on a large scale.")},
    {"id": "gfc-2008", "crisis": "gfc", "title": "Global Financial Crisis 2008", "type": "Global shock", "start": "2008-09-15", "first_month": "2008-09",
     "baseline": ["2008-03", "2008-04", "2008-05", "2008-06", "2008-07", "2008-08"], "pre_year": 2007, "hit_year": 2009,
     "summary": ("The collapse of Lehman Brothers on 15 September 2008 turned a US housing and banking crisis into a "
                 "global one. Southeast Asia was hit mainly through trade, as demand for manufactures in the US, Europe "
                 "and Japan fell sharply, and through a sudden stop in portfolio flows. Banks in the region had little "
                 "exposure to the toxic assets, and commodity prices fell from their mid-2008 peak.")},
    {"id": "afc-1997", "crisis": "afc", "title": "Asian Financial Crisis 1997", "type": "Crisis", "start": "1997-07-02", "first_month": "1997-07",
     "baseline": ["1997-01", "1997-02", "1997-03", "1997-04", "1997-05", "1997-06"], "pre_year": 1996, "hit_year": 1998,
     "summary": ("The float of the Thai baht on 2 July 1997 set off a run on currencies that had been pegged to the US "
                 "dollar, followed by banking and corporate debt crises in Thailand, Indonesia, Korea and Malaysia. The "
                 "shock came from within the region: capital flight, collapsing currencies and broken balance sheets, "
                 "rather than a fall in world demand.")},
]
# Russia-Ukraine war: a past shock (realised data, like HIST_CASES) with its own channels (WAR): prices of
# what Russia and Ukraine sell, gainers and losers by net fuel and food trade, direct trade with the two,
# fuel subsidies (2022 measures coded on the Policy horizons tab), and Fed tightening and capital flows.
WAR_CASE = {"id": "ukraine-2022", "crisis": "ukraine", "title": "Russia–Ukraine war 2022", "type": "Temporary shock",
            "start": "2022-02-24", "first_month": "2022-03",
            "baseline": ["2021-08", "2021-09", "2021-10", "2021-11", "2021-12", "2022-01"], "pre_year": 2021, "hit_year": 2022,
            "summary": ("Russia's invasion of Ukraine on 24 February 2022 sent prices of oil, gas, coal, wheat, vegetable "
                        "oils and fertiliser sharply higher, as sanctions and the blockade of Black Sea ports cut supply. "
                        "Southeast Asia trades little with Russia or Ukraine directly, so the war reached the region "
                        "mainly through prices: net importers of fuel and food lost income and saw inflation rise, while "
                        "exporters of coal, gas and palm oil gained. Governments answered with fuel subsidies. The "
                        "inflation the war fed abroad pushed the US Federal Reserve into its fastest tightening in four "
                        "decades, which drew capital out of the region and weakened its currencies in 2022.")}
WAR_PRICES = {"POILAPSP": "Crude oil", "PNGASEU": "Natural gas, Europe", "PNGASJP": "LNG, Asia", "PCOALAU": "Coal (Australia)",
              "PWHEAMT": "Wheat", "PMAIZMT": "Maize", "PSUNO": "Sunflower oil", "PPOIL": "Palm oil",
              "PUREA": "Urea (fertiliser)", "PPOTASH": "Potash (fertiliser)", "PNICK": "Nickel", "PALUM": "Aluminium"}
WAR_INDEX = {"PNRG": "Energy index", "PFOOD": "Food index"}          # used for the first-round income effect
WAR_PARTNERS = {"RUS": "Russia", "UKR": "Ukraine"}
EU = "G998"                                                          # IMF IMTS code for the European Union
BIS_EUR = ["AT", "BE", "CH", "DE", "ES", "FR", "GB", "IE", "IT", "NL", "SE"]   # European bank nationalities in BIS CBS
BIS_ISO2 = {"BRN": "BN", "KHM": "KH", "IDN": "ID", "LAO": "LA", "MYS": "MY", "MMR": "MM", "PHL": "PH", "SGP": "SG",
            "THA": "TH", "TLS": "TL", "VNM": "VN"}
WAR_WDI = {"TX.VAL.FUEL.ZS.UN": "fx", "TM.VAL.FUEL.ZS.UN": "fm", "TX.VAL.FOOD.ZS.UN": "dx", "TM.VAL.FOOD.ZS.UN": "dm"}

# Persistent shift: US-China trade conflict. Tariff rates are headline US rates by legal basis and date,
# checked against official orders and law-firm summaries (see TARIFF_SOURCES); they exclude MFN duties,
# Section 232 sectoral tariffs and product exemptions.
SHIFT_CASE = {
    "id": "us-china-2018", "title": "US–China trade conflict, 2018–present", "type": "Persistent shift",
    "start": "2018-07-06", "phases": [
        {"id": "tw1", "label": "First trade war (2018–19)", "from": 2017, "to": 2019},
        {"id": "t2", "label": "Trump 2.0 tariffs (2025–)", "from": 2024, "to": 2025, "first_month": "2025-04"}],
    "summary": ("US tariffs on China from July 2018 (25% on about US$250 billion of imports, 7.5% on a further "
                "US$120 billion) set off trade and investment diversion towards Southeast Asia, often through "
                "China-linked supply chains. From April 2025 the US also tariffed Southeast Asian exporters "
                "directly. The Supreme Court struck down the IEEPA tariffs on 20 February 2026; a 10% Section 122 "
                "tariff followed until 23 July 2026, then Section 301 forced-labour tariffs from 24 July 2026, and on "
                "25 November 2026 USTR proposed higher Section 301 tariffs over structural excess capacity. "
                "This is a persistent change in the rules of trade rather than a one-off shock: it works through "
                "trade, FDI and value chains over years."),
    "tariffs": {
        "cols": ["Announced 2 Apr 2025 (IEEPA)", "In force 7 Aug 2025 – 20 Feb 2026 (IEEPA)",
                 "24 Feb – 23 Jul 2026 (Section 122)", "From 24 Jul 2026 (Section 301, forced labour)",
                 "Proposed 25 Nov 2026 (Section 301, excess capacity; not in force)"],
        "now_col": 3, "proposed_col": 4,
        "rates": {"BRN": [24, 25, 10, None, None], "KHM": [49, 19, 10, 10, 18], "IDN": [32, 19, 10, 10, 18],
                  "LAO": [48, 40, 10, None, None], "MYS": [24, 19, 10, 10, 18], "MMR": [44, 40, 10, None, None],
                  "PHL": [17, 19, 10, 12.5, None], "SGP": [10, 10, 10, 12.5, 20], "THA": [36, 19, 10, 12.5, 18],
                  "TLS": [10, 10, 10, None, None], "VNM": [46, 20, 10, 12.5, 35]},
        "notes": ["Rates are additional to MFN duties. Goods under Section 232 tariffs (steel, aluminium, autos, "
                  "copper and others) and listed exemptions (for example electronics in 2025) are excluded.",
                  "Transshipped goods faced 40% under the August 2025 order.",
                  "Blank in the forced-labour column: not among the 60 economies covered by the Section 301 forced-labour "
                  "action, so no country-specific US tariff beyond MFN and sectoral duties.",
                  "Excess-capacity proposals (25 November 2026) are ceilings ('up to'), net of existing Section 301 "
                  "tariffs, so they would replace rather than add to the forced-labour rate. Alternatives: Vietnam 20% and "
                  "Singapore 10% with a reciprocal trade agreement; Cambodia, Indonesia, Malaysia and Thailand up to 25% if "
                  "consultations are unsatisfactory. Comments due 5 January 2027, hearings from 25 January 2027; no "
                  "effective date set. The Philippines was not among the 14 economies."],
        "alt": {"VNM": "20% with an agreement", "SGP": "10% with an agreement", "KHM": "up to 25% if consultations fail",
                "IDN": "up to 25% if consultations fail", "MYS": "up to 25% if consultations fail", "THA": "up to 25% if consultations fail"},
        "sources": ["Executive Order 14257 (2 April 2025) and the 31 July 2025 order amending reciprocal rates, via DFDL legal update",
                    "Learning Resources v. Trump, US Supreme Court, 20 February 2026",
                    "USTR Section 301 forced-labour final action, 23 July 2026, via Holland & Knight (July 2026) and Global Trade Alert",
                    "USTR press release, 'USTR Makes Determinations and Proposes Actions in 14 Section 301 Investigations Relating to Structural Excess Capacity', 25 November 2026, and Holland & Knight (November 2026)"]},
}

HIST_WORLD = {"POILAPSP": "Crude oil", "PALLMETA": "Metals index", "PFOOD": "Food index", "FEDPOL": "US policy rate",
              "UST10": "US 10-year Treasury yield"}


def get(url, tries=4, accept=None):
    h = dict(HDR)
    if accept:
        h["Accept"] = accept
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=240) as r:
                return r.read().decode("utf-8")
        except Exception as exc:
            print(f"  retry {k + 1} {url[:90]}: {exc}")
            time.sleep(6 * (k + 1))
    return None


def imf(path):
    t = get(IMF + path)
    return list(csv.DictReader(io.StringIO(t))) if t else []


def num(v):
    try:
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def month(p):            # '2026-M03' -> '2026-03'
    return p.replace("-M", "-")[:7]


def r2(v, d=2):
    return None if v is None else round(v, d)


def commodities(case):
    rows = [r for r in csv.DictReader(open(D("ext_fin.csv"))) if r["series"] in COMMOD]
    out = {}
    for s, name in COMMOD.items():
        ser = sorted((r["period"], float(r["value"])) for r in rows if r["series"] == s)
        base = [v for p, v in ser if p in case["baseline"]]
        if not base or not ser:
            continue
        b = sum(base) / len(base)
        after = [(p, v) for p, v in ser if p >= case["first_month"]]
        pk = max(after, key=lambda t: t[1]) if after else None
        out[s] = dict(name=name, base=r2(b), latest=ser[-1][0],
                      chg_latest=r2(100 * (ser[-1][1] / b - 1), 1),
                      chg_avg=r2(100 * (sum(v for _, v in after) / len(after) / b - 1), 1) if after else None,
                      peak=pk[0] if pk else None, chg_peak=r2(100 * (pk[1] / b - 1), 1) if pk else None,
                      series=[[p, r2(v, 1)] for p, v in ser if p >= "2024-01"])
    return out


def cpi():
    rows = imf(f"IMF.STA,CPI/{'+'.join(SEA)}.CPI.{'+'.join(CPI_GROUPS)}.YOY_PCH_PA_PT.M?startPeriod=2024-01")
    out = {}
    for r in rows:
        v = num(r["OBS_VALUE"])
        if v is None:
            continue
        out.setdefault(r["COUNTRY"], {}).setdefault(r["COICOP_1999"], {})[month(r["TIME_PERIOD"])] = round(v, 2)
    print("CPI economies:", sorted(out))
    return out


def trade():
    parts = "+".join(list(GULF) + ["G001"])   # G001 = world
    rows = imf(f"IMF.STA,IMTS/{'+'.join(SEA)}.MG_CIF_USD+XG_FOB_USD.{parts}.M?startPeriod=2024-01")
    m = {}
    for r in rows:
        v = num(r["OBS_VALUE"])
        if v is None:
            continue
        flow = "m" if r["INDICATOR"].startswith("MG") else "x"
        key = (r["COUNTRY"], flow, month(r["TIME_PERIOD"]))
        e = m.setdefault(key, {"gulf": 0.0, "world": None, "n": 0})
        if r["COUNTERPART_COUNTRY"] == "G001":
            e["world"] = v / 1e6
        else:
            e["gulf"] += v / 1e6
            e["n"] += 1
    out = {}
    for (c, f, p), e in m.items():
        if e["n"]:
            out.setdefault(c, {}).setdefault(f, {})[p] = [round(e["gulf"], 1), None if e["world"] is None else round(e["world"], 1)]
    # annual, by partner, for the base year
    rows = imf(f"IMF.STA,IMTS/{'+'.join(SEA)}.MG_CIF_USD+XG_FOB_USD.{parts}.A?startPeriod=2023")
    ann = {}
    for r in rows:
        v = num(r["OBS_VALUE"])
        if v is None:
            continue
        flow = "m" if r["INDICATOR"].startswith("MG") else "x"
        ann.setdefault(r["COUNTRY"], {}).setdefault(flow, {}).setdefault(r["TIME_PERIOD"][:4], {})[r["COUNTERPART_COUNTRY"]] = round(v / 1e6, 1)
    print("IMTS monthly economies:", sorted(out), "annual:", sorted(ann))
    return out, ann


def weo():
    ids = ["NGDPD", "GGXCNL_NGDP", "GGXWDG_NGDP", "BCA_NGDPD", "PCPIPCH", "NGDP_RPCH"]
    rows = imf(f"IMF.RES,WEO/{'+'.join(SEA)}.{'+'.join(ids)}.A?startPeriod=2015")
    out, rel = {}, None
    for r in rows:
        v = num(r["OBS_VALUE"])
        if v is None:
            continue
        rel = rel or (r.get("PUBLICATION_DATE") or "")[:10]
        out.setdefault(r["COUNTRY"], {}).setdefault(r["INDICATOR"], {})[r["TIME_PERIOD"][:4]] = round(v, 3)
    return out, rel


def subsidies():
    rows = imf(f"IMF.STA,FFS/{'+'.join(SEA)}?startPeriod=2022&endPeriod=2022")
    out = {}
    for r in rows:
        v = num(r["OBS_VALUE"])
        if v is None:
            continue
        c, st, f, t = r["COUNTRY"], r["SUB_TYPE"], r["FFS"], r["TYPE_OF_TRANSFORMATION"]
        e = out.setdefault(c, {"year": int(r["TIME_PERIOD"][:4])})
        if st == "EX" and t == "POGDP_PT":
            e["ex_" + f.lower()] = round(v, 3)
        elif st in ("EX_MIT_RP", "EX_MIT_SUP_CO") and f in ("GSO_ALL", "DIE_ALL", "LPG_ALL"):
            e[("rp_" if st == "EX_MIT_RP" else "sc_") + f[:3].lower()] = v
    for e in out.values():          # retail price relative to supply cost, % gap (negative = below cost)
        for k in ("gso", "die", "lpg"):
            rp, sc = e.pop("rp_" + k, None), e.pop("sc_" + k, None)
            if rp is not None and sc:
                e["gap_" + k] = round(100 * (rp / sc - 1), 1)
    print("FFS economies:", sorted(out))
    return out


def knomad_get(q):
    out, skip = [], 0
    while True:
        t = get(f"https://data360api.worldbank.org/data360/data?DATABASE_ID=WB_KNOMAD&{q}&skip={skip}",
                accept="application/json")
        if not t:
            return None
        d = json.loads(t)
        out += d.get("value", [])
        skip += len(d.get("value", []))
        if not d.get("value") or skip >= d.get("count", 0):
            return out


def remittances(old, weo_):
    """KNOMAD (World Bank Data360): inward remittances (US$ m, latest year) and the share sent from
    Gulf economies in the bilateral remittance estimates (2021, allocated by migrant stocks and incomes)."""
    out = {}
    for c in SEA:
        inw = knomad_get(f"INDICATOR=WB_KNOMAD_MRI&REF_AREA={c}")
        bre = knomad_get(f"INDICATOR=WB_KNOMAD_BRE&COMP_BREAKDOWN_1=WB_KNOMAD_{c}")
        if inw is None or bre is None:
            if c in old:
                out[c] = old[c]
            continue
        e = {}
        vals = sorted((int(r["TIME_PERIOD"]), num(r["OBS_VALUE"])) for r in inw if num(r["OBS_VALUE"]) is not None)
        if vals:
            y, v = vals[-1]
            gdp = (weo_.get(c, {}).get("NGDPD") or {}).get(str(y))
            e.update(year=y, usd_m=round(v, 1), gdp=r2(100 * v * 1e6 / gdp) if gdp else None)
        by = {r["REF_AREA"]: num(r["OBS_VALUE"]) for r in bre if num(r["OBS_VALUE"]) is not None}
        tot = by.get("WLD") or sum(v for k, v in by.items() if k != "WLD")
        if tot:
            g = {k: by[k] for k in GULF if by.get(k)}
            e.update(bre_year=int(bre[0]["TIME_PERIOD"]), gulf_share=r2(100 * sum(g.values()) / tot, 1),
                     gulf_top=[[k, round(v, 1)] for k, v in sorted(g.items(), key=lambda t: -t[1])[:3]])
        out[c] = e
    print("KNOMAD economies:", sorted(out))
    return out


def quarter(p):          # '2008-11' -> '2008Q4'
    return f"{p[:4]}Q{(int(p[5:7]) - 1) // 3 + 1}"


def add_m(p, k):
    y, m = int(p[:4]), int(p[5:7]) - 1 + k
    y += m // 12
    return f"{y}-{m % 12 + 1:02d}"


def history_inputs():
    """Monthly IMF series for 1995 onwards: merchandise exports and imports (world), US$ per national currency,
    consumer prices % y/y (the spliced SRP series, which reaches further back, where the standard one is missing)."""
    tr = {}
    for r in imf(f"IMF.STA,IMTS/{'+'.join(SEA)}.XG_FOB_USD+MG_CIF_USD.G001.M?startPeriod=1995"):
        v = num(r["OBS_VALUE"])
        if v is not None:
            tr.setdefault(r["COUNTRY"], {}).setdefault("x" if r["INDICATOR"].startswith("XG") else "m", {})[month(r["TIME_PERIOD"])] = v / 1e6
    fx = {}
    for r in imf(f"IMF.STA,ER/{'+'.join(c for c in SEA if c != 'TLS')}.USD_XDC.PA_RT.M?startPeriod=1995"):
        v = num(r["OBS_VALUE"])
        if v:
            fx.setdefault(r["COUNTRY"], {})[month(r["TIME_PERIOD"])] = v
    cp = {}
    for r in imf(f"IMF.STA,CPI/{'+'.join(SEA)}.CPI._T.SRP_YOY_PCH_PA_PT+YOY_PCH_PA_PT.M?startPeriod=1995"):
        v = num(r["OBS_VALUE"])
        if v is None:
            continue
        e = cp.setdefault(r["COUNTRY"], {}).setdefault(month(r["TIME_PERIOD"]), {})
        e[r["TYPE_OF_TRANSFORMATION"]] = v
    cpi_ = {c: {p: e.get("YOY_PCH_PA_PT", e.get("SRP_YOY_PCH_PA_PT")) for p, e in d.items()} for c, d in cp.items()}
    mri = {}
    for c in SEA:
        rows = knomad_get(f"INDICATOR=WB_KNOMAD_MRI&REF_AREA={c}") or []
        mri[c] = {int(r["TIME_PERIOD"]): num(r["OBS_VALUE"]) for r in rows if num(r["OBS_VALUE"]) is not None}
    ser = {}
    for f in ("series.csv", "imf_series.csv"):
        for r in csv.DictReader(open(D(f))):
            v = num(r["value"])
            if v is not None:
                ser[(r["country"], r["indicator"], int(r["year"]))] = v
    dm = {}
    for r in csv.DictReader(open(D("demand_contrib.csv"))):
        dm[(r["country"], int(r["year"]))] = {k: num(r[k]) for k in ("gdp_growth", "consumption", "government", "investment", "net_exports")}
    print("history inputs: trade", sorted(tr), "fx", sorted(fx), "cpi", sorted(cpi_))
    return dict(tr=tr, fx=fx, cpi=cpi_, mri=mri, ser=ser, dm=dm,
                cr=json.load(open(D("crisis.json"))), fin=list(csv.DictReader(open(D("ext_fin.csv")))))


def eve_flags(cr, c, year):
    """Vulnerability flags on the eve of a crisis, with the Crises tab's marks (high / watch counts)."""
    v = cr.get("vuln", {})
    vals = v.get("values", {}).get(c, {})
    hi = wa = n = 0
    names = []
    for m in v.get("measures", []):
        if not m.get("scored") or m.get("watch") is None:
            continue
        h = dict((int(y), x) for y, x in (vals.get(m["id"], {}).get("hist") or []) if x is not None)
        if str(year) in vals.get(m["id"], {}):
            h[year] = vals[m["id"]][str(year)]
        yy = [y for y in h if year - 1 <= y <= year]
        if not yy:
            continue
        x, d = h[max(yy)], m["dir"]
        n += 1
        if d * (x - m["high"]) >= 0:
            hi += 1; names.append(m["label"])
        elif d * (x - m["watch"]) >= 0:
            wa += 1
    return {"high": hi, "watch": wa, "n": n, "high_names": names}


def build_history(case, H):
    f0, base = case["first_month"], case["baseline"]
    win = [add_m(f0, k) for k in range(-6, 24)]          # shown on the monthly heatmaps (by quarter)
    near = set(add_m(f0, k) for k in range(0, 18))      # the shock window for the comparative measures
    quarters = list(dict.fromkeys(quarter(p) for p in win))
    py, hy = case["pre_year"], case["hit_year"]
    q = {"x": {}, "m": {}, "fx": {}, "cpi": {}}
    ch = {}
    for c in SEA:
        e = {}
        # trade: quarterly y/y, deepest fall
        for f in ("x", "m"):
            t = H["tr"].get(c, {}).get(f, {})
            qq = {}
            for qt in quarters:
                ms = [p for p in win if quarter(p) == qt]
                a = [t.get(p) for p in ms]
                b = [t.get(add_m(p, -12)) for p in ms]
                if all(v is not None for v in a + b) and sum(b) > 0:
                    qq[qt] = round(100 * (sum(a) / sum(b) - 1), 1)
            if qq:
                q[f][c] = qq
                after = [v for k, v in qq.items() if k >= quarter(f0) and k <= quarter(add_m(f0, 17))]
                e[f + "_min"] = min(after) if after else None
        # currency vs US$: % fall in its US$ value from the pre-shock average (positive = weaker)
        fx = H["fx"].get(c, {})
        b = [fx[p] for p in base if p in fx]
        if b and c != "MMR":
            bm = sum(b) / len(b)
            qq = {}
            for qt in quarters:
                a = [fx[p] for p in win if quarter(p) == qt and p in fx]
                if a:
                    qq[qt] = round(100 * (1 - (sum(a) / len(a)) / bm), 1)
            dep = [100 * (1 - fx[p] / bm) for p in win if p in near and p in fx]
            if qq:
                q["fx"][c] = qq
            if dep:
                e["fx_max"] = round(max(dep), 1)
        # consumer prices
        cp = H["cpi"].get(c, {})
        qq = {}
        for qt in quarters:
            a = [cp[p] for p in win if quarter(p) == qt and cp.get(p) is not None]
            if len(a) >= 2:
                qq[qt] = round(sum(a) / len(a), 1)
        if qq:
            q["cpi"][c] = qq
        b = [cp[p] for p in base if cp.get(p) is not None]
        aft = [cp[p] for p in win if p in near and cp.get(p) is not None]
        if b and aft:
            e["cpi_rise"] = round(max(aft) - sum(b) / len(b), 1)
            e["cpi_fall"] = round(min(aft) - sum(b) / len(b), 1)
        # annual channels
        S_ = H["ser"]
        g = lambda i, y: S_.get((c, i, y))
        if g("FI.RES.TOTL.MO", py) is not None and g("FI.RES.TOTL.MO", hy) is not None:
            e["res_chg"] = round(g("FI.RES.TOTL.MO", hy) - g("FI.RES.TOTL.MO", py), 1)
        if g("BX.KLT.DINV.WD.GD.ZS", py) is not None and g("BX.KLT.DINV.WD.GD.ZS", hy) is not None:
            e["fdi_chg"] = round(g("BX.KLT.DINV.WD.GD.ZS", hy) - g("BX.KLT.DINV.WD.GD.ZS", py), 1)
        mr = H["mri"].get(c, {})
        if mr.get(py) and mr.get(hy) is not None and mr[py] > 1:
            rc = 100 * (mr[hy] / mr[py] - 1)
            if abs(rc) <= 80:                                # larger jumps are breaks in small series
                e["rem_chg"] = round(rc, 1)
        dmv = H["dm"].get((c, hy))
        if dmv:
            e["dm"] = {k: r2(v) for k, v in dmv.items()}
        gg = [g("NY.GDP.MKTP.KD.ZG", y) for y in range(py + 1, hy + 1)]
        gg = [v for v in gg if v is not None]
        if gg:
            e["g_low"] = round(min(gg), 1)
        if g("NY.GDP.MKTP.KD.ZG", py) is not None:
            e["g_pre"] = round(g("NY.GDP.MKTP.KD.ZG", py), 1)
        back = H["cr"].get("back", {}).get(case["crisis"], {}).get(c)
        if back:
            e["loss"] = back.get("loss")
            e["path"] = back.get("path")
        e["eve"] = eve_flags(H["cr"], c, py)
        ch[c] = e
    lv = next((x.get("lv_banking", []) for x in H["cr"].get("crises", []) if x["id"] == case["crisis"]), [])
    world = {}
    for k, name in HIST_WORLD.items():
        ser = sorted((r["period"], float(r["value"])) for r in H["fin"] if r["series"] == k)
        b = [v for p, v in ser if p in base]
        if not b:
            continue
        bm = sum(b) / len(b)
        ws = [(p, v) for p, v in ser if add_m(f0, -24) <= p <= add_m(f0, 24)]
        aft = [(p, v) for p, v in ws if p in near]
        rate = k in ("FEDPOL", "UST10")
        chg = (lambda v: v - bm) if rate else (lambda v: 100 * (v / bm - 1))
        lo, hi = min(aft, key=lambda t: t[1]), max(aft, key=lambda t: t[1])
        ext = lo if abs(chg(lo[1])) >= abs(chg(hi[1])) else hi
        world[k] = dict(name=name, rate=rate, base=r2(bm), ext=ext[0], chg_ext=r2(chg(ext[1]), 1),
                        series=[[p, r2(v, 2)] for p, v in ws])
    return {**case, "kind": "history", "quarters": quarters, "q": q, "channels": ch, "world": world, "lv_banking": lv}


def data360_wdi(ind, c):
    """One WDI series for one economy from World Bank Data360 (the v2 API blocks some clients)."""
    t = get(f"https://data360api.worldbank.org/data360/data?DATABASE_ID=WB_WDI&INDICATOR=WB_WDI_{ind.replace('.', '_')}&REF_AREA={c}",
            accept="application/json")
    if not t:
        return None
    return {int(r["TIME_PERIOD"]): num(r["OBS_VALUE"]) for r in json.loads(t).get("value", []) if num(r["OBS_VALUE"]) is not None}


def build_war(case, H, weo_, ffs, old):
    """Channels specific to the Russia-Ukraine war, by economy, on top of build_history()."""
    f0, base, near = case["first_month"], case["baseline"], set(add_m(case["first_month"], k) for k in range(0, 18))
    # world prices of what Russia and Ukraine sell (IMF PCPS, index 2016 = 100)
    codes = list(WAR_PRICES) + list(WAR_INDEX)
    ser = {}
    for r in imf(f"IMF.RES,PCPS/G001.{'+'.join(codes)}.INDEX.M?startPeriod=2019-01"):
        v = num(r["OBS_VALUE"])
        if v is not None:
            ser.setdefault(r["INDICATOR"], {})[month(r["TIME_PERIOD"])] = v
    prices, yr = {}, {}
    for k in codes:
        s_ = ser.get(k, {})
        b = [s_[p] for p in base if p in s_]
        y21 = [v for p, v in s_.items() if p[:4] == "2021"]
        y22 = [v for p, v in s_.items() if p[:4] == "2022"]
        if not b or len(y21) < 12 or len(y22) < 12:
            continue
        yr[k] = 100 * (sum(y22) / len(y22)) / (sum(y21) / len(y21)) - 100
        if k not in WAR_PRICES:
            continue
        bm = sum(b) / len(b)
        aft = [(p, v) for p, v in sorted(s_.items()) if p in near]
        pk = max(aft, key=lambda t: t[1])
        prices[k] = dict(name=WAR_PRICES[k], base=r2(bm), peak=pk[0], chg_peak=r2(100 * (pk[1] / bm - 1), 1),
                         chg_2022=r2(yr[k], 1),
                         series=[[p, r2(v, 1)] for p, v in sorted(s_.items()) if add_m(f0, -24) <= p <= add_m(f0, 24)])
    if not prices and old.get("prices"):
        prices, yr = old["prices"], old.get("index_chg", {})
    # trade with Russia and Ukraine, and with the world (IMF IMTS, annual, US$ million)
    ann = {}
    for r in imf(f"IMF.STA,IMTS/{'+'.join(SEA)}.XG_FOB_USD+MG_CIF_USD.{'+'.join(WAR_PARTNERS)}+{EU}+G001.A?startPeriod=2020&endPeriod=2023"):
        v = num(r["OBS_VALUE"])
        if v is not None:
            ann[(r["COUNTRY"], r["INDICATOR"][:2], r["COUNTERPART_COUNTRY"], int(r["TIME_PERIOD"][:4]))] = v / 1e6
    # fuel and food shares of merchandise trade (World Bank WDI via Data360), latest year 2019-2021
    shares = {}
    for c in SEA:
        e = {}
        for ind, key in WAR_WDI.items():
            d = data360_wdi(ind, c) or {}
            ys = [y for y in d if 2019 <= y <= 2021]
            if ys:
                e[key] = (max(ys), d[max(ys)])
        shares[c] = e
    # capital flows: gross portfolio and other inflows, 4-quarter sums, % of GDP (Exchange rates tab, data/fx.json)
    bop = {}
    try:
        bop = json.load(open(D("fx.json")))["bop"]["quarterly"]
    except (OSError, KeyError, ValueError):
        pass
    # policy measures coded for the 2022 energy shock (Policy horizons tab)
    pol = {}
    for r in csv.DictReader(open(D("policy_measures.csv"))):
        if r["episode"] == "energy22":
            e = pol.setdefault(r["country"], {})
            e[r["horizon"]] = e.get(r["horizon"], 0) + 1
    # Europe: GDP absorbed by EU final demand (ADB MRIO), EU share of inward FDI (IMF DIP), EU growth (WEO),
    # and European banks' consolidated claims (BIS CBS, immediate counterparty, all sectors)
    eu_dem, eu_fdi, eu_macro = {}, {}, {}
    for r in csv.DictReader(open(D("net_partners.csv"))):
        if r["partner"] == "EU" and int(r["year"]) <= 2021 and num(r["demand_gdp"]) is not None:
            if r["country"] not in eu_dem or int(r["year"]) > eu_dem[r["country"]][0]:
                eu_dem[r["country"]] = (int(r["year"]), num(r["demand_gdp"]))
    for r in csv.DictReader(open(D("ext_fdi.csv"))):
        if r["source"] == "EU" and int(r["year"]) <= 2021 and num(r["share"]) is not None:
            if r["country"] not in eu_fdi or int(r["year"]) > eu_fdi[r["country"]][0]:
                eu_fdi[r["country"]] = (int(r["year"]), num(r["share"]))
    for r in csv.DictReader(open(D("ext_partners.csv"))):
        if r["partner"] == "EU" and r["indicator"] in ("WEO.NGDP_RPCH", "WEO.TM_RPCH") and 2019 <= int(r["year"]) <= 2024:
            eu_macro.setdefault(r["indicator"][4:], {})[r["year"]] = r2(num(r["value"]), 1)
    bis = {}
    t = get("https://stats.bis.org/api/v2/data/dataflow/BIS/WS_CBS_PUB/1.0/Q.S." + "+".join(["5A"] + BIS_EUR) +
            ".4R.U.C.A.A.TO1.A." + "+".join(BIS_ISO2.values()) + "?startPeriod=2021-Q4&endPeriod=2023-Q4&format=csv", accept="text/csv")
    for r in (csv.DictReader(io.StringIO(t)) if t and t.startswith("FREQ") else []):
        v = num(r["OBS_VALUE"])
        if v is not None:
            k = (r["L_CP_COUNTRY"], r["TIME_PERIOD"])
            e = bis.setdefault(k, {"all": None, "eur": 0.0})
            if r["L_REP_CTY"] == "5A":
                e["all"] = v
            else:
                e["eur"] += v
    oe = old.get("econ", {})
    econ = {}
    a = lambda *k: ann.get(k)
    for c in SEA:
        e = {}
        gdp21 = (weo_.get(c, {}).get("NGDPD") or {}).get("2021")
        x21, m21 = a(c, "XG", "G001", 2021), a(c, "MG", "G001", 2021)
        xr = sum(a(c, "XG", p, 2021) or 0 for p in WAR_PARTNERS) if any(a(c, "XG", p, 2021) for p in WAR_PARTNERS) else None
        mr = sum(a(c, "MG", p, 2021) or 0 for p in WAR_PARTNERS) if any(a(c, "MG", p, 2021) for p in WAR_PARTNERS) else None
        xr22 = sum(a(c, "XG", p, 2022) or 0 for p in WAR_PARTNERS) if any(a(c, "XG", p, 2022) for p in WAR_PARTNERS) else None
        mr22 = sum(a(c, "MG", p, 2022) or 0 for p in WAR_PARTNERS) if any(a(c, "MG", p, 2022) for p in WAR_PARTNERS) else None
        if xr is not None:
            e.update(x_ru=r2(xr, 1), x_ru_sh=r2(100 * xr / x21, 2) if x21 else None,
                     x_ru_top=max(WAR_PARTNERS, key=lambda p: a(c, "XG", p, 2021) or 0))
            if xr22 is not None and xr > 1:
                e["x_ru_chg"] = r2(100 * (xr22 / xr - 1), 1)
        if mr is not None:
            e.update(m_ru=r2(mr, 1), m_ru_sh=r2(100 * mr / m21, 2) if m21 else None)
            if mr22 is not None and mr > 1:
                e["m_ru_chg"] = r2(100 * (mr22 / mr - 1), 1)
        sh = shares.get(c, {})
        if gdp21 and x21 and m21 and "fx" in sh and "fm" in sh:
            e["net_fuel"] = r2(100 * (sh["fx"][1] * x21 - sh["fm"][1] * m21) / 100 * 1e6 / gdp21)
            e["fuel_year"] = min(sh["fx"][0], sh["fm"][0])
        if gdp21 and x21 and m21 and "dx" in sh and "dm" in sh:
            e["net_food"] = r2(100 * (sh["dx"][1] * x21 - sh["dm"][1] * m21) / 100 * 1e6 / gdp21)
            e["food_year"] = min(sh["dx"][0], sh["dm"][0])
        for k in ("net_fuel", "fuel_year", "net_food", "food_year"):       # keep earlier values if WDI failed
            if k not in e and k in oe.get(c, {}):
                e[k] = oe[c][k]
        if e.get("net_fuel") is not None and "PNRG" in yr:
            e["inc"] = r2(e["net_fuel"] * yr["PNRG"] / 100 + (e.get("net_food") or 0) * yr.get("PFOOD", 0) / 100)
        w = weo_.get(c, {})
        ca = w.get("BCA_NGDPD") or {}
        if "2021" in ca and "2022" in ca:
            e["ca_chg"] = r2(ca["2022"] - ca["2021"], 1)
        if "2022" in (w.get("PCPIPCH") or {}):
            e["infl22"] = r2(w["PCPIPCH"]["2022"], 1)
        f = ffs.get(c)
        if f:
            e["ffs"] = {k: f[k] for k in ("year", "ex_all", "ex_oil", "gap_gso", "gap_die") if k in f}
        q = bop.get(c) or {}
        g = {x["q"]: x.get("po") for x in q.get("gross", []) if x.get("po") is not None}
        if "2021Q4" in g:
            after = [(k, v) for k, v in g.items() if "2022Q1" <= k <= "2023Q2"]
            if after:
                lo = min(after, key=lambda t: t[1])
                e.update(po21=g["2021Q4"], po_low=lo[1], po_low_q=lo[0], po_chg=r2(lo[1] - g["2021Q4"], 1))
        st = [x for x in q.get("episodes", []) if x.get("kind") == "stop" and x["to"] >= "2022Q1" and x["from"] <= "2023Q4"]
        if q.get("episodes") is not None:
            e["stop"] = [f"{x['from']}–{x['to']}" for x in st]
        if c in pol:
            e["pol"] = pol[c]
        xe21, xe22, xe23 = a(c, "XG", EU, 2021), a(c, "XG", EU, 2022), a(c, "XG", EU, 2023)
        if xe21:
            e["x_eu_sh"] = r2(100 * xe21 / x21, 1) if x21 else None
            e["x_eu_gdp"] = r2(100 * xe21 * 1e6 / gdp21, 1) if gdp21 else None
            if xe21 >= 50:                                              # % changes on tiny flows are noise
                e["x_eu_22"] = r2(100 * (xe22 / xe21 - 1), 1) if xe22 else None
                e["x_eu_23"] = r2(100 * (xe23 / xe22 - 1), 1) if xe22 and xe23 else None
        if c in eu_dem:
            e["eu_dem"], e["eu_dem_year"] = r2(eu_dem[c][1]), eu_dem[c][0]
        if c in eu_fdi:
            e["eu_fdi"], e["eu_fdi_year"] = r2(eu_fdi[c][1], 1), eu_fdi[c][0]
        b0, b1 = bis.get((BIS_ISO2[c], "2021-Q4")), bis.get((BIS_ISO2[c], "2023-Q4"))
        if b0 and b0["all"] and b0["eur"] > 0:
            e["bank_eu_sh"] = r2(100 * b0["eur"] / b0["all"], 1)
            if b1 and b1["eur"] > 0:
                e["bank_eu_chg"] = r2(100 * (b1["eur"] / b0["eur"] - 1), 1)
        elif "bank_eu_sh" in oe.get(c, {}):
            e["bank_eu_sh"], e["bank_eu_chg"] = oe[c]["bank_eu_sh"], oe[c].get("bank_eu_chg")
        econ[c] = {k: v for k, v in e.items() if v is not None}
    print("war: prices", sorted(prices), "econ with fuel position", sorted(c for c in econ if "net_fuel" in econ[c]))
    return {"prices": prices, "index_chg": {k: r2(v, 1) for k, v in yr.items() if k in WAR_INDEX}, "partners": WAR_PARTNERS,
            "eu_macro": eu_macro or old.get("eu_macro", {}), "bis_reporters": BIS_EUR, "econ": econ}


def build_shift(case, weo_):
    """Trade, value-chain and FDI exposure to the US-China trade conflict, by economy and phase."""
    yrs = "2015"
    ann = {}
    rows = imf(f"IMF.STA,IMTS/{'+'.join(SEA)}.XG_FOB_USD+MG_CIF_USD.USA+CHN+G001.A?startPeriod={yrs}")
    rows += imf(f"IMF.STA,IMTS/USA.MG_CIF_USD.{'+'.join(SEA)}+CHN+G001.A?startPeriod={yrs}")
    for r in rows:
        v = num(r["OBS_VALUE"])
        if v is not None:
            ann[(r["COUNTRY"], r["INDICATOR"][:2], r["COUNTERPART_COUNTRY"], int(r["TIME_PERIOD"][:4]))] = v / 1e6
    mon = {}
    for r in imf(f"IMF.STA,IMTS/{'+'.join(SEA)}.XG_FOB_USD+MG_CIF_USD.USA+CHN.M?startPeriod=2023-01"):
        v = num(r["OBS_VALUE"])
        if v is not None:
            mon.setdefault(r["COUNTRY"], {}).setdefault(r["INDICATOR"][:2] + "_" + r["COUNTERPART_COUNTRY"], {})[month(r["TIME_PERIOD"])] = round(v / 1e6, 1)
    years = sorted({k[3] for k in ann})
    a = lambda *k: ann.get(k)
    us = {}
    for y in years:
        tot = a("USA", "MG", "G001", y)
        if tot:
            us[y] = {c: r2(100 * a("USA", "MG", c, y) / tot, 2) for c in SEA + ["CHN"] if a("USA", "MG", c, y)}
    def gdp(c, y):
        g = (weo_.get(c, {}).get("NGDPD") or {}).get(str(y))
        return g / 1e6 if g else None          # US$ million
    net = {}
    for r in csv.DictReader(open(D("net_partners.csv"))):
        if r["partner"] in ("USA", "CHN"):
            net[(r["country"], r["partner"], int(r["year"]))] = num(r["demand_gdp"])
    gvc = {}
    for r in csv.DictReader(open(D("gvc_partners.csv"))):
        if r["partner"] in ("USA", "CHN"):
            gvc[(r["country"], r["partner"], int(r["year"]))] = (num(r["fva_from_share"]), num(r["vax_to_share"]))
    fdi = {}
    for r in csv.DictReader(open(D("ext_fdi.csv"))):
        if r["source"] in ("CHN", "HKG", "USA"):
            fdi[(r["country"], r["source"], int(r["year"]))] = num(r["share"])
    econ = {}
    for c in SEA:
        e = {"years": {}}
        for y in years:
            x_us, x_w, m_cn, m_w = a(c, "XG", "USA", y), a(c, "XG", "G001", y), a(c, "MG", "CHN", y), a(c, "MG", "G001", y)
            g = gdp(c, y)
            d = {"x_us": r2(x_us, 0), "x_us_sh": r2(100 * x_us / x_w, 1) if x_us and x_w else None,
                 "x_us_gdp": r2(100 * x_us / g, 1) if x_us and g else None,
                 "m_cn": r2(m_cn, 0), "m_cn_sh": r2(100 * m_cn / m_w, 1) if m_cn and m_w else None,
                 "m_cn_gdp": r2(100 * m_cn / g, 1) if m_cn and g else None,
                 "us_sh": (us.get(y) or {}).get(c)}
            if (c, "USA", y) in net:
                d["dem_us"] = r2(net[(c, "USA", y)], 1)
                d["dem_cn"] = r2(net.get((c, "CHN", y)), 1)
            if (c, "CHN", y) in gvc:
                d["cn_va"] = r2(gvc[(c, "CHN", y)][0], 1)
                d["va_to_us"] = r2((gvc.get((c, "USA", y)) or (None, None))[1], 1)
            if (c, "CHN", y) in fdi or (c, "HKG", y) in fdi:
                d["fdi_cn"] = r2((fdi.get((c, "CHN", y)) or 0) + (fdi.get((c, "HKG", y)) or 0), 1)
                d["fdi_us"] = r2(fdi.get((c, "USA", y)), 1)
            e["years"][str(y)] = {k: v for k, v in d.items() if v is not None}
        e["monthly"] = mon.get(c, {})
        econ[c] = e
    return {**case, "kind": "shift", "years": years, "us_share": {str(y): v for y, v in us.items()}, "econ": econ}


def buffers():
    last = {}
    for f in ("series.csv", "imf_series.csv"):
        for r in csv.DictReader(open(D(f))):
            if r["indicator"] in ("FI.RES.TOTL.MO", "IMF.GGXWDG_NGDP"):
                k = (r["country"], r["indicator"])
                y, v = int(r["year"]), num(r["value"])
                if v is not None and (k not in last or y > last[k][0]):
                    last[k] = (y, v)
    tp = json.load(open(D("turning_points.json"))).get("stress", {}).get("countries", {})
    out = {}
    for c in SEA:
        e = {}
        if (c, "FI.RES.TOTL.MO") in last:
            e["reserves_m"] = [last[(c, "FI.RES.TOTL.MO")][0], round(last[(c, "FI.RES.TOTL.MO")][1], 1)]
        if c in tp:
            e["severe_loss5"] = tp[c].get("loss5")
        out[c] = e
    return out


def main():
    old = {}
    if os.path.exists(D("shock_watch.json")):
        old = json.load(open(D("shock_watch.json")))
    old_case = {c["id"]: c for c in old.get("cases", [])}
    w, rel = weo()
    ffs = subsidies()
    cp = cpi()
    tm, ta = trade()
    buf = buffers()
    cases = []
    for case in CASES:
        prev = old_case.get(case["id"], {})
        rem = remittances(prev.get("remit", {}), w)
        econ = {}
        for c in SEA:
            e = {"weo": w.get(c, {}), "ffs": ffs.get(c), "buffers": buf.get(c, {})}
            by = str(case["trade_base_year"])
            a = ta.get(c, {})
            gdp = (w.get(c, {}).get("NGDPD") or {}).get(by)
            for f in ("m", "x"):
                yr = a.get(f, {}).get(by) or {}
                if yr:
                    g = sum(v for k, v in yr.items() if k in GULF)
                    e[f + "_gulf_usd"] = round(g, 1)
                    e[f + "_gulf_share"] = r2(100 * g / yr["G001"]) if yr.get("G001") else None
                    e[f + "_gulf_gdp"] = r2(100 * g * 1e6 / gdp) if gdp else None   # g in US$ million, WEO GDP in US$
                    top = sorted(((k, v) for k, v in yr.items() if k in GULF), key=lambda t: -t[1])[:3]
                    e[f + "_gulf_top"] = [[k, v] for k, v in top]
            if c in rem:
                e["remit"] = rem[c]
            econ[c] = e
        cases.append({**case, "kind": "live", "commodities": commodities(case), "cpi": cp or prev.get("cpi", {}),
                      "trade": tm or prev.get("trade", {}), "econ": econ, "remit": rem})
    cases.append(build_shift(SHIFT_CASE, w))
    H = history_inputs()
    war = build_history(WAR_CASE, H)
    war["war"] = build_war(WAR_CASE, H, w, ffs, old_case.get(WAR_CASE["id"], {}).get("war", {}))
    cases.append(war)
    for case in HIST_CASES:
        cases.append(build_history(case, H))
    import shock_taiwan                      # forward-looking scenarios (Taiwan), placed before the past shocks
    tw = shock_taiwan.build(w, next((c for c in cases if c["id"] == "gfc-2008"), None),
                            next((c for c in old.get("cases", []) if c["id"] == shock_taiwan.CASE["id"]), None))
    cases.insert(next(i for i, c in enumerate(cases) if c["kind"] == "history"), tw)
    out = {"updated": date.today().isoformat(), "weo_release": rel, "gulf": GULF, "cpi_groups": CPI_GROUPS,
           "cases": cases,
           "sources": {
               "commodities": "IMF Primary Commodity Prices (via data/ext_fin.csv)",
               "cpi": "IMF Consumer Price Index (IMF.STA:CPI), year-on-year % change",
               "trade": "IMF International Trade in Goods by partner (IMF.STA:IMTS)",
               "weo": "IMF World Economic Outlook database",
               "ffs": "IMF Fossil Fuel Subsidies (IMF.STA:FFS; Black, Liu, Parry and Vernon 2023)",
               "remit": "World Bank/KNOMAD remittance inflows and Bilateral Remittance Estimates (World Bank Data360, WB_KNOMAD; CC BY 4.0)",
               "io": "ADB Multiregional Input-Output Tables (data/shock_energy.csv)",
               "war": "IMF Primary Commodity Prices (PCPS) and IMTS (trade with Russia and Ukraine); World Bank WDI fuel and food trade shares (via Data360, CC BY 4.0); IMF BOP gross inflows (data/fx.json); SEASC coded policy measures (data/policy_measures.csv); EU channel: IMF IMTS (EU), ADB MRIO (EU final demand), IMF DIP (EU FDI), BIS consolidated banking statistics (European banks)"}}
    json.dump(out, open(D("shock_watch.json"), "w"), indent=0, separators=(",", ":"))
    print("wrote data/shock_watch.json")


if __name__ == "__main__":
    main()
