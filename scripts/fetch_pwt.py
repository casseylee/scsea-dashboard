"""Growth accounting for the 11 economies from Penn World Table (PWT 11.0).

Source: Feenstra, Inklaar and Timmer (2015), "The Next Generation of the Penn
World Table", American Economic Review 105(10); www.ggdc.net/pwt.
Licence: CC BY 4.0, so the derived data can be republished with attribution.

Decomposition (standard PWT-style, Törnqvist weights):
  g_Y = alpha * g_L + alpha * g_H + (1 - alpha) * g_K + g_TFP
  Y = rgdpna (real GDP, national-accounts growth rates)
  K = rnna (real capital stock at constant national prices)
  L = emp * avh (hours worked) where avh covers every year, else emp
  H = hc (human capital index, from years of schooling and returns to education)
  alpha = labsh (labour share), averaged over t-1 and t; 0.65 where PWT has none
Growth rates are log differences x 100, so contributions are in percentage points.
Writes data/growth_accounting.csv (annual) and prints coverage.
"""
import io, sys, urllib.request
import numpy as np
import pandas as pd

URL = "https://dataverse.nl/api/access/datafile/554105"   # PWT 11.0 Excel
ALPHA_DEFAULT = 0.65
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
used = [c for c in [c_y, c_k, c_emp, c_avh, c_hc, c_ls, c_tfp] if c]
print("non-missing years per economy:")
print(d.groupby(c_code)[used].count().to_string())
out, meta = [], {}
for code, g in d.groupby(c_code):
    g = g.set_index(c_year)
    # Hours worked only where avh covers every year that has employment;
    # otherwise persons employed, so the series is not cut short.
    emp_ok = g[c_emp].notna()
    use_h = bool(c_avh) and emp_ok.any() and g.loc[emp_ok, c_avh].notna().all()
    hours = g[c_emp] * (g[c_avh] if use_h else 1.0)
    # Labour share: fill gaps inside a country's own series (PWT imputes it
    # for many low-income economies; this only bridges missing years).
    # PWT 11.0 has no labour share at all for some economies (Brunei, Cambodia,
    # Myanmar, Viet Nam). There we assume alpha = 0.65 (capital share 0.35, the
    # Bosworth-Collins convention) and flag it in the metadata.
    assumed = g[c_ls].notna().sum() == 0
    g[c_ls] = ALPHA_DEFAULT if assumed else g[c_ls].ffill().bfill()
    meta[code] = {"labour": "hours worked" if use_h else "persons employed",
                  "labour_share": f"assumed {ALPHA_DEFAULT}" if assumed else "PWT labsh"}
    lg = lambda s: 100 * np.log(s.astype(float)).diff()
    gy, gk, gl, gh = lg(g[c_y]), lg(g[c_k]), lg(hours), lg(g[c_hc])
    a = (g[c_ls] + g[c_ls].shift(1)) / 2
    cap, lab, hum = (1 - a) * gk, a * gl, a * gh
    tfp = gy - cap - lab - hum
    rt = lg(g[c_tfp]) if c_tfp else pd.Series(np.nan, index=g.index)
    # inputs for the potential-growth projection (scripts/potential.py)
    ky = (g[c_k] / g[c_y]).dropna()
    last10 = lambda s: float(s.dropna().iloc[-10:].mean()) if s.notna().any() else None
    meta[code].update({
        "alpha": round(float(a.dropna().iloc[-10:].mean()), 3) if a.notna().any() else None,
        "k_y": round(float(ky.iloc[-1]), 3) if len(ky) else None,
        "k_y_year": int(ky.index[-1]) if len(ky) else None,
        "delta": round(last10(g["delta"]), 4) if "delta" in g.columns and g["delta"].notna().any() else None,
        "g_h_10y": round(last10(gh), 3) if gh.notna().any() else None,
        "hc": round(float(g[c_hc].dropna().iloc[-1]), 3) if g[c_hc].notna().any() else None})
    for yr in g.index:
        vals = [gy[yr], cap[yr], lab[yr], hum[yr], tfp[yr]]
        if any(pd.isna(v) for v in vals):
            continue
        out.append([code, int(yr)] + [round(float(v), 3) for v in vals] + [None if pd.isna(rt[yr]) else round(float(rt[yr]), 3)])

res = pd.DataFrame(out, columns=["country", "year", "gdp_growth", "capital", "labour_hours", "human_capital", "tfp", "tfp_pwt"])
if res.empty:
    sys.exit("no growth-accounting rows produced; leaving files untouched")
res.to_csv("data/growth_accounting.csv", index=False)
import json
for code in CODES:
    s = res[res.country == code]
    print(code, f"{s.year.min()}-{s.year.max()} ({len(s)} yrs)" if len(s) else "no data")
    m = meta.setdefault(code, {})
    m["first"], m["last"] = (int(s.year.min()), int(s.year.max())) if len(s) else (None, None)
json.dump({"source": "Penn World Table 11.0 (Feenstra, Inklaar & Timmer 2015), CC BY 4.0",
           "economies": meta}, open("data/growth_accounting_meta.json", "w"), indent=1)
