"""External drivers (proposal section 5): partner economies, FDI by source,
global financial conditions and climate exposure of Southeast Asia.

Writes
  data/ext_partners.csv  partner,indicator,year,value,proj   (IMF WEO + WDI)
  data/ext_fdi.csv       country,year,source,usd_m,share,basis (IMF DIP, formerly CDIS)
  data/ext_fin.csv       series,period,value                 (Fed H.15, BIS, IMF PCPS; monthly)
  data/climate_series.csv country,indicator,year,value        (ND-GAIN, INFORM Risk)
  data/ext_meta.json
and replaces the CLM.* rows of data/series.csv so the climate indicators show
up on the Indicators and Country profile tabs straight away (fetch_wdi.py also
merges climate_series.csv on its monthly run).

Each block is independent: if one source fails, its previous file is kept.
Standard library only; runs on GitHub Actions.
"""
import csv, io, json, re, sys, time, urllib.request, zipfile
from collections import defaultdict
from datetime import date

UA = {"User-Agent": "SEASC-dashboard-data-pipeline/1.0 (+https://seasc.org)"}
IMF = "https://api.imf.org/external/sdmx/2.1/data/"
SDMX_CSV = "application/vnd.sdmx.data+csv;version=1.0.0"
SEA = ["BRN", "KHM", "IDN", "LAO", "MYS", "MMR", "PHL", "SGP", "THA", "TLS", "VNM"]
PARTNERS = [("USA", "United States"), ("CHN", "China"), ("JPN", "Japan"), ("EU", "European Union"),
            ("DEU", "Germany"), ("FRA", "France"), ("NLD", "Netherlands"), ("GBR", "United Kingdom"),
            ("KOR", "Korea"), ("IND", "India"), ("AUS", "Australia"), ("TWN", "Taiwan")]
EU27 = ["AUT", "BEL", "BGR", "HRV", "CYP", "CZE", "DNK", "EST", "FIN", "FRA", "DEU", "GRC", "HUN", "IRL", "ITA",
        "LVA", "LTU", "LUX", "MLT", "NLD", "POL", "PRT", "ROU", "SVK", "SVN", "ESP", "SWE"]
meta = {"updated": date.today().isoformat(), "partners": [{"code": c, "name": n} for c, n in PARTNERS],
        "blocks": {}, "failed": []}


def fetch(url, accept=None, tries=4, timeout=180):
    h = dict(UA)
    if accept:
        h["Accept"] = accept
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
                return r.read()
        except Exception as exc:
            print(f"  retry {k + 1} {url[:110]}: {exc}")
            time.sleep(8 * (k + 1))
    raise RuntimeError(f"failed: {url}")


def imf_rows(path):
    return list(csv.DictReader(io.StringIO(fetch(IMF + path, SDMX_CSV).decode("utf-8"))))


def num(v):
    try:
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def write_csv(path, header, rows, eol="\n"):
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator=eol); w.writerow(header); w.writerows(rows)
    print(f"wrote {path}: {len(rows)} rows")


def block(name):
    def deco(fn):
        try:
            info = fn()
            meta["blocks"][name] = info
        except Exception as exc:  # keep last file, note failure
            print(f"!! {name} failed: {exc}")
            meta["failed"].append(name)
            try:
                meta["blocks"][name] = json.load(open("data/ext_meta.json"))["blocks"][name]
            except Exception:
                pass
        return fn
    return deco


# ---------------------------------------------------------------- partners
WEO = [("NGDP_RPCH", "Real GDP growth", "%"), ("NGDPD", "GDP, current prices", "US$ bn"),
       ("PPPSH", "Share of world GDP (PPP)", "%"), ("NGDPDPC", "GDP per person", "US$"),
       ("PCPIPCH", "Inflation (CPI)", "%"), ("LUR", "Unemployment rate", "% of labour force"),
       ("BCA_NGDPD", "Current account balance", "% of GDP"), ("GGXCNL_NGDP", "Government net lending", "% of GDP"),
       ("GGXWDG_NGDP", "Government gross debt", "% of GDP"), ("TX_RPCH", "Export volume growth", "%"),
       ("TM_RPCH", "Import volume growth", "%")]
