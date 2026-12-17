"""Growth accounting for the 11 economies from Penn World Table (PWT 11.0).

Source: Feenstra, Inklaar and Timmer (2015), "The Next Generation of the Penn
World Table", American Economic Review 105(10); www.ggdc.net/pwt.
Licence: CC BY 4.0, so the derived data can be republished with attribution.

Decomposition (standard PWT-style, Törnqvist weights):
  g_Y = alpha * g_L + alpha * g_H + (1 - alpha) * g_K + g_TFP
  Y = rgdpna (real GDP, national-accounts growth rates)
  K = rnna (real capital stock at constant national prices)
  L = emp * avh (hours worked; emp alone where avh is missing)
  H = hc (human capital index, from years of schooling and returns to education)
  alpha = labsh (labour share), averaged over t-1 and t
Growth rates are log differences x 100, so contributions are in percentage points.
Writes data/growth_accounting.csv (annual) and prints coverage.
"""
import io, sys, urllib.request
import numpy as np
import pandas as pd

URL = "https://dataverse.nl/api/access/datafile/554105"   # PWT 11.0 Excel
CODES = ["BRN", "KHM", "IDN", "LAO", "MYS", "MMR", "PHL", "SGP", "THA", "TLS", "VNM"]

req = urllib.request.Request(URL, headers={"User-Agent": "seasc-dashboard-bot"})
with urllib.request.urlopen(req, timeout=300) as r:
    raw = r.read()
print(f"downloaded {len(raw)/1e6:.1f} MB")
book = pd.ExcelFile(io.BytesIO(raw))
print("sheets:", book.sheet_names)
sheet = "Data" if "Data" in book.sheet_names else book.sheet_names[-1]
df = pd.read_excel(book, sheet_name=sheet)
df.columns = [str(c).strip().lower() for c in df.columns]
print("columns:", list(df.columns))

def col(*names):
    for n in names:
        if n in df.columns:
            return n
    sys.exit(f"none of {names} found in PWT columns")

c_code, c_year = col("countrycode"), col("year")
c_y, c_k = col("rgdpna"), col("rnna", "rkna")
c_emp, c_hc, c_ls = col("emp"), col("hc"), col("labsh")
c_avh = "avh" if "avh" in df.columns else None
c_tfp = "rtfpna" if "rtfpna" in df.columns else None

d = df[df[c_code].isin(CODES)].copy().sort_values([c_code, c_year])
out = []
for code, g in d.groupby(c_code):
    g = g.set_index(c_year)
    hours = g[c_emp] * (g[c_avh] if c_avh and g[c_avh].notna().any() else 1.0)
    lg = lambda s: 100 * np.log(s.astype(float)).diff()
    gy, gk, gl, gh = lg(g[c_y]), lg(g[c_k]), lg(hours), lg(g[c_hc])
    a = (g[c_ls] + g[c_ls].shift(1)) / 2
    cap, lab, hum = (1 - a) * gk, a * gl, a * gh
    tfp = gy - cap - lab - hum
    rt = lg(g[c_tfp]) if c_tfp else pd.Series(np.nan, index=g.index)
    for yr in g.index:
        vals = [gy[yr], cap[yr], lab[yr], hum[yr], tfp[yr]]
        if any(pd.isna(v) for v in vals):
            continue
        out.append([code, int(yr)] + [round(float(v), 3) for v in vals] + [None if pd.isna(rt[yr]) else round(float(rt[yr]), 3)])

res = pd.DataFrame(out, columns=["country", "year", "gdp_growth", "capital", "labour_hours", "human_capital", "tfp", "tfp_pwt"])
if res.empty:
    sys.exit("no growth-accounting rows produced; leaving files untouched")
res.to_csv("data/growth_accounting.csv", index=False)
for code in CODES:
    s = res[res.country == code]
    print(code, f"{s.year.min()}-{s.year.max()} ({len(s)} yrs)" if len(s) else "no data")
