"""Past IMF World Economic Outlook forecasts for Southeast Asia, 1990 to today.

Writes data/weo_vintages.csv: country,indicator,edition,edition_year,season,year,horizon,value,source,stale
  indicator  growth (real GDP, %), inflation (average CPI, %), current_account (% of GDP)
  horizon    year minus edition year (-2..5); below 0 is history as reported at the time
Sources, in order of edition
  1990 spring - 2022 autumn  IMF Historical WEO Forecasts Database (WEOhistorical.xlsx)
  2023 spring - 2024 autumn  statistical appendix tables A2, A4, A6, A7, A11, A12 of each report
                             (one decimal; horizons 0, 1 and 5 only)
  2025 spring onwards        IMF SDMX API
Cleaning
  placeholders dropped  Cambodia before the 1995 editions (inflation 0.0 or carried-forward growth) and Myanmar
                        inflation before the 1994 editions (index levels such as 100.0 typed in the inflation sheet)
  stale = 1             every overlapping number equals the previous edition's, so the IMF had not updated it
Run once by hand; scripts/expectations.py then adds each new edition to the same file.
Usage: python scripts/build_weo_vintages.py data/weo_vintages.csv CACHE_DIR   (needs pandas, openpyxl, pdftotext)
"""
import io, re, subprocess, sys, time, urllib.request
from pathlib import Path
import pandas as pd

OUT, CACHE = sys.argv[1], Path(sys.argv[2]); CACHE.mkdir(parents=True, exist_ok=True)
UA = "SEASC-dashboard-data-pipeline/1.0 (+https://seasc.org)"
NAMES = {"Brunei Darussalam": "BRN", "Cambodia": "KHM", "Indonesia": "IDN", "Lao P.D.R.": "LAO", "Malaysia": "MYS",
         "Myanmar": "MMR", "Philippines": "PHL", "Singapore": "SGP", "Thailand": "THA", "Timor-Leste": "TLS", "Vietnam": "VNM"}
ISO = sorted(NAMES.values())
API = "https://api.imf.org/external/sdmx/2.1/data/IMF.RES,"
MEDIA = "https://www.imf.org/-/media/files/publications/weo/"
API_ED = [("WEO,6.0.0", 2025, "S"), ("WEO_2025_OCT_VINTAGE", 2025, "F"), ("WEO_2026_APR_VINTAGE", 2026, "S"), ("WEO,9.0.0", 2026, "F")]
PDF_ED = [(2023, "S", "2023/april/english/tablea1.pdf"), (2023, "F", "2023/october/english/tablea.pdf"),
          (2024, "S", "2024/april/english/tablea.pdf"), (2024, "F", "2024/october/english/tablea.pdf")]


def get(url, name, accept="*/*"):
    p = CACHE / name
    if not p.exists():
        for k in range(6):                      # the IMF site answers 429 when asked too quickly
            try:
                r = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
                p.write_bytes(urllib.request.urlopen(r, timeout=180).read()); break
            except Exception as e:
                print("retry", url, e); time.sleep(8 * (k + 1))
        else: raise SystemExit("failed: " + url)
    return p


rows = []
def add(c, ind, y, s, year, v, src):
    if -2 <= year - y <= 5 and pd.notna(v): rows.append((c, ind, f"{y}{s}", y, s, year, year - y, round(float(v), 3), src))


# 1. historical file
x = pd.ExcelFile(get("https://www.imf.org/external/pubs/ft/weo/data/WEOhistorical.xlsx", "WEOhistorical.xlsx"))
for sheet, ind in (("ngdp_rpch", "growth"), ("pcpi_pch", "inflation"), ("bca_gdp_bp6", "current_account")):
    d = x.parse(sheet, na_values="."); d = d[d.ISOAlpha_3Code.isin(ISO)]
    for col in [c for c in d.columns if re.match(r"[SF]\d{4}", c)]:
        for c, year, v in zip(d.ISOAlpha_3Code, d.year, d[col]): add(c, ind, int(col[1:5]), col[0], int(year), v, "historical file")

# 2. statistical appendix tables. Each row: [10-year average,] eight past years, next two years, five years out
def num(t): return float(t.replace("–", "-").replace("−", "-"))
for y, s, path in PDF_ED:
    p = get(MEDIA + path, f"{y}{s}.pdf"); txt = subprocess.run(["pdftotext", "-layout", str(p), "-"], capture_output=True, text=True, check=True).stdout
    table, got = None, set()
    for ln in txt.splitlines():
        m = re.match(r"\s*Table A(\d+)\.", ln)
        if m: table = int(m[1])
        spec = {2: ("growth", 1), 4: ("growth", 1), 6: ("inflation", 1), 7: ("inflation", 1), 11: ("current_account", 0), 12: ("current_account", 0)}.get(table)
        if not spec: continue
        for n, c in NAMES.items():
            m = re.match(r"\s*" + re.escape(n) + r"\d?\s+(.*)", ln)
            if not m or (c, spec[0]) in got: continue
            tok = re.findall(r"[–−-]?\d+(?:\.\d+)?|\. ?\. ?\.|…", m[1])[spec[1]:]
            yrs = list(range(y - 8, y + 2)) + [y + 5]
            assert len(tok) >= len(yrs), (y, s, ln)
            for yr, t in zip(yrs, tok):
                if re.match(r"[–−-]?\d", t): add(c, spec[0], y, s, yr, num(t), "report table")
            got.add((c, spec[0]))
    print(y, s, "missing:", [(c, i) for c in ISO for i in ("growth", "inflation", "current_account") if (c, i) not in got])

# 3. API
code = {"NGDP_RPCH": "growth", "PCPIPCH": "inflation", "BCA_NGDPD": "current_account"}
for flow, y, s in API_ED:
    p = get(f"{API}{flow}/{'+'.join(ISO)}.{'+'.join(code)}.A?startPeriod={y - 2}", f"api_{y}{s}.csv", "application/vnd.sdmx.data+csv;version=1.0.0")
    d = pd.read_csv(p, low_memory=False); print(y, s, "published", d.PUBLICATION_DATE.iloc[0][:10])
    for c, i, yr, v in zip(d.COUNTRY, d.INDICATOR, d.TIME_PERIOD, d.OBS_VALUE): add(c, code[i], y, s, int(yr), v, "IMF API")

o = pd.DataFrame(rows, columns="country indicator edition edition_year season year horizon value source".split())
assert not o.duplicated(["country", "indicator", "edition", "year"]).any()
o = o[~((o.country == "KHM") & (o.edition_year < 1995)) & ~((o.country == "MMR") & (o.indicator == "inflation") & (o.edition_year < 1994))]
o["_s"] = o.season.map({"S": 0, "F": 1})
o["_t"] = o.edition_year * 2 + o._s
prev = o[["country", "indicator", "_t", "year", "value"]].assign(_t=o._t + 1)
m = o.merge(prev, on=["country", "indicator", "_t", "year"], how="left", suffixes=("", "_p")).dropna(subset="value_p")
st = (m.value == m.value_p).groupby([m.country, m.indicator, m._t]).agg(["all", "size"])
st = st[st["all"] & (st["size"] >= 5)].index
o["stale"] = [int(k in st) for k in zip(o.country, o.indicator, o._t)]
o = o.sort_values(["country", "indicator", "_t", "year"]).drop(columns=["_s", "_t"]); o.to_csv(OUT, index=False)
print(len(o), "rows", o.edition.nunique(), "editions")