WDI = [("NV.IND.MANF.ZS", "Manufacturing value added", "% of GDP"), ("NE.TRD.GNFS.ZS", "Trade openness", "% of GDP"),
       ("GB.XPD.RSDV.GD.ZS", "R&D spending", "% of GDP"), ("TX.VAL.TECH.MF.ZS", "High-tech exports", "% of manufactured exports"),
       ("BM.KLT.DINV.WD.GD.ZS", "Outward FDI (net outflows)", "% of GDP"), ("SP.POP.65UP.TO.ZS", "Population aged 65+", "% of population"),
       ("SP.POP.1564.TO.ZS", "Working-age population (15–64)", "% of population")]


@block("partners")
def partners():
    rows, latest = [], {}
    wcode = {"EU": "G998"}
    back = {v: k for k, v in wcode.items()}
    keys = "+".join(wcode.get(c, c) for c, _ in PARTNERS)
    inds = "+".join(i for i, _, _ in WEO)
    data = imf_rows(f"IMF.RES,WEO/{keys}.{inds}.A?startPeriod=1980")
    for r in data:
        c = back.get(r["COUNTRY"], r["COUNTRY"])
        if r.get("LATEST_ACTUAL_ANNUAL_DATA", "").isdigit():
            latest[c] = max(latest.get(c, 0), int(r["LATEST_ACTUAL_ANNUAL_DATA"]))
    common = max(set(latest.values()), key=list(latest.values()).count) if latest else date.today().year - 1
    for r in data:
        c = back.get(r["COUNTRY"], r["COUNTRY"]); v = num(r["OBS_VALUE"])
        if v is None:
            continue
        y = int(r["TIME_PERIOD"][:4]); la = latest.get(c, common)
        rows.append([c, "WEO." + r["INDICATOR"], y, round(v, 4), int(y > la)])
    print(f"WEO: {len(rows)} obs; latest actual by partner {latest}")
    wb = {"EU": "EUU"}
    wkeys = ";".join(wb.get(c, c) for c, _ in PARTNERS if c != "TWN")
    for ind, _, _ in WDI:
        url = f"https://api.worldbank.org/v2/country/{wkeys}/indicator/{ind}?format=json&date=1990:{date.today().year}&per_page=20000"
        try:
            payload = json.loads(fetch(url))
        except Exception as exc:
            print(f"  WDI {ind} skipped: {exc}"); continue
        for o in (payload[1] if len(payload) > 1 and payload[1] else []):
            if o["value"] is None:
                continue
            c = "EU" if o["countryiso3code"] == "EUU" else o["countryiso3code"]
            rows.append([c, "WDI." + ind, int(o["date"]), round(float(o["value"]), 4), 0])
    if len(rows) < 500:
        raise RuntimeError("too few partner rows")
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    write_csv("data/ext_partners.csv", ["partner", "indicator", "year", "value", "proj"], rows)
    return {"latest_actual": latest, "weo_release": data[0].get("PUBLICATION_DATE", "")[:10] if data else "",
            "indicators": [{"id": "WEO." + i, "name": n, "unit": u, "source": "IMF WEO"} for i, n, u in WEO] +
                          [{"id": "WDI." + i, "name": n, "unit": u, "source": "World Bank WDI"} for i, n, u in WDI]}


# ---------------------------------------------------------------- FDI by source
FDI_SRC = [("USA", ["USA"]), ("CHN", ["CHN"]), ("HKG", ["HKG"]), ("JPN", ["JPN"]), ("KOR", ["KOR"]),
           ("TWN", ["TWN"]), ("EU", EU27), ("GBR", ["GBR"]), ("AUS", ["AUS"]), ("IND", ["IND"])]


