"""Fetch quarterly and monthly "fast" indicators for the high-frequency break tests.

Writes data/hf_raw.csv (country, series, freq, period, value, adj) and data/hf_meta.json.
Periods are YYYY-MM (monthly) or YYYY-Qn (quarterly). adj is "SA" when the publisher's own seasonally
adjusted series is used and "NSA" otherwise; scripts/hf_breaks.py tests NSA series for seasonality and adjusts
them itself.

Sources (both allow reuse with attribution):
  IMF QNEA (IMF.STA,QNEA)  real GDP, quarterly (B1GQ at constant prices, national currency). For each economy the
                           longer of the publisher's seasonally adjusted and unadjusted series is kept (ties go to
                           the adjusted one).
  IMF IMTS (IMF.STA,IMTS)  merchandise exports (fob) and imports (cif) to and from the world, US$, monthly.
  IMF CPI  (IMF.STA,CPI)   headline consumer price index, monthly (SRP_IX: the IMF's spliced index, back to 1990).
  IMF ER   (IMF.STA,ER)    national currency per US dollar, period average, monthly. Timor-Leste uses the dollar.
  BIS WS_TC                credit to the private non-financial sector from all lenders, national currency,
                           adjusted for breaks, quarterly (BIS covers Indonesia, Malaysia, Singapore, Thailand).
A failed block keeps the rows it had before. Standard library only.
"""
import csv, io, json, os, time, urllib.request
from collections import defaultdict
from datetime import date

ROOT = os.path.join(os.path.dirname(__file__), "..")
D = lambda f: os.path.join(ROOT, "data", f)
SEA = ["BRN", "KHM", "IDN", "LAO", "MYS", "MMR", "PHL", "SGP", "THA", "TLS", "VNM"]
ISO2 = {"IDN": "ID", "MYS": "MY", "PHL": "PH", "SGP": "SG", "THA": "TH", "VNM": "VN", "KHM": "KH",
        "LAO": "LA", "MMR": "MM", "BRN": "BN", "TLS": "TL"}
ISO3 = {v: k for k, v in ISO2.items()}
IMF = "https://api.imf.org/external/sdmx/2.1/data/"
BIS = "https://stats.bis.org/api/v2/data/dataflow/BIS/"
HDR = {"User-Agent": "SEASC-dashboard-data-pipeline/1.0 (+https://seasc.org)"}
SDMX_CSV = "application/vnd.sdmx.data+csv;version=1.0.0"
START = "1990"

SERIES = {
    "gdp": {"label": "Real GDP", "freq": "Q", "source": "IMF QNEA", "unit": "national currency, constant prices"},
    "exports": {"label": "Merchandise exports", "freq": "M", "source": "IMF IMTS", "unit": "US$"},
    "imports": {"label": "Merchandise imports", "freq": "M", "source": "IMF IMTS", "unit": "US$"},
    "cpi": {"label": "Consumer prices", "freq": "M", "source": "IMF CPI", "unit": "index"},
    "fx": {"label": "Exchange rate (per US$)", "freq": "M", "source": "IMF ER", "unit": "national currency per US$"},
    "credit": {"label": "Private credit", "freq": "Q", "source": "BIS total credit", "unit": "national currency"},
}


def fetch(url, accept=None, tries=4, timeout=180):
    h = dict(HDR)
    if accept:
        h["Accept"] = accept
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
                return r.read().decode("utf-8")
        except Exception as exc:
            print(f"  retry {k + 1} {url[:120]}: {exc}")
            time.sleep(6 * (k + 1))
    raise RuntimeError(f"failed: {url}")


def rows(url, accept=None):
    return list(csv.DictReader(io.StringIO(fetch(url, accept))))


def num(v):
    try:
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def period(p):
    """IMF uses 2020-M01 / 2020-Q1; BIS uses 2020-01 / 2020-Q1."""
    p = p.strip()
    if "-M" in p:
        return p.replace("-M", "-")
    return p


def imf_gdp():
    out, info = [], {}
    rr = rows(IMF + f"IMF.STA,QNEA/{'+'.join(SEA)}.B1GQ.Q..XDC.Q?startPeriod={START}-Q1", SDMX_CSV)
    by = defaultdict(dict)
    for r in rr:
        v = num(r.get("OBS_VALUE"))
        if v is not None and v > 0:
            by[(r["COUNTRY"], r["S_ADJUSTMENT"])][period(r["TIME_PERIOD"])] = v
    for c in SEA:
        sa, nsa = by.get((c, "SA"), {}), by.get((c, "NSA"), {})
        if not sa and not nsa:
            continue
        adj, ser = ("SA", sa) if len(sa) >= len(nsa) else ("NSA", nsa)
        info[c] = adj
        out += [(c, "gdp", "Q", p, v, adj) for p, v in sorted(ser.items())]
    return out, info


