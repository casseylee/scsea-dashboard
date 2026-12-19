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
COMMOD = {"PPOIL": "Crude oil (average of Brent, WTI, Dubai)", "PNGASJP": "LNG, Asia (Japan import price)",
          "PCOALAU": "Coal (Australia)", "PNRG": "Energy index", "PFOOD": "Food index"}
CPI_GROUPS = {"_T": "Headline", "CP01": "Food and non-alcoholic beverages",
              "CP04": "Housing, water, electricity, gas and other fuels", "CP07": "Transport"}

CASES = [{
    "id": "mideast-2026",
    "title": "Middle East conflict 2026",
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
    rows = imf(f"IMF.RES,WEO/{'+'.join(SEA)}.{'+'.join(ids)}.A?startPeriod=2019")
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
        cases.append({**case, "commodities": commodities(case), "cpi": cp or prev.get("cpi", {}),
                      "trade": tm or prev.get("trade", {}), "econ": econ, "remit": rem})
    out = {"updated": date.today().isoformat(), "weo_release": rel, "gulf": GULF, "cpi_groups": CPI_GROUPS,
           "cases": cases,
           "sources": {
               "commodities": "IMF Primary Commodity Prices (via data/ext_fin.csv)",
               "cpi": "IMF Consumer Price Index (IMF.STA:CPI), year-on-year % change",
               "trade": "IMF International Trade in Goods by partner (IMF.STA:IMTS)",
               "weo": "IMF World Economic Outlook database",
               "ffs": "IMF Fossil Fuel Subsidies (IMF.STA:FFS; Black, Liu, Parry and Vernon 2023)",
               "remit": "World Bank/KNOMAD remittance inflows and Bilateral Remittance Estimates (World Bank Data360, WB_KNOMAD; CC BY 4.0)",
               "io": "ADB Multiregional Input-Output Tables (data/shock_energy.csv)"}}
    json.dump(out, open(D("shock_watch.json"), "w"), indent=0, separators=(",", ":"))
    print("wrote data/shock_watch.json")


if __name__ == "__main__":
    main()