@block("fdi")
def fdi():
    data = imf_rows("IMF.STA,DIP/" + "+".join(SEA) + "..INWD_D_NETLA_FALL_ALL..A?startPeriod=2009")
    val = defaultdict(dict)  # (country, year, basis) -> {counterpart: usd}
    for r in data:
        v = num(r["OBS_VALUE"])
        if v is not None:
            val[(r["COUNTRY"], int(r["TIME_PERIOD"]), r["DV_TYPE"])][r["COUNTERPART_COUNTRY"]] = v
    rows, cover = [], {}
    for c in SEA:
        for y in range(2009, date.today().year):
            basis = "O" if val.get((c, y, "O"), {}).get("G001") else "SCC"
            d = val.get((c, y, basis), {})
            tot = d.get("G001")
            if not tot or tot <= 0:
                continue
            cover.setdefault(c, {"reported": [], "mirror": []})["reported" if basis == "O" else "mirror"].append(y)
            alloc = 0.0
            out = []
            for k, codes in FDI_SRC + [("ASEAN", [s for s in SEA if s != c])]:
                vals = [d[x] for x in codes if x in d]
                if not vals:
                    out.append([c, y, k, "", "", basis]); continue
                s = sum(vals); alloc += s
                out.append([c, y, k, round(s / 1e6, 1), round(100 * s / tot, 2), basis])
            out.append([c, y, "OTHER", round((tot - alloc) / 1e6, 1), round(100 * (tot - alloc) / tot, 2), basis])
            out.append([c, y, "TOTAL", round(tot / 1e6, 1), 100, basis])
            rows += out
    if len(rows) < 200:
        raise RuntimeError("too few FDI rows")
    write_csv("data/ext_fdi.csv", ["country", "year", "source", "usd_m", "share", "basis"], rows)
    return {"coverage": {c: {k: [min(v), max(v), len(v)] if v else None for k, v in d.items()} for c, d in cover.items()}}


# ---------------------------------------------------------------- financial conditions
FIN = [("UST10", "US 10-year Treasury yield", "%", "Federal Reserve H.15"),
       ("UST10R", "US 10-year real yield (TIPS)", "%", "Federal Reserve H.15"),
       ("FEDPOL", "US Federal Reserve policy rate", "%", "BIS central bank policy rates"),
       ("USDNEER", "US dollar, nominal effective exchange rate (broad)", "index, 2020 = 100", "BIS effective exchange rates"),
       ("USDCRED", "US dollar credit to non-banks outside the US", "% change, year on year", "BIS global liquidity indicators"),
       ("PALLFNF", "All commodities", "index, 2016 = 100", "IMF PCPS"),
       ("PNRG", "Energy", "index, 2016 = 100", "IMF PCPS"),
       ("POILAPSP", "Crude oil (average of Brent, WTI, Dubai)", "index, 2016 = 100", "IMF PCPS"),
       ("PALLMETA", "Metals", "index, 2016 = 100", "IMF PCPS"),
       ("PFOOD", "Food", "index, 2016 = 100", "IMF PCPS"),
       ("PPOIL", "Palm oil", "index, 2016 = 100", "IMF PCPS"),
       ("PRUBB", "Rubber", "index, 2016 = 100", "IMF PCPS"),
       ("PCOALAU", "Coal (Australia)", "index, 2016 = 100", "IMF PCPS"),
       ("PNGASJP", "LNG (Asia)", "index, 2016 = 100", "IMF PCPS")]


def fed_series(rel, names):
    z = zipfile.ZipFile(io.BytesIO(fetch(f"https://www.federalreserve.gov/datadownload/Output.aspx?rel={rel}&filetype=zip")))
    xml = z.read(next(n for n in z.namelist() if n.endswith("_data.xml"))).decode("utf-8")
    out = {}
    for nm in names:
        i = xml.find(f'SERIES_NAME="{nm}"')
        if i < 0:
            continue
        j = xml.find("</kf:Series>", i)
        out[nm] = [(t[:7], float(v)) for v, t in re.findall(r'OBS_VALUE="([^"]+)" TIME_PERIOD="([^"]+)"', xml[i:j]) if num(v) is not None]
    return out