def imf_trade():
    out = []
    rr = rows(IMF + f"IMF.STA,IMTS/{'+'.join(SEA)}.XG_FOB_USD+MG_CIF_USD.G001.M?startPeriod={START}-01", SDMX_CSV)
    for r in rr:
        v = num(r.get("OBS_VALUE"))
        if v is not None and v > 0:
            s = "exports" if r["INDICATOR"].startswith("XG") else "imports"
            out.append((r["COUNTRY"], s, "M", period(r["TIME_PERIOD"]), v, "NSA"))
    return out, {}


def imf_cpi():
    out = []
    rr = rows(IMF + f"IMF.STA,CPI/{'+'.join(SEA)}.CPI._T.SRP_IX.M?startPeriod={START}-01", SDMX_CSV)
    for r in rr:
        v = num(r.get("OBS_VALUE"))
        if v is not None and v > 0:
            out.append((r["COUNTRY"], "cpi", "M", period(r["TIME_PERIOD"]), v, "NSA"))
    return out, {}


def imf_fx():
    out = []
    econ = [c for c in SEA if c != "TLS"]
    rr = rows(IMF + f"IMF.STA,ER/{'+'.join(econ)}.USD_XDC.PA_RT.M?startPeriod={START}-01", SDMX_CSV)
    for r in rr:
        v = num(r.get("OBS_VALUE"))
        if v is not None and v > 0:
            out.append((r["COUNTRY"], "fx", "M", period(r["TIME_PERIOD"]), v, "NSA"))
    return out, {}


def bis_credit():
    out = []
    areas = "+".join(ISO2[c] for c in ("IDN", "MYS", "PHL", "SGP", "THA", "VNM"))
    rr = rows(BIS + f"WS_TC/2.0/Q.{areas}.P.A.M.XDC.A?format=csv&startPeriod={START}")
    for r in rr:
        v = num(r.get("OBS_VALUE"))
        if v is not None and v > 0:
            out.append((ISO3[r["BORROWERS_CTY"]], "credit", "Q", period(r["TIME_PERIOD"]), v, "NSA"))
    return out, {}



def main():
    try:
        old = list(csv.DictReader(open(D("hf_raw.csv"))))
    except FileNotFoundError:
        old = []
    blocks = {"gdp": imf_gdp, "trade": imf_trade, "cpi": imf_cpi, "fx": imf_fx, "credit": bis_credit}
    owns = {"gdp": {"gdp"}, "trade": {"exports", "imports"}, "cpi": {"cpi"}, "fx": {"fx"}, "credit": {"credit"}}
    allrows, meta = [], {"updated": date.today().isoformat(), "series": SERIES, "gdp_adjustment": {}, "failed": []}
    for name, fn in blocks.items():
        try:
            got, info = fn()
            if not got:
                raise RuntimeError("no rows")
            allrows += got
            if name == "gdp":
                meta["gdp_adjustment"] = info
            print(f"{name}: {len(got)} rows, {len({r[0] for r in got})} economies")
        except Exception as exc:
            print(f"{name} FAILED ({exc}); keeping previous rows")
            meta["failed"].append(name)
            allrows += [(r["country"], r["series"], r["freq"], r["period"], float(r["value"]), r["adj"])
                        for r in old if r["series"] in owns[name]]
    allrows.sort(key=lambda r: (r[1], r[0], r[3]))
    with open(D("hf_raw.csv"), "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["country", "series", "freq", "period", "value", "adj"])
        w.writerows([(c, s, fq, p, f"{v:.6g}", a) for c, s, fq, p, v, a in allrows])
    cover = defaultdict(dict)
    for c, s, fq, p, v, a in allrows:
        d = cover[s].setdefault(c, [p, p])
        d[0], d[1] = min(d[0], p), max(d[1], p)
    meta["coverage"] = cover
    json.dump(meta, open(D("hf_meta.json"), "w"), indent=1)
    print("wrote hf_raw.csv:", len(allrows), "rows")


if __name__ == "__main__":
    main()
