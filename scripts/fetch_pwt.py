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

Also writes data/pwt_series.csv: the labour share as an indicator (PWT.LABSH, % of GDP),
merged into data/series.csv by fetch_wdi.py. PWT fills years without national accounts
data by holding the share constant or interpolating, and flags them in its labour detail
file; those years are left out. No value
is written where PWT has none; the assumed 0.65 is used in the growth accounting only.
"""
import io, json, sys, time, urllib.request
import numpy as np
import pandas as pd

URL = "https://dataverse.nl/api/access/datafile/554105"   # PWT 11.0 Excel
URL_LABOUR = "https://dataverse.nl/api/access/datafile/554028"   # PWT 11.0 labour detail (Stata)
ALPHA_DEFAULT = 0.65
CODES = ["BRN", "KHM", "IDN", "LAO", "MYS", "MMR", "PHL", "SGP", "THA", "TLS", "VNM"]



def fetch(url, tries=5):
    """Download with a short socket timeout and retries: the server sometimes stalls."""
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "seasc-dashboard-bot"})
            with urllib.request.urlopen(req, timeout=45) as r:
                return r.read()
        except Exception as exc:
            print(f"  retry {url}: {exc}", flush=True)
            time.sleep(5 * (k + 1))
    raise OSError(f"could not download {url}")


raw = fetch(URL)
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


# Which labour shares are data: PWT's own flag in the labour detail file (i_labsh2):
# 0 = held constant or interpolated, 1 = observed, 2 = employees' pay observed but the
# split of self-employed income extrapolated. Only 1 and 2 are published as an indicator.
try:
    detail = pd.read_stata(io.BytesIO(fetch(URL_LABOUR)), convert_categoricals=False)
    detail = detail[detail.countrycode.isin(CODES) & detail.labsh.notna() & detail.i_labsh2.isin([1, 2])].sort_values(["countrycode", "year"])
except Exception as exc:
    print("labour detail file not read; keeping previous pwt_series.csv:", exc)
    detail = None
METHOD = {1: "mixed income split like the rest of the economy", 2: "employees only", 3: "self-employed paid the average wage", 4: "farm value added counted as labour income"}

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
for code in CODES:
    s = res[res.country == code]
    print(code, f"{s.year.min()}-{s.year.max()} ({len(s)} yrs)" if len(s) else "no data")
    m = meta.setdefault(code, {})
    m["first"], m["last"] = (int(s.year.min()), int(s.year.max())) if len(s) else (None, None)
if detail is not None and len(detail):
    ls = pd.DataFrame({"country": detail.countrycode, "indicator": "PWT.LABSH", "year": detail.year.astype(int), "value": (100 * detail.labsh.astype(float)).round(4),
                       "basis": detail.i_labsh2.map({1: "observed", 2: "self-employed split extrapolated"})})
    main = d.set_index([c_code, c_year])[c_ls]
    bad = [(r.country, r.year) for r in ls.itertuples() if abs(100 * main.get((r.country, r.year), np.nan) - r.value) > 0.01]
    if bad:
        sys.exit(f"labour shares differ between the PWT main and detail files: {bad[:5]}")
    ls.to_csv("data/pwt_series.csv", index=False)
    for code, g in ls.groupby("country"):
        meta[code]["labour_share_estimates"] = {"first": int(g.year.min()), "last": int(g.year.max()), "n": len(g),
            "part_extrapolated": int((g.basis != "observed").sum()), "method": METHOD[int(detail[detail.countrycode == code].i_labsh.iloc[-1])]}
        print("labour share", code, meta[code]["labour_share_estimates"])
else:   # keep what the previous run recorded, like the CSV
    try:
        old = json.load(open("data/growth_accounting_meta.json"))["economies"]
        for code in CODES:
            if "labour_share_estimates" in old.get(code, {}): meta[code]["labour_share_estimates"] = old[code]["labour_share_estimates"]
    except (FileNotFoundError, KeyError, ValueError):
        pass
json.dump({"source": "Penn World Table 11.0 (Feenstra, Inklaar & Timmer 2015), CC BY 4.0",
           "economies": meta}, open("data/growth_accounting_meta.json", "w"), indent=1)