def bis(flow, key):
    t = fetch(f"https://stats.bis.org/api/v2/data/dataflow/BIS/{flow}/1.0/{key}?format=csv&startPeriod=1990").decode("utf-8")
    out = []
    for r in csv.DictReader(io.StringIO(t)):
        v, p = num(r["OBS_VALUE"]), r["TIME_PERIOD"]
        if v is None:
            continue
        if "-Q" in p:
            p = f"{p[:4]}-{int(p[-1]) * 3:02d}"
        out.append((p, v))
    return out


@block("fin")
def fin():
    ser = {}
    try:
        f = fed_series("H15", ["RIFLGFCY10_N.M", "RIFLGFCY10_XII_N.M"])
        ser["UST10"], ser["UST10R"] = f.get("RIFLGFCY10_N.M", []), f.get("RIFLGFCY10_XII_N.M", [])
    except Exception as exc:
        print(f"  Fed H.15 failed: {exc}")
    for k, flow, key in [("FEDPOL", "WS_CBPOL", "M.US"), ("USDNEER", "WS_EER", "M.N.B.US"), ("USDCRED", "WS_GLI", "Q.USD.3P.N.A.I.B.771")]:
        try:
            ser[k] = bis(flow, key)
        except Exception as exc:
            print(f"  BIS {k} failed: {exc}")
    pc = [k for k, *_ in FIN if k.startswith("P")]
    try:
        for r in imf_rows(f"IMF.RES,PCPS/G001.{'+'.join(pc)}.INDEX.M?startPeriod=1990-01"):
            v = num(r["OBS_VALUE"])
            if v is not None:
                ser.setdefault(r["INDICATOR"], []).append((r["TIME_PERIOD"].replace("-M", "-"), v))
    except Exception as exc:
        print(f"  IMF PCPS failed: {exc}")
    # keep previous rows for any series that failed this time
    try:
        with open("data/ext_fin.csv") as fh:
            for r in list(csv.reader(fh))[1:]:
                if not ser.get(r[0]):
                    ser.setdefault("_old_" + r[0], []).append((r[1], float(r[2])))
        for k in [k for k in ser if k.startswith("_old_")]:
            ser[k[5:]] = ser.pop(k); print(f"  kept previous {k[5:]}")
    except FileNotFoundError:
        pass
    rows = [[k, p, round(v, 4)] for k in [f[0] for f in FIN] for p, v in sorted(ser.get(k, [])) if p >= "1990-01"]
    if len(rows) < 1000:
        raise RuntimeError("too few financial rows")
    write_csv("data/ext_fin.csv", ["series", "period", "value"], rows)
    return {"series": [{"id": k, "name": n, "unit": u, "source": s} for k, n, u, s in FIN],
            "last": {k: max(p for p, _ in ser[k]) for k in ser if ser[k]}}


# ---------------------------------------------------------------- climate exposure
CLM = [("CLM.NDGAIN", "ND-GAIN index (higher = better prepared)", "score, 0–100", "gain/gain.csv", 1),
       ("CLM.NDGAIN.VUL", "ND-GAIN vulnerability (higher = more vulnerable)", "score, 0–1", "vulnerability/vulnerability.csv", 1),
       ("CLM.NDGAIN.EXP", "ND-GAIN exposure to climate hazards", "score, 0–1", "vulnerability/exposure.csv", 1),
       ("CLM.NDGAIN.RDY", "ND-GAIN readiness (higher = more ready)", "score, 0–1", "readiness/readiness.csv", 1),
       ("CLM.INFORM", "INFORM Risk Index (higher = more risk)", "score, 0–10", "INFORM", 0),
       ("CLM.INFORM.NAT", "INFORM natural hazard and exposure", "score, 0–10", "HA.NAT", 0),
       ("CLM.INFORM.VU", "INFORM vulnerability", "score, 0–10", "VU", 0),
       ("CLM.INFORM.CC", "INFORM lack of coping capacity", "score, 0–10", "CC", 0)]


@block("climate")
def climate():
    rows, info = [], {}
    # ND-GAIN: the zip's address changes with each release, so read it off the download page
    try:
        page = fetch("https://gain.nd.edu/our-work/country-index/download-data/").decode("utf-8", "replace")
        links = re.findall(r'href="([^"]*ndgain_countryindex_(\d{4})\.zip)"', page)
        url, yr = max(links, key=lambda l: l[1]) if links else ("https://gain.nd.edu/assets/647440/ndgain_countryindex_2026.zip", "2026")
        url = url if url.startswith("http") else "https://gain.nd.edu" + url
        z = zipfile.ZipFile(io.BytesIO(fetch(url)))
        for cid, _, _, path, _ in CLM:
            if not cid.startswith("CLM.NDGAIN"):
                continue
            name = next(n for n in z.namelist() if n.endswith("/" + path) and "__MACOSX" not in n)
            for r in csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig"))):
                if r["ISO3"] in SEA:
                    for k, v in r.items():
                        if k.isdigit() and num(v) is not None:
                            rows.append([r["ISO3"], cid, int(k), round(float(v), 4)])
        info["ndgain_release"] = yr
    except Exception as exc:
        print(f"  ND-GAIN failed: {exc}")
    # INFORM Risk: the latest release recomputes earlier years with the same method, so use that set
    base = "https://drmkc.jrc.ec.europa.eu/inform-index/API/InformAPI/"
    try:
        for y in range(date.today().year + 1, 2019, -1):
            wf = json.loads(fetch(base + f"Workflows/GetByWorkflowGroup/INFORM{y}") or b"[]")
            wf = [w for w in wf if re.fullmatch(rf"INFORM Risk {y}( - \d{{4}})?", w["Name"].strip())]
            if wf:
                break
        info["inform_release"] = y
        want = {path: cid for cid, _, _, path, nd in CLM if not nd}
        for w in wf:
            m = re.search(r" - (\d{4})$", w["Name"].strip())
            label = int(m.group(1)) if m else y
            data = json.loads(fetch(base + f"Countries/Scores/?WorkflowId={w['WorkflowId']}&Iso3={','.join(SEA)}&IndicatorId={','.join(want)}"))
            for r in data:
                if r["IndicatorId"] in want and r["Iso3"] in SEA and num(r["IndicatorScore"]) is not None:
                    rows.append([r["Iso3"], want[r["IndicatorId"]], label, round(float(r["IndicatorScore"]), 2)])
            time.sleep(1)
    except Exception as exc:
        print(f"  INFORM failed: {exc}")
    got = {r[1] for r in rows}
    try:  # keep previous rows for whichever source failed
        with open("data/climate_series.csv") as fh:
            rows += [[r[0], r[1], int(r[2]), float(r[3])] for r in list(csv.reader(fh))[1:] if r[1] not in got]
    except FileNotFoundError:
        pass
    if not rows:
        raise RuntimeError("no climate rows")
    rows = sorted({(r[0], r[1], r[2]): r for r in rows}.values(), key=lambda r: (r[0], r[1], r[2]))
    write_csv("data/climate_series.csv", ["country", "indicator", "year", "value"], rows)
    # replace CLM.* rows in series.csv
    with open("data/series.csv") as fh:
        old = [r for r in list(csv.reader(fh))[1:] if not r[1].startswith("CLM.")]
    allr = old + rows  # keep other pipelines' rows exactly as written
    allr.sort(key=lambda r: (r[0], r[1], int(r[2])))
    write_csv("data/series.csv", ["country", "indicator", "year", "value"], allr, eol="\r\n")  # same as fetch_wdi.py
    return info


meta["blocks"] = {k: meta["blocks"].get(k) for k in ("partners", "fdi", "fin", "climate")}
json.dump(meta, open("data/ext_meta.json", "w"), indent=1)
print("failed blocks:", meta["failed"] or "none")
if len(meta["failed"]) == 4:
    sys.exit(1)
