"""Exchange rates, monetary policy and the balance of payments (Exchange rates tab)

Questions (Cassey, 2026-12-19): short- and long-run exchange rate dynamics; how they relate to shocks and to
long-run structural change in trade and financial integration; whether the equilibrium exchange rate shifts when
structural change takes place; exchange rate pass-through to domestic inflation (macro resilience); how regional
monetary policy responds to the US Federal Reserve in the short run; and the balance of payments.

Fetches (all public, reuse allowed with attribution)
  BIS  WS_XRU       monthly average exchange rates against the US dollar, 11 economies + 9 partners
  BIS  WS_LONG_CPI  monthly consumer prices (index) for 5 ASEAN economies and partners
  BIS  WS_EER       BIS broad nominal and real effective exchange rates (IDN MYS PHL SGP THA, from 1994)
  BIS  WS_CBPOL     central bank policy rates (IDN MYS PHL THA)
  IMF  CPI          consumer price index for the other ASEAN economies (index, spliced back with year-on-year rates)
  IMF  WEO          real GDP per head at PPP (relative productivity), GDP in US dollars
  IMF  IIP          external assets, liabilities, net position; reserve assets (annual and quarterly)
  IMF  BOP          current account, net and gross flows of direct, portfolio and other investment, reserves
Reads data/series.csv (trade openness, government consumption, primary exports, imports), data/trade_bilateral.csv
(partner trade weights), data/ext_fin.csv (Fed funds rate, US 10-year yield, commodity prices), data/breaks.csv.
Writes data/fx.json (all results) and data/fx_monthly.csv (exchange rate indices, prices, policy rates).

Methods are described in the Methods & sources tab (#m-fx). Standard library plus numpy and pandas.
"""
import csv, io, json, os, time, urllib.request
from datetime import date

import numpy as np
import pandas as pd

ROOT = os.path.join(os.path.dirname(__file__), "..")
D = lambda f: os.path.join(ROOT, "data", f)
SEA = ["BRN", "KHM", "IDN", "LAO", "MYS", "MMR", "PHL", "SGP", "THA", "TLS", "VNM"]
ISO2 = {"BRN": "BN", "KHM": "KH", "IDN": "ID", "LAO": "LA", "MYS": "MY", "MMR": "MM", "PHL": "PH", "SGP": "SG",
        "THA": "TH", "TLS": "TL", "VNM": "VN", "AUS": "AU", "CHN": "CN", "EU": "XM", "GBR": "GB", "HKG": "HK",
        "IND": "IN", "JPN": "JP", "KOR": "KR", "USA": "US"}
PARTNERS = ["AUS", "CHN", "EU", "GBR", "HKG", "IND", "JPN", "KOR", "USA"]   # Taiwan left out: no public monthly CPI
BIS5 = ["IDN", "MYS", "PHL", "SGP", "THA"]
POL4 = ["IDN", "MYS", "PHL", "THA"]
UA = "SEASC-dashboard-data-pipeline/1.0 (+https://seasc.org)"
BIS = "https://stats.bis.org/api/v2/data/dataflow/BIS/"
IMF = "https://api.imf.org/external/sdmx/2.1/data/"
Z90 = 1.645
MMR_FROM = "2012-06"

# Inflation-targeting adoption (central bank announcements)
IT_START = {"THA": "2000-05", "PHL": "2002-01", "IDN": "2005-07"}

# Exchange rate arrangements, hand-coded from IMF AREAER and central bank sources (AI-assisted draft; check
# before citing). kind: peg, board, band (crawl or band), managed, float, dollar (foreign currency as legal tender)
REGIMES = {
    "BRN": [("1967-06", None, "Currency board, 1:1 with the Singapore dollar", "board")],
    "KHM": [("1993-01", None, "Managed float; economy largely dollarised", "managed")],
    "IDN": [("1978-11", "1997-08", "Managed crawl against a basket, band widened in 1994-96", "band"),
            ("1997-08", "2005-07", "Float after the band was abandoned in the Asian crisis", "float"),
            ("2005-07", None, "Float with inflation targeting", "float")],
    "LAO": [("1990-01", "1999-12", "Managed float; large depreciation in 1997-99", "managed"),
            ("2000-01", None, "Managed float against the US dollar and baht; partly dollarised", "managed")],
    "MYS": [("1975-09", "1998-09", "Managed float against a basket", "managed"),
            ("1998-09", "2005-07", "Peg at 3.80 ringgit per US dollar, with capital controls (eased from 1999)", "peg"),
            ("2005-07", None, "Managed float against a basket", "managed")],
    "MMR": [("1977-01", "2012-04", "Official rate pegged to the SDR; parallel market rate far weaker", "peg"),
            ("2012-04", "2021-02", "Managed float", "managed"),
            ("2021-02", None, "Controls and an administered reference rate after the coup", "peg")],
    "PHL": [("1984-10", "1997-07", "Float, heavily managed before the Asian crisis", "managed"),
            ("1997-07", "2002-01", "Float", "float"),
            ("2002-01", None, "Float with inflation targeting", "float")],
    "SGP": [("1981-01", None, "Managed float of the trade-weighted Singapore dollar within an undisclosed band; "
             "the exchange rate is the main tool of monetary policy", "band")],
    "THA": [("1984-11", "1997-07", "Peg to a basket dominated by the US dollar", "peg"),
            ("1997-07", "2000-05", "Managed float", "managed"),
            ("2000-05", None, "Managed float with inflation targeting", "managed")],
    "TLS": [("2000-01", None, "US dollar is legal tender", "dollar")],
    "VNM": [("1989-03", "2015-12", "Official rate in a band around a US dollar reference, adjusted in steps", "band"),
            ("2016-01", None, "Daily central rate against a basket, with a band", "band")],
}

# Global shock episodes: month of onset (first month of pressure)
EPISODES = [("afc", "Asian financial crisis", "1997-07"), ("gfc", "Global financial crisis", "2008-09"),
            ("taper", "Taper tantrum", "2013-05"), ("cny", "Renminbi devaluation", "2015-08"),
            ("tariff", "US-China tariffs and Fed hikes", "2018-03"), ("covid", "COVID-19", "2020-02"),
            ("fed22", "Fed tightening", "2022-03"), ("mideast", "Middle East conflict", "2026-03")]

# indicators from series.csv used in the long-run analysis; structural indicators used to date breaks
STRUCT = {"NE.TRD.GNFS.ZS": "Trade, % of GDP", "BX.KLT.DINV.WD.GD.ZS": "FDI inflows, % of GDP",
          "NV.IND.MANF.ZS": "Manufacturing, % of GDP", "SL.IND.EMPL.ZS": "Industry jobs, % of employment",
          "SL.AGR.EMPL.ZS": "Farm jobs, % of employment", "TRD.X.MHT": "Medium/high-tech exports, % of exports",
          "FS.AST.PRVT.GD.ZS": "Private credit, % of GDP", "NV.SRV.TOTL.ZS": "Services, % of GDP"}


# ---------------------------------------------------------------- fetching
def get(url, accept=None, timeout=180):
    h = {"User-Agent": UA}
    if accept:
        h["Accept"] = accept
    for k in range(4):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout).read().decode("utf-8")
        except Exception as exc:
            print(f"  retry {k + 1} {url[:100]}: {exc}")
            time.sleep(6 * (k + 1))
    raise RuntimeError("fetch failed: " + url)


def bis(flow, key, start="1950-01"):
    t = get(f"{BIS}{flow}/1.0/{key}?format=csv&startPeriod={start}")
    return [r for r in csv.DictReader(io.StringIO(t)) if r.get("OBS_VALUE") not in ("", "NaN", None)]


def imf(path):
    t = get(IMF + path, "application/vnd.sdmx.data+csv;version=1.0.0")
    return [r for r in csv.DictReader(io.StringIO(t)) if r.get("OBS_VALUE") not in ("", None)]


def mper(p):                      # '2026-M03' / '2026-03' -> Period
    return pd.Period(p.replace("-M", "-")[:7], "M")


def qper(p):                      # '2026-Q3'
    return pd.Period(p.replace("-", ""), "Q")


def fetch():
    inv = {v: k for k, v in ISO2.items()}
    allc = SEA + PARTNERS
    # exchange rates against the US dollar (local currency per USD)
    usd = {}
    rows = bis("WS_XRU", "M." + "+".join(ISO2[c] for c in allc if c not in ("USA", "TLS")) + "+DE..A")
    tmp = {}
    for r in rows:
        tmp.setdefault(r["REF_AREA"], {})[mper(r["TIME_PERIOD"])] = float(r["OBS_VALUE"])
    for a, s in tmp.items():
        if a in inv:
            usd[inv[a]] = pd.Series(s).sort_index()
    # euro before the euro area series starts: Deutsche mark, converted at 1.95583 DEM per EUR
    if "DE" in tmp:
        de = pd.Series(tmp["DE"]).sort_index()
        de = de[de.index < pd.Period("1999-01", "M")] / 1.95583
        eu = usd.get("EU", pd.Series(dtype=float))
        usd["EU"] = pd.concat([de[~de.index.isin(eu.index)], eu]).sort_index()
    # Myanmar: the official rate before the April 2012 float was far from the market rate, so it says nothing
    # about prices; use the series from June 2012 only
    if "MMR" in usd:
        usd["MMR"] = usd["MMR"][usd["MMR"].index >= pd.Period(MMR_FROM, "M")]
    usd["USA"] = None
    usd["TLS"] = None
    print("USD rates:", {k: (str(v.index[0]), str(v.index[-1])) for k, v in usd.items() if v is not None})

    # consumer prices
    cpi = {}
    tmp = {}
    for r in bis("WS_LONG_CPI", "M." + "+".join(ISO2[c] for c in BIS5 + PARTNERS) + "+DE.628"):
        tmp.setdefault(r["REF_AREA"], {})[mper(r["TIME_PERIOD"])] = float(r["OBS_VALUE"])
    for a, s in tmp.items():
        if a in inv:
            cpi[inv[a]] = pd.Series(s).sort_index()
    if "DE" in tmp:                     # euro area prices before 1990: Germany, chained
        de = pd.Series(tmp["DE"]).sort_index()
        eu = cpi["EU"]
        f = eu.iloc[0] / de.get(eu.index[0], np.nan)
        cpi["EU"] = pd.concat([de[de.index < eu.index[0]] * f, eu]).sort_index()
    others = [c for c in SEA if c not in BIS5]
    ix, yy = {}, {}
    for r in imf(f"IMF.STA,CPI/{'+'.join(others)}.CPI._T.IX+YOY_PCH_PA_PT+SRP_YOY_PCH_PA_PT.M?startPeriod=1970"):
        tgt = ix if r["TYPE_OF_TRANSFORMATION"] == "IX" else yy
        key = (r["COUNTRY"], r["TYPE_OF_TRANSFORMATION"]) if tgt is yy else r["COUNTRY"]
        tgt.setdefault(key, {})[mper(r["TIME_PERIOD"])] = float(r["OBS_VALUE"])
    for c in others:
        s = pd.Series(ix.get(c, {}), dtype=float).sort_index()
        y = pd.Series(yy.get((c, "YOY_PCH_PA_PT"), {}), dtype=float)
        y2 = pd.Series(yy.get((c, "SRP_YOY_PCH_PA_PT"), {}), dtype=float)
        y = y.combine_first(y2).sort_index()
        if s.empty and y.empty:
            continue
        if s.empty:                      # build an index from year-on-year rates alone
            s = pd.Series({y.index[11]: 100.0}) if len(y) > 12 else pd.Series(dtype=float)
        s = s.dropna()
        # splice backwards: P[t-12] = P[t] / (1 + yoy[t]/100)
        first = s.index[0]
        p = first
        while True:
            back = p - 12
            if p not in y.index or np.isnan(y[p]):
                break
            if back in s.index:
                p = back
                continue
            s[back] = s[p] / (1 + y[p] / 100)
            p = back
        s = s.sort_index()
        # fill months between spliced annual points by log-linear interpolation
        full = pd.period_range(s.index[0], s.index[-1], freq="M")
        s = np.exp(np.log(s.reindex(full)).interpolate(limit_area="inside"))
        cpi[c] = s
    print("CPI:", {k: str(v.index[0]) for k, v in cpi.items()})

    # BIS effective exchange rates
    beer = {}
    for r in bis("WS_EER", "M.N+R.B." + "+".join(ISO2[c] for c in BIS5), "1994-01"):
        beer.setdefault((inv[r["REF_AREA"]], r["EER_TYPE"]), {})[mper(r["TIME_PERIOD"])] = float(r["OBS_VALUE"])
    beer = {k: pd.Series(v).sort_index() for k, v in beer.items()}

    # policy rates
    pol = {}
    for r in bis("WS_CBPOL", "M." + "+".join(ISO2[c] for c in POL4 + ["USA"]), "1980-01"):
        pol.setdefault(inv[r["REF_AREA"]], {})[mper(r["TIME_PERIOD"])] = float(r["OBS_VALUE"])
    pol = {k: pd.Series(v).sort_index() for k, v in pol.items()}

    # WEO: real GDP per head at PPP, GDP in US dollars
    wcode = {"EU": "G998"}
    weo = {}
    keys = "+".join(wcode.get(c, c) for c in SEA + PARTNERS)
    for r in imf(f"IMF.RES,WEO/{keys}.NGDPRPPPPC+NGDPD.A?startPeriod=1980"):
        c = {v: k for k, v in wcode.items()}.get(r["COUNTRY"], r["COUNTRY"])
        weo.setdefault((c, r["INDICATOR"]), {})[int(r["TIME_PERIOD"][:4])] = float(r["OBS_VALUE"])

    # IIP: annual assets, liabilities, net; quarterly reserves
    iip = {}
    for r in imf(f"IMF.STA,IIP/{'+'.join(SEA)}.A_P+L_P+NETAL_P.IIP+NIIP+R.USD.A+Q?startPeriod=1980"):
        k = (r["COUNTRY"], r["BOP_ACCOUNTING_ENTRY"] + "." + r["INDICATOR"], r["FREQUENCY"])
        if k in iip and r["TIME_PERIOD"] in iip[k]:
            continue
        iip.setdefault(k, {})[r["TIME_PERIOD"]] = float(r["OBS_VALUE"])

    # BOP flows
    bop = {}
    for r in imf(f"IMF.STA,BOP/{'+'.join(SEA)}.NETCD_T+NNAFANIL_T+L_NIL_T+A_T.CAB+D_F+P_F+O_F+R_F+EO+F_F7.USD.Q+A"
                 "?startPeriod=1975"):
        k = (r["COUNTRY"], r["BOP_ACCOUNTING_ENTRY"] + "." + r["INDICATOR"], r["FREQUENCY"])
        if k in bop and r["TIME_PERIOD"] in bop[k]:
            continue
        bop.setdefault(k, {})[r["TIME_PERIOD"]] = float(r["OBS_VALUE"])
    return usd, cpi, beer, pol, weo, iip, bop


# ---------------------------------------------------------------- helpers
def ols(y, X):
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    return b, y - X @ b


def nw_se(X, e, L):
    n, k = X.shape
    Xi = np.linalg.pinv(X.T @ X)
    u = X * e[:, None]
    S = u.T @ u
    for l in range(1, L + 1):
        w = 1 - l / (L + 1)
        G = u[l:].T @ u[:-l]
        S += w * (G + G.T)
    V = Xi @ S @ Xi * n / max(n - k, 1)
    return np.sqrt(np.clip(np.diag(V), 0, None))


def dk_se(X, e, t_index, L):
    """Driscoll-Kraay covariance (panel, robust to cross-sectional and serial correlation)."""
    n, k = X.shape
    Xi = np.linalg.pinv(X.T @ X)
    ts = np.unique(t_index)
    hm = np.vstack([(X[t_index == t] * e[t_index == t, None]).sum(0) for t in ts])
    S = hm.T @ hm
    for l in range(1, L + 1):
        w = 1 - l / (L + 1)
        G = hm[l:].T @ hm[:-l]
        S += w * (G + G.T)
    T = len(ts)
    V = Xi @ S @ Xi * (n - 1) / max(n - k, 1) * T / max(T - 1, 1)
    return np.sqrt(np.clip(np.diag(V), 0, None))


def hp(x, lam):
    """Hodrick-Prescott trend (dense solve; series are a few hundred points)."""
    n = len(x)
    if n < 5:
        return x.copy()
    Dm = np.zeros((n - 2, n))
    for i in range(n - 2):
        Dm[i, i:i + 3] = [1, -2, 1]
    return np.linalg.solve(np.eye(n) + lam * Dm.T @ Dm, x)


def r(v, d=2):
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if not np.isfinite(f) else round(f, d)


def weights(year_from=1990, year_to=2026):
    """Partner trade weights by year: average of export and import shares (Comtrade), normalised later."""
    tb = pd.read_csv(D("trade_bilateral.csv"))
    tb["w"] = tb[["export_share", "import_share"]].mean(axis=1)
    out = {}
    for c in SEA:
        t = tb[(tb.country == c) & (tb.partner.isin(PARTNERS + SEA)) & (tb.partner != c)]
        if t.empty:
            continue
        p = t.pivot_table(index="year", columns="partner", values="w").sort_index()
        p = p.rolling(3, min_periods=1).mean()          # three-year averages, like the BIS and IMF
        full = p.reindex(range(year_from, year_to + 1)).ffill().bfill()
        out[c] = full.fillna(0)
    return out


# ---------------------------------------------------------------- effective exchange rates
def build_eer(usd, cpi, W):
    """Chain-linked nominal and real effective exchange rates (index 2020 = 100; up = appreciation)."""
    idx = pd.period_range("1990-01", pd.Period(date.today(), "M"), freq="M")
    lu = {}
    for c in SEA + PARTNERS:
        s = usd.get(c)
        lu[c] = pd.Series(0.0, index=idx) if s is None else np.log(s.reindex(idx))
    lu["TLS"] = pd.Series(0.0, index=idx)
    lp = {c: np.log(cpi[c].reindex(idx)) for c in cpi}
    out = {}
    for c in SEA:
        if c not in W or c not in usd and c != "TLS":
            continue
        w = W[c]
        dn = pd.Series(np.nan, index=idx)
        dr = pd.Series(np.nan, index=idx)
        dpstar = pd.Series(np.nan, index=idx)
        for t in range(1, len(idx)):
            y = idx[t].year
            if y not in w.index:
                continue
            wr = w.loc[y]
            num_n = den_n = num_r = den_r = 0.0
            num_p = 0.0
            for j, wj in wr.items():
                if wj <= 0 or j not in lu:
                    continue
                a = lu[j].iloc[t] - lu[j].iloc[t - 1]
                b = lu[c].iloc[t] - lu[c].iloc[t - 1]
                if np.isnan(a) or np.isnan(b):
                    continue
                num_n += wj * (a - b)
                den_n += wj
                if c in lp and j in lp:
                    pc = lp[c].iloc[t] - lp[c].iloc[t - 1]
                    pj = lp[j].iloc[t] - lp[j].iloc[t - 1]
                    if not (np.isnan(pc) or np.isnan(pj)):
                        num_r += wj * (a - b + pc - pj)
                        num_p += wj * pj
                        den_r += wj
            if den_n > 0.5 * wr.sum():
                dn.iloc[t] = num_n / den_n
            if den_r > 0.5 * wr.sum():
                dr.iloc[t] = num_r / den_r
                dpstar.iloc[t] = num_p / den_r
        if c == "TLS":                       # US dollar adopted in January 2000
            dn, dr, dpstar = (x[x.index >= pd.Period("2000-02", "M")] for x in (dn, dr, dpstar))
        res = {}
        for k, d in (("neer", dn), ("reer", dr), ("pstar", dpstar)):
            d = d.copy()
            v = d.notna()
            if v.sum() < 24:
                continue
            first = v.idxmax()
            # cumulate from the first valid month; stop at the first gap after it
            s = d.loc[first:]
            gap = s.isna()
            if gap.any():
                s = s.loc[:gap.idxmax() - 1] if gap.idxmax() > first else s
            lvl = s.cumsum()
            if k != "pstar":
                base = lvl[[p for p in lvl.index if p.year == 2020]].mean() if any(p.year == 2020 for p in lvl.index) else lvl.iloc[-1]
                lvl = 100 * np.exp(lvl - base)
            else:
                lvl = 100 * lvl
            res[k] = lvl.dropna()
        out[c] = res
    return out


# ---------------------------------------------------------------- 1. short and long run
def horizon_split(neer, reer, hs=(1, 3, 6, 12, 24, 36, 60, 120)):
    """Engel (1999): share of real exchange rate movements at horizon h due to the nominal rate.
    q = n + (p - p*). Share = E[dn^2] / (E[dn^2] + E[d(p-p*)^2])."""
    q = 100 * np.log(reer)
    n = 100 * np.log(neer.reindex(q.index))
    rel = q - n
    out = []
    for h in hs:
        dn, drl = (n - n.shift(h)).dropna(), (rel - rel.shift(h)).dropna()
        ix = dn.index.intersection(drl.index)
        if len(ix) < max(60, 2 * h):
            out.append(None)
            continue
        a, b = (dn[ix] ** 2).mean(), (drl[ix] ** 2).mean()
        out.append(r(100 * a / (a + b), 1))
    return list(hs), out


def episodes(usd, eer):
    """For each global shock: largest depreciation within 12 months of onset, change after 12 months, months to recover."""
    res = {}
    for c in SEA:
        res[c] = {}
        for key, name, start in EPISODES:
            p0 = pd.Period(start, "M") - 1
            row = {}
            for lab, s in (("usd", None if usd.get(c) is None else -100 * np.log(usd[c])),
                           ("neer", None if "neer" not in eer.get(c, {}) else 100 * np.log(eer[c]["neer"]))):
                if s is None or p0 not in s.index:
                    row[lab] = None
                    continue
                w = s.loc[p0:p0 + 12]
                if len(w) < 4:
                    row[lab] = None
                    continue
                ch = 100 * (np.exp((w - s[p0]) / 100) - 1)   # % change in the value of the currency, negative = depreciation
                trough = ch.idxmin()
                after = s.loc[trough:p0 + 60]
                rec = after[after >= s[p0] - 1]     # back within 1% of the pre-shock level
                row[lab] = {"max_dep": r(-ch.min(), 1), "at": str(trough), "m12": r(ch.iloc[-1] if len(ch) >= 13 else None, 1),
                            "recover": (rec.index[0] - p0).n if len(rec) else None,
                            "censored": len(after) < 48 and not len(rec)}
            res[c][key] = row
    return res


def crashes(usd):
    """Laeven and Valencia (2018) currency crises: annual depreciation against the US dollar of at least 30% and at
    least 10 points more than the year before; first year counted, later years within 5 years skipped."""
    out = {}
    for c in SEA:
        s = usd.get(c)
        if s is None:
            continue
        a = s.groupby(s.index.year).mean()
        a = a[[y for y in a.index if (s.index.year == y).sum() >= 10]]
        dep = 100 * (a / a.shift(1) - 1)
        last = -99
        yrs = []
        for y, d in dep.items():
            if np.isnan(d):
                continue
            prev = dep.get(y - 1, np.nan)
            if d >= 30 and (np.isnan(prev) or d - prev >= 10) and y - last > 5:
                yrs.append({"year": int(y), "dep": r(d, 1)})
                last = y
        out[c] = yrs
    return out


def vol_by_period(neer):
    """Standard deviation of monthly % changes by period."""
    d = 100 * np.log(neer).diff().dropna()
    per = [("1990-96", 1990, 1996), ("1997-98", 1997, 1998), ("1999-07", 1999, 2007), ("2008-19", 2008, 2019), ("2020-26", 2020, 2026)]
    return {k: r(d[(d.index.year >= a) & (d.index.year <= b)].std(), 2) if ((d.index.year >= a) & (d.index.year <= b)).sum() >= 24 else None
            for k, a, b in per}


# ---------------------------------------------------------------- 2. equilibrium exchange rate (BEER)
def load_series():
    s = pd.read_csv(D("series.csv"))
    s.columns = [x.strip() for x in s.columns]
    return s.pivot_table(index=["country", "year"], columns="indicator", values="value")


def build_annual(eer, weo, iip, W, ser):
    rows = []
    for c in SEA:
        if "reer" not in eer.get(c, {}):
            continue
        q = eer[c]["reer"]
        qa = q.groupby(q.index.year).agg(["mean", "count"])
        qa = qa[qa["count"] >= 9]["mean"]
        for y, v in qa.items():
            if y > date.today().year - 1:
                continue
            rec = {"country": c, "year": int(y), "q": 100 * np.log(v)}
            own = weo.get((c, "NGDPRPPPPC"), {}).get(y)
            if own and c in W and y in W[c].index:
                wr = W[c].loc[y]
                num = den = 0.0
                for j, wj in wr.items():
                    pj = weo.get((j, "NGDPRPPPPC"), {}).get(y)
                    if pj and wj > 0:
                        num += wj * np.log(pj)
                        den += wj
                if den > 0.5 * wr.sum():
                    rec["rp"] = 100 * (np.log(own) - num / den)
            gdp = weo.get((c, "NGDPD"), {}).get(y)
            a = iip.get((c, "A_P.IIP", "A"), {}).get(str(y))
            l = iip.get((c, "L_P.IIP", "A"), {}).get(str(y))
            nf = iip.get((c, "NETAL_P.NIIP", "A"), {}).get(str(y))
            if gdp:
                if nf is None and a is not None and l is not None:
                    nf = a - l
                if nf is not None:
                    rec["nfa"] = 100 * nf / gdp
                if a is not None and l is not None:
                    rec["fo"] = 100 * (a + l) / gdp
            k = (c, y)
            if k in ser.index:
                z = ser.loc[k]
                rec["open"] = z.get("NE.TRD.GNFS.ZS", np.nan)
                rec["gov"] = z.get("NE.CON.GOVT.ZS", np.nan)
                x = z.get("NE.EXP.GNFS.ZS", np.nan)
                pp = z.get("TRD.X.PPRB", np.nan)
                rec["prim_x"] = x * pp / 100 if np.isfinite(x) and np.isfinite(pp) else np.nan
                rec["imp"] = z.get("NE.IMP.GNFS.ZS", np.nan)
                rec["infl"] = z.get("FP.CPI.TOTL.ZG", np.nan)
            rows.append(rec)
    df = pd.DataFrame(rows)
    # primary exports share: carry the nearest observed value (Comtrade starts in 1992)
    df["prim_x"] = df.groupby("country")["prim_x"].transform(lambda s: s.ffill().bfill())
    return df


def add_ctot(df, comm):
    """Commodity export price proxy: primary exports (% of GDP, held at its sample mean) x log real commodity price."""
    pc = comm.groupby(comm.index.year).mean()
    df["comm"] = df.year.map(pc)
    m = df.groupby("country")["prim_x"].transform("mean")
    df["ctot"] = m / 100 * df["comm"]
    return df


SPEC_FULL = ["rp", "nfa", "fo", "open", "gov", "ctot"]
SPEC_CORE = ["rp", "open", "gov", "ctot"]
LABEL = {"rp": "Productivity relative to trading partners (log, x100)", "nfa": "Net foreign assets, % of GDP",
         "fo": "Financial integration: foreign assets + liabilities, % of GDP", "open": "Trade integration: trade, % of GDP",
         "gov": "Government consumption, % of GDP", "ctot": "Commodity export prices (proxy)"}


def beer(df, spec):
    """Panel dynamic OLS with economy effects: q = a_i + b'x + sum_{k=-1..1} c_k' dx(t+k) + e."""
    d = df.dropna(subset=["q"] + spec).copy().sort_values(["country", "year"])
    # keep runs of consecutive years
    for v in spec:
        g = d.groupby("country")[v]
        d["d0_" + v] = g.diff()
        d["dl_" + v] = d.groupby("country")["d0_" + v].shift(-1)
        d["dg_" + v] = d.groupby("country")["d0_" + v].shift(1)
    lead = [p + v for v in spec for p in ("d0_", "dl_", "dg_")]
    e = d.dropna(subset=lead).copy()
    econs = sorted(e.country.unique())
    if len(e) < 40 or len(econs) < 3:
        return None
    X = np.column_stack([e[spec].values, e[lead].values] + [(e.country == c).astype(float).values for c in econs])
    y = e.q.values
    b, u = ols(y, X)
    se = dk_se(X, u, e.year.values, 2)
    k = len(spec)
    coef = {v: {"b": r(b[i], 3), "se": r(se[i], 3), "t": r(b[i] / se[i] if se[i] > 0 else None, 2)} for i, v in enumerate(spec)}
    fe = dict(zip(econs, b[-len(econs):]))
    # equilibrium path for every year where the level fundamentals exist (no leads/lags)
    f = df.dropna(subset=spec).copy()
    f = f[f.country.isin(econs)]
    f["qstar"] = f[spec].values @ b[:k] + f.country.map(fe)
    # adjustment: panel error-correction on the misalignment
    m = f[["country", "year", "q", "qstar"]].dropna().sort_values(["country", "year"])
    m["mis"] = m.q - m.qstar
    m["dq"] = m.groupby("country").q.diff()
    m["mis_l"] = m.groupby("country").mis.shift(1)
    m["dqs"] = m.groupby("country").qstar.diff()
    z = m.dropna()
    Xe = np.column_stack([z.mis_l, z.dqs] + [(z.country == c).astype(float).values for c in econs if (z.country == c).any()])
    be, ue = ols(z.dq.values, Xe)
    see = dk_se(Xe, ue, z.year.values, 2)
    alpha = be[0]
    half = np.log(0.5) / np.log(1 + alpha) if -1 < alpha < 0 else None
    return {"coef": coef, "n": int(len(e)), "econs": econs, "years": [int(e.year.min()), int(e.year.max())],
            "r2_within": r(1 - u.var() / (y - e.country.map(e.groupby("country").q.mean()).values).var(), 2),
            "ecm": {"alpha": r(alpha, 3), "se": r(see[0], 3), "half_life": r(half, 1)}, "b": b[:k], "path": f}


def mean_breaks(y, years, max_b=2, min_seg=4):
    """Bai-Perron style breaks in the mean, number chosen by BIC (dynamic programming over segments)."""
    n = len(y)
    if n < 2 * min_seg + 2:
        return []
    cost = np.full((n, n + 1), np.inf)
    for i in range(n):
        for j in range(i + min_seg, n + 1):
            s = y[i:j]
            cost[i, j] = ((s - s.mean()) ** 2).sum()
    best = {0: (cost[0, n], [])}
    if max_b >= 1:
        cands = [(cost[0, j] + cost[j, n], [j]) for j in range(min_seg, n - min_seg + 1)]
        best[1] = min(cands)
    if max_b >= 2:
        cands = [(cost[0, i] + cost[i, j] + cost[j, n], [i, j]) for i in range(min_seg, n) for j in range(i + min_seg, n - min_seg + 1)]
        if cands:
            best[2] = min(cands)
    bic = {m: n * np.log(max(v[0], 1e-9) / n) + (m + 1 + m) * np.log(n) for m, v in best.items()}
    m = min(bic, key=bic.get)
    return [int(years[j]) for j in best[m][1]]


def chow_mean(y, k):
    """F test for a shift in mean at position k, with AR(1) correction of the variance."""
    a, b = y[:k], y[k:]
    if len(a) < 3 or len(b) < 3:
        return None
    rss0 = ((y - y.mean()) ** 2).sum()
    rss1 = ((a - a.mean()) ** 2).sum() + ((b - b.mean()) ** 2).sum()
    n = len(y)
    e = np.concatenate([a - a.mean(), b - b.mean()])
    rho = np.clip(np.corrcoef(e[1:], e[:-1])[0, 1], 0, 0.9) if n > 4 else 0
    F = (rss0 - rss1) / (rss1 / (n - 2)) * (1 - rho) / (1 + rho)
    from math import erf, sqrt
    # p from F(1, n-2) via t approximation
    t = sqrt(max(F, 0))
    p = 2 * (1 - 0.5 * (1 + erf(t / sqrt(2))))
    return r(p, 3)


def equilibrium_shifts(res, df, struct_breaks):
    """Does the equilibrium move when the real exchange rate shifts level? For each economy: date shifts in the mean
    of the real effective rate, then ask how much of each shift the modelled fundamentals account for, whether the
    misalignment itself shifts, and which structural indicators broke within two years."""
    out = {}
    path = res["path"]
    b = dict(zip(res["spec"], res["b"]))
    for c in res["econs"]:
        z = path[path.country == c].dropna(subset=["q", "qstar"]).sort_values("year")
        if len(z) < 12:
            continue
        y, yrs = z.q.values, z.year.values
        brk = mean_breaks(y, yrs)
        items = []
        for by in brk:
            k = int(np.where(yrs == by)[0][0])
            lo, hi = max(0, k - 6), min(len(z), k + 6)
            pre, post = z.iloc[lo:k], z.iloc[k:hi]
            shift = post.q.mean() - pre.q.mean()
            sstar = post.qstar.mean() - pre.qstar.mean()
            contrib = {v: r(b[v] * (post[v].mean() - pre[v].mean()), 1) for v in res["spec"]}
            mis = (z.q - z.qstar).values
            p_mis = chow_mean(mis[lo:hi], k - lo)
            near = sorted({STRUCT[i] for (cc, i, yb) in struct_breaks if cc == c and abs(yb - by) <= 2})
            share = sstar / shift * 100 if abs(shift) > 1e-6 else None
            verdict = ("explained" if share is not None and 50 <= share <= 150 else
                       "partly" if share is not None and 20 <= share < 50 or share is not None and 150 < share <= 250 else "not")
            items.append({"year": by, "shift": r(shift, 1), "eq_shift": r(sstar, 1), "share": r(share, 0),
                          "contrib": contrib, "p_mis": p_mis, "struct": near, "verdict": verdict,
                          "window": [int(pre.year.min()), int(post.year.max())]})
        out[c] = items
    return out


# ---------------------------------------------------------------- 3. pass-through
def lp_iv_erpt(cpi, ex, comm, H=24, nlag=12):
    """Local-projection IV pass-through (as in Jorda; Carriere-Swallow et al. 2021):
       p(t+h) - p(t-1) = PT_h * [x(t+h) - x(t-1)] + controls, instrumented by dx(t), where x = 100 x log of the
       exchange rate in units of local currency per foreign currency (up = depreciation). Controls: 12 lags of dp
       and dx, current and 3 lags of the change in log commodity prices, month dummies."""
    p = 100 * np.log(cpi)
    x = 100 * np.log(ex)
    ix = p.index.intersection(x.index).intersection(comm.index)
    p, x, cm = p[ix], x[ix], 100 * np.log(comm[ix])
    full = pd.period_range(ix.min(), ix.max(), freq="M")
    p, x, cm = p.reindex(full), x.reindex(full), cm.reindex(full)
    dp, dx, dc = p.diff(), x.diff(), cm.diff()
    base = pd.DataFrame({"dx": dx})
    for l in range(1, nlag + 1):
        base[f"dp{l}"] = dp.shift(l)
        base[f"dx{l}"] = dx.shift(l)
    for l in range(0, 4):
        base[f"dc{l}"] = dc.shift(l)
    for m in range(2, 13):
        base[f"m{m}"] = (full.month == m).astype(float)
    out = []
    for h in range(H + 1):
        df = base.copy()
        df["y"] = p.shift(-h) - p.shift(1)
        df["xx"] = x.shift(-h) - x.shift(1)
        df = df.dropna()
        if len(df) < 60:
            out.append(None)
            continue
        W = np.column_stack([np.ones(len(df)), df[[c for c in base.columns if c != "dx"]].values])
        Z = np.column_stack([df.dx.values, W])
        # first stage
        g, v1 = ols(df.xx.values, Z)
        xhat = df.xx.values - v1
        X2 = np.column_stack([xhat, W])
        b, _ = ols(df.y.values, X2)
        u = df.y.values - np.column_stack([df.xx.values, W]) @ b
        se = nw_se(X2, u, h + 1)[0]
        F = (g[0] / nw_se(Z, v1, h + 1)[0]) ** 2
        out.append({"b": r(100 * b[0], 1), "se": r(100 * se, 1), "n": int(len(df)), "F": r(F, 0)})
    return out


def erpt_panel(data, comm, state_fn=None, H=12, nlag=12):
    """Pooled pass-through at horizon H with economy effects; optional 0/1 state interacting with the exchange
    rate (both the instrument and the endogenous regressor). Returns pass-through by state."""
    frames = []
    for c, (cpi, ex) in data.items():
        p = 100 * np.log(cpi)
        x = 100 * np.log(ex)
        ix = p.index.intersection(x.index).intersection(comm.index)
        if len(ix) < 72:
            continue
        full = pd.period_range(ix.min(), ix.max(), freq="M")
        p, x, cm = p.reindex(full), x.reindex(full), (100 * np.log(comm)).reindex(full)
        dp, dx, dc = p.diff(), x.diff(), cm.diff()
        df = pd.DataFrame({"dx": dx, "y": p.shift(-H) - p.shift(1), "xx": x.shift(-H) - x.shift(1)})
        for l in range(1, nlag + 1):
            df[f"dp{l}"] = dp.shift(l)
            df[f"dx{l}"] = dx.shift(l)
        for l in range(0, 4):
            df[f"dc{l}"] = dc.shift(l)
        df["c"] = c
        df["t"] = [q.ordinal for q in full]
        df["s"] = state_fn(c, full, p, x) if state_fn else 0.0
        frames.append(df.dropna())
    if not frames:
        return None
    df = pd.concat(frames)
    econs = sorted(df.c.unique())
    ctr = [k for k in df.columns if k.startswith(("dp", "dx", "dc")) and k != "dx"]
    fe = [(df.c == c).astype(float).values for c in econs]
    s = df.s.values
    if state_fn:
        W = np.column_stack([df[ctr].values, s] + fe)
        Z = np.column_stack([df.dx.values * (1 - s), df.dx.values * s, W])
        endo = np.column_stack([df.xx.values * (1 - s), df.xx.values * s])
    else:
        W = np.column_stack([df[ctr].values] + fe)
        Z = np.column_stack([df.dx.values, W])
        endo = df.xx.values[:, None]
    hats = np.column_stack([endo[:, i] - ols(endo[:, i], Z)[1] for i in range(endo.shape[1])])
    X2 = np.column_stack([hats, W])
    b, _ = ols(df.y.values, X2)
    u = df.y.values - np.column_stack([endo, W]) @ b
    se = dk_se(X2, u, df.t.values, H + 1)
    k = endo.shape[1]
    res = [{"b": r(100 * b[i], 1), "se": r(100 * se[i], 1)} for i in range(k)]
    n1 = int(s.sum()) if state_fn else None
    out = {"n": int(len(df)), "econs": econs}
    if state_fn:
        out.update({"off": res[0], "on": res[1], "n_on": n1})
        out["p_diff"] = None
        d = b[1] - b[0]
        sd = np.sqrt(se[0] ** 2 + se[1] ** 2)
        if sd > 0:
            from math import erf, sqrt
            out["p_diff"] = r(2 * (1 - 0.5 * (1 + erf(abs(d / sd) / sqrt(2)))), 3)
    else:
        out["all"] = res[0]
    return out


def rolling_erpt(cpi, ex, comm, win=120, step=12, H=12):
    p = 100 * np.log(cpi)
    ix = p.index.intersection(ex.index).intersection(comm.index)
    if len(ix) < win:
        return []
    out = []
    start = ix.min()
    end = ix.max()
    s = start
    while s + win - 1 <= end:
        e = s + win - 1
        res = lp_iv_erpt(cpi.loc[s:e + H], ex.loc[s:e + H], comm.loc[s:e + H], H=H)
        last = res[H] if res and len(res) > H else None
        if last:
            out.append({"mid": str(s + win // 2), "from": str(s), "to": str(e), "b": last["b"], "se": last["se"]})
        s = s + step
    return out


# ---------------------------------------------------------------- 4. monetary policy and the Fed
def fed_lp(y, fed, ctrl, H=24, nlag=6, cum=True):
    """y(t+h) - y(t-1) on the change in the Fed funds rate in month t; controls: lags of the Fed change, of dy and
    of each control's change. Newey-West bands."""
    full = y.index
    dfed = fed.reindex(full).diff()
    dy = y.diff()
    base = pd.DataFrame({"s": dfed})
    for l in range(1, nlag + 1):
        base[f"s{l}"] = dfed.shift(l)
        base[f"y{l}"] = dy.shift(l)
        for k, cs in ctrl.items():
            base[f"{k}{l}"] = cs.reindex(full).diff().shift(l)
    out = []
    for h in range(H + 1):
        df = base.copy()
        df["dep"] = y.shift(-h) - y.shift(1)
        df = df.dropna()
        if len(df) < 60:
            out.append(None)
            continue
        X = np.column_stack([df.s.values, np.ones(len(df)), df.drop(columns=["s", "dep"]).values])
        b, u = ols(df.dep.values, X)
        se = nw_se(X, u, h + 1)
        out.append({"b": r(b[0], 2), "se": r(se[0], 2)})
    return out


def fed_panel(series, fed, H=24, nlag=6, state=None):
    """Pooled response with economy effects; Driscoll-Kraay bands. state: dict c -> 0/1 Series (interaction)."""
    out = []
    for h in range(H + 1):
        frames = []
        for c, y in series.items():
            full = y.index
            dfed = fed.reindex(full).diff()
            dy = y.diff()
            df = pd.DataFrame({"s": dfed, "dep": y.shift(-h) - y.shift(1)})
            for l in range(1, nlag + 1):
                df[f"s{l}"] = dfed.shift(l)
                df[f"y{l}"] = dy.shift(l)
            df["c"] = c
            df["t"] = [q.ordinal for q in full]
            df["st"] = state[c].reindex(full).values if state else 0.0
            frames.append(df.dropna())
        df = pd.concat(frames)
        econs = sorted(df.c.unique())
        lags = [k for k in df.columns if k[0] in "sy" and k[1:].isdigit()]
        fe = [(df.c == c).astype(float).values for c in econs]
        if state:
            X = np.column_stack([df.s * (1 - df.st), df.s * df.st, df.st, df[lags].values] + fe)
        else:
            X = np.column_stack([df.s, df[lags].values] + fe)
        b, u = ols(df.dep.values, X)
        se = dk_se(X, u, df.t.values, h + 1)
        if state:
            out.append({"off": {"b": r(b[0], 2), "se": r(se[0], 2)}, "on": {"b": r(b[1], 2), "se": r(se[1], 2)}})
        else:
            out.append({"b": r(b[0], 2), "se": r(se[0], 2)})
    return out


def rolling_beta(own, fed, win=60, step=6):
    """Rolling 5-year slope of the 3-month change in the own policy rate on the 3-month change in the Fed rate."""
    q = pd.DataFrame({"o": own, "f": fed.reindex(own.index)}).dropna()
    q = q[q.index.month % 3 == 0]
    d = q.diff().dropna()
    out = []
    i = 0
    while i + win // 3 <= len(d):
        w = d.iloc[i:i + win // 3]
        if w.f.std() > 0.05:
            X = np.column_stack([w.f, np.ones(len(w))])
            b, u = ols(w.o.values, X)
            se = nw_se(X, u, 2)
            out.append({"mid": str(w.index[len(w) // 2]), "b": r(b[0], 2), "se": r(se[0], 2), "corr": r(np.corrcoef(w.o, w.f)[0, 1], 2)})
        i += step // 3
    return out


# ---------------------------------------------------------------- 5. balance of payments
def bop_tables(bop, iip, weo, usd):
    ann, qtr = {}, {}
    names = {"NETCD_T.CAB": "ca", "NNAFANIL_T.D_F": "fdi", "NNAFANIL_T.P_F": "port", "NNAFANIL_T.O_F": "oth",
             "NNAFANIL_T.F_F7": "deriv", "A_T.R_F": "res", "NETCD_T.EO": "eo",
             "L_NIL_T.D_F": "in_fdi", "L_NIL_T.P_F": "in_port", "L_NIL_T.O_F": "in_oth"}
    for c in SEA:
        gdp = weo.get((c, "NGDPD"), {})
        rows = []
        years = sorted({int(y) for (cc, k, f), v in bop.items() if cc == c and f == "A" for y in v})
        for y in years:
            g = gdp.get(y)
            if not g:
                continue
            rec = {"year": y}
            for k, nm in names.items():
                v = bop.get((c, k, "A"), {}).get(str(y))
                # financial account entries are net acquisition of assets minus liabilities: flip so that
                # + = net inflow of capital (and + reserves = reserves fell, a source of financing)
                if v is not None:
                    rec[nm] = r(100 * v / g * (1 if nm in ("ca", "eo") or nm.startswith("in_") else -1), 2)
            if len(rec) > 1:
                rows.append(rec)
        ann[c] = rows
        # quarterly: gross inflows (4-quarter sums, % of GDP), exchange market pressure
        qs = {}
        for k in ("L_NIL_T.D_F", "L_NIL_T.P_F", "L_NIL_T.O_F", "A_T.R_F", "NETCD_T.CAB"):
            s = bop.get((c, k, "Q"), {})
            qs[k] = pd.Series({qper(p): v for p, v in s.items()}, dtype=float).sort_index()
        if qs["L_NIL_T.P_F"].empty:
            continue
        idx = qs["L_NIL_T.P_F"].index
        port_oth = qs["L_NIL_T.P_F"].reindex(idx).fillna(0) + qs["L_NIL_T.O_F"].reindex(idx).fillna(0)
        gin = port_oth + qs["L_NIL_T.D_F"].reindex(idx).fillna(0)
        g4 = pd.Series({p: gdp.get(p.year) for p in idx}, dtype=float)
        gin4 = 100 * gin.rolling(4).sum() / g4
        po4 = 100 * port_oth.rolling(4).sum() / g4
        # surges and stops (Forbes and Warnock 2012, applied to gross portfolio + other inflows)
        ch = po4 - po4.shift(4)
        mu = ch.rolling(20, min_periods=12).mean().shift(1)
        sd = ch.rolling(20, min_periods=12).std().shift(1)
        zsc = (ch - mu) / sd
        epi = []
        cur = None
        for p, z in zsc.items():
            if np.isnan(z):
                continue
            kind = "stop" if z < -1 else "surge" if z > 1 else None
            if kind and cur and cur["kind"] == kind and (p - qper(cur["to"])).n == 1:
                cur["to"] = str(p)
                cur["peak"] = max(cur["peak"], abs(z))
            else:
                if cur and cur["peak"] >= 2:
                    epi.append(cur)
                cur = {"kind": kind, "from": str(p), "to": str(p), "peak": abs(z)} if kind else None
        if cur and cur["peak"] >= 2:
            epi.append(cur)
        for e in epi:
            e["peak"] = r(e["peak"], 1)
        # exchange market pressure: % depreciation against USD + reserve losses as % of the previous quarter's reserves
        resq = iip.get((c, "A_P.R", "Q"), {})
        rs = pd.Series({qper(p): v for p, v in resq.items()}, dtype=float).sort_index()
        # before quarterly positions start, use the previous year-end annual position
        resa = iip.get((c, "A_P.R", "A"), {})
        if resa:
            qi = pd.period_range(qper(min(qs["A_T.R_F"].index.astype(str)).replace("Q", "-Q")) if len(qs["A_T.R_F"]) else rs.index.min(),
                                 rs.index.max() if len(rs) else pd.Period(date.today(), "Q"), freq="Q")
            fill = pd.Series({q: resa.get(str(q.year if q.quarter == 4 else q.year - 1)) for q in qi}, dtype=float)
            rs = rs.combine_first(fill).sort_index()
        emp = None
        if usd.get(c) is not None and len(rs) > 12:
            u = usd[c]
            uq = u.groupby(u.index.asfreq("Q")).mean()
            dep = 100 * np.log(uq).diff()
            rflow = qs["A_T.R_F"]
            rl = -100 * rflow / rs.shift(1)
            j = dep.index.intersection(rl.dropna().index)
            if len(j) >= 20:
                dd, rr = dep[j], rl[j]
                emp_s = dd / dd.std() + rr / rr.std()
                emp = [{"q": str(p), "dep": r(dd[p], 1), "res": r(rr[p], 1), "emp": r(emp_s[p], 2)} for p in j]
        qtr[c] = {"gross": [{"q": str(p), "all": r(gin4[p], 1), "po": r(po4[p], 1)} for p in idx if np.isfinite(gin4.get(p, np.nan))],
                  "episodes": epi, "emp": emp}
    return ann, qtr


# ---------------------------------------------------------------- main
def main():
    usd, cpi, beerb, pol, weo, iip, bop = fetch()
    fin = pd.read_csv(D("ext_fin.csv"))
    fs = {k: pd.Series({mper(p): v for p, v in zip(g.period, g.value)}).sort_index() for k, g in fin.groupby("series")}
    uscpi = cpi["USA"]
    comm = fs["PALLFNF"] if "PALLFNF" in fs else fs["PNRG"]           # all commodities, US$ index
    if "USA" in pol:
        fed = pol["USA"]
    else:
        fed = fs["FEDPOL"]
    W = weights()
    eer = build_eer(usd, cpi, W)

    # checks against the BIS indices
    check = {}
    for c in BIS5:
        for k, t in (("neer", "N"), ("reer", "R")):
            a = eer.get(c, {}).get(k)
            b = beerb.get((c, t))
            if a is None or b is None:
                continue
            j = a.index.intersection(b.index)
            da, db = np.log(a[j]).diff(12).dropna(), np.log(b[j]).diff(12).dropna()
            jj = da.index.intersection(db.index)
            check.setdefault(c, {})[k] = r(np.corrcoef(da[jj], db[jj])[0, 1], 2)
    print("SEASC vs BIS (corr of 12-month changes):", check)

    # 1. short and long run
    short = {}
    for c in SEA:
        e = eer.get(c, {})
        if "neer" not in e:
            continue
        rec = {"vol": vol_by_period(e["neer"])}
        if "reer" in e:
            hs, sh = horizon_split(e["neer"], e["reer"])
            rec["horizons"], rec["nominal_share"] = hs, sh
            q = 100 * np.log(e["reer"])
            tr = hp(q.values, 129600)
            rec["trend_decade"] = {}
            ts = pd.Series(tr, index=q.index)
            for a0, a1 in ((1995, 2004), (2005, 2014), (2015, 2025)):
                w = ts[(ts.index.year >= a0) & (ts.index.year <= a1)]
                if len(w) >= 96:
                    rec["trend_decade"][f"{a0}-{a1 % 100:02d}"] = r((w.iloc[-1] - w.iloc[0]) / (len(w) / 12), 2)
            cyc = q - ts
            rec["cycle_sd"] = r(cyc.std(), 1)
        short[c] = rec
    eps = episodes(usd, eer)
    crash = crashes(usd)

    # 2. equilibrium
    ser = load_series()
    df = build_annual(eer, weo, iip, W, ser)
    real_comm = (np.log(comm) - np.log(uscpi.reindex(comm.index))).dropna() * 100
    df = add_ctot(df, real_comm)
    sb = pd.read_csv(D("breaks.csv"))
    sb = sb[(sb.test == "Bai-Perron") & (sb.indicator.isin(STRUCT))]
    struct_breaks = [(a, b, int(c)) for a, b, c in zip(sb.country, sb.indicator, sb.break_year)]
    eq = {}
    for name, spec in (("full", SPEC_FULL), ("core", SPEC_CORE)):
        res = beer(df, spec)
        if res is None:
            continue
        res["spec"] = spec
        shifts = equilibrium_shifts(res, df, struct_breaks)
        path = res.pop("path")
        res.pop("b")
        res["shifts"] = shifts
        res["paths"] = {c: [{"y": int(y), "q": r(a, 1), "qs": r(b, 1)} for y, a, b in zip(g.year, g.q, g.qstar)]
                        for c, g in path.groupby("country")}
        # change in the equilibrium between early and late periods, by fundamental
        dec = {}
        bvec = {v: res["coef"][v]["b"] for v in spec}
        for c, g in path.groupby("country"):
            g = g.dropna(subset=["qstar"])
            if len(g) < 10:
                continue
            a, z = g.head(5), g.tail(5)
            dec[c] = {"from": [int(a.year.min()), int(a.year.max())], "to": [int(z.year.min()), int(z.year.max())],
                      "q": r(z.q.mean() - a.q.mean(), 1), "qs": r(z.qstar.mean() - a.qstar.mean(), 1),
                      "by": {v: r(bvec[v] * (z[v].mean() - a[v].mean()), 1) for v in spec}}
        res["decomp"] = dec
        eq[name] = res
        print(f"BEER {name}: n={res['n']} econs={res['econs']} coef={ {k: v['b'] for k, v in res['coef'].items()} }")
    # misalignment latest, from the full spec where an economy is in it, else core
    latest = {}
    for c in SEA:
        for name in ("full", "core"):
            p = eq.get(name, {}).get("paths", {}).get(c)
            if p:
                z = [x for x in p if x["q"] is not None and x["qs"] is not None]
                if z:
                    latest[c] = {"spec": name, "year": z[-1]["y"], "mis": r(z[-1]["q"] - z[-1]["qs"], 1)}
                break

    # 3. pass-through (exchange rate in local currency per foreign currency, up = depreciation)
    pt = {}
    data_neer, data_usd = {}, {}
    for c in SEA:
        if c not in cpi or "neer" not in eer.get(c, {}):
            continue
        n_inv = 1 / eer[c]["neer"]
        data_neer[c] = (cpi[c], n_inv)
        if usd.get(c) is not None and c != "BRN":
            data_usd[c] = (cpi[c], usd[c])
        rec = {"neer": lp_iv_erpt(cpi[c], n_inv, comm)}
        if c in data_usd:
            rec["usd"] = lp_iv_erpt(cpi[c], usd[c], comm)
        rec["rolling"] = rolling_erpt(cpi[c], n_inv, comm)
        f0 = pd.Period("1999-01", "M")
        if cpi[c].dropna().index[0] < f0:
            rec["since2000"] = {"neer": lp_iv_erpt(cpi[c].loc[f0:], n_inv.loc[f0:], comm.loc[f0:], H=24)}
            if c in data_usd:
                rec["since2000"]["usd"] = lp_iv_erpt(cpi[c].loc[f0:], usd[c].loc[f0:], comm.loc[f0:], H=24)
        rec["cpi_from"] = str(cpi[c].dropna().index[0])
        pt[c] = rec
        print("PT", c, rec["neer"][12], rec.get("usd", [None] * 13)[12])

    def st_infl(c, full, p, x):
        inf = (p - p.shift(12)).shift(1)
        return (inf > 5).astype(float).values

    def st_it(c, full, p, x):
        s = IT_START.get(c)
        return np.array([1.0 if s and q >= pd.Period(s, "M") else 0.0 for q in full])

    def st_large(c, full, p, x):
        ch = (x - x.shift(12)).shift(1)
        return (ch.abs() > 10).astype(float).values

    def st_post(c, full, p, x):
        return np.array([1.0 if q.year >= 2010 else 0.0 for q in full])

    imp_med = df.groupby("country").imp.mean().median()

    def st_imp(c, full, p, x):
        m = df[df.country == c].set_index("year").imp
        return np.array([1.0 if m.get(q.year, np.nan) > imp_med else 0.0 for q in full])

    def st_dep(c, full, p, x):
        return ((x - x.shift(1)) > 0).astype(float).values

    panel = {"all_neer": erpt_panel(data_neer, comm), "all_usd": erpt_panel(data_usd, comm)}
    states = {}
    for k, fn, lab_on, lab_off in (("infl", st_infl, "Inflation above 5% in the past year", "Inflation 5% or below"),
                                   ("it", st_it, "Inflation targeting in place", "No inflation targeting"),
                                   ("large", st_large, "After a move of more than 10% in a year", "Smaller moves"),
                                   ("post", st_post, "2010 onwards", "Before 2010"),
                                   ("imp", st_imp, "Imports above the regional median share of GDP", "Imports below the median"),
                                   ("dep", st_dep, "Depreciation months", "Appreciation months")):
        res = erpt_panel(data_neer, comm, fn)
        if res:
            res["label_on"], res["label_off"] = lab_on, lab_off
            states[k] = res
    # horse race: dollar against the trade-weighted rate (dominant currency pricing)
    race = None
    try:
        frames = []
        for c in data_usd:
            if c not in data_neer:
                continue
            p = 100 * np.log(cpi[c])
            xu = 100 * np.log(usd[c])
            xn = 100 * np.log(1 / eer[c]["neer"])
            ix = p.index.intersection(xu.index).intersection(xn.index).intersection(comm.index)
            if len(ix) < 72:
                continue
            full = pd.period_range(ix.min(), ix.max(), freq="M")
            p, xu, xn, cm = p.reindex(full), xu.reindex(full), xn.reindex(full), (100 * np.log(comm)).reindex(full)
            f = pd.DataFrame({"y": p.shift(-12) - p.shift(1), "du": xu.diff(), "dn": xn.diff()})
            for l in range(1, 13):
                f[f"dp{l}"] = p.diff().shift(l)
                f[f"du{l}"] = xu.diff().shift(l)
                f[f"dn{l}"] = xn.diff().shift(l)
            for l in range(4):
                f[f"dc{l}"] = cm.diff().shift(l)
            f["c"] = c
            f["t"] = [q.ordinal for q in full]
            frames.append(f.dropna())
        f = pd.concat(frames)
        econs = sorted(f.c.unique())
        ctr = [k for k in f.columns if k[:2] in ("dp", "du", "dn", "dc") and k not in ("du", "dn")]
        X = np.column_stack([f.du, f.dn, f[ctr].values] + [(f.c == c).astype(float).values for c in econs])
        b, u = ols(f.y.values, X)
        se = dk_se(X, u, f.t.values, 13)
        race = {"usd": {"b": r(100 * b[0], 1), "se": r(100 * se[0], 1)}, "neer": {"b": r(100 * b[1], 1), "se": r(100 * se[1], 1)},
                "n": int(len(f)), "econs": econs}
    except Exception as exc:
        print("horse race failed:", exc)

    # 4. monetary policy and the Fed
    mp = {"rates": {}, "lp": {}, "beta": {}}
    idx = pd.period_range("1995-01", fed.index.max(), freq="M")
    fedm = fed.reindex(idx).ffill()
    mp["rates"]["USA"] = [[str(p), r(v, 2)] for p, v in fed.items() if p.year >= 1995]
    for c in POL4:
        if c in pol:
            s = pol[c]
            mp["rates"][c] = [[str(p), r(v, 2)] for p, v in s.items() if p.year >= 1995]
            mp["beta"][c] = rolling_beta(s.reindex(idx).ffill().dropna(), fedm)
    # panel responses to a 1-point rise in the Fed funds rate, from 2000 (after the Asian crisis)
    from_ = pd.Period("2000-01", "M")
    polser = {c: pol[c].reindex(idx).ffill().loc[max(from_, pol[c].index.min()):].dropna() for c in POL4 if c in pol}
    usdser = {c: (100 * np.log(usd[c])).loc[from_:].dropna() for c in SEA if usd.get(c) is not None and c not in ("BRN", "TLS")}
    cpiser = {c: (100 * np.log(cpi[c])).loc[from_:].dropna() for c in SEA if c in cpi and c != "TLS"}
    mp["lp"]["fed"] = fed_lp(fedm.loc[from_:], fedm, {})
    mp["lp"]["policy"] = fed_panel(polser, fedm)
    mp["lp"]["usd"] = fed_panel(usdser, fedm)
    mp["lp"]["cpi"] = fed_panel(cpiser, fedm)
    mp["lp"]["policy_by"] = {c: fed_lp(s, fedm, {}) for c, s in polser.items()}
    mp["lp"]["usd_by"] = {c: fed_lp(s, fedm, {}) for c, s in usdser.items()}
    # does financial integration change the exchange rate response? state = gross external position above median
    fo = df.dropna(subset=["fo"])
    med = fo.fo.median()
    st = {}
    for c in usdser:
        m = fo[fo.country == c].set_index("year").fo
        st[c] = pd.Series([1.0 if m.get(q.year, np.nan) > med else 0.0 for q in usdser[c].index], index=usdser[c].index)
    try:
        mp["lp"]["usd_by_fo"] = fed_panel(usdser, fedm, state=st)
    except Exception as exc:
        print("state LP failed:", exc)
    mp["fo_median"] = r(med, 0)
    # Singapore: exchange rate is the policy tool; show S$NEER response
    if "neer" in eer.get("SGP", {}):
        sg = (100 * np.log(eer["SGP"]["neer"])).loc[from_:]
        mp["lp"]["sgp_neer"] = fed_lp(sg, fedm, {})

    # 5. balance of payments
    bann, bq = bop_tables(bop, iip, weo, usd)

    # monthly output file
    rows = []
    for c in SEA:
        def add(k, s, d=3):
            if s is None:
                return
            for p, v in s.items():
                if p.year >= 1990 and np.isfinite(v):
                    rows.append([c, k, str(p), round(float(v), d)])
        add("usd", usd.get(c), 4)
        add("neer", eer.get(c, {}).get("neer"))
        add("reer", eer.get(c, {}).get("reer"))
        add("bis_neer", beerb.get((c, "N")))
        add("bis_reer", beerb.get((c, "R")))
        add("cpi", cpi.get(c))
        add("policy", pol.get(c))
        if "reer" in eer.get(c, {}):
            q = 100 * np.log(eer[c]["reer"])
            add("reer_trend", pd.Series(100 * np.exp((hp(q.values, 129600) - q.values) / 100) * eer[c]["reer"].values / 100, index=q.index))
    rows.sort()
    with open(D("fx_monthly.csv"), "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["country", "series", "period", "value"])
        w.writerows(rows)

    out = {"generated": date.today().isoformat(),
           "sources": {"xru": "BIS bilateral exchange rates (WS_XRU), monthly averages",
                       "cpi": "BIS consumer prices (WS_LONG_CPI); IMF Consumer Price Index (IMF.STA:CPI) for BRN KHM LAO MMR TLS VNM",
                       "eer": "BIS effective exchange rates (WS_EER), broad basket",
                       "pol": "BIS central bank policy rates (WS_CBPOL)",
                       "weo": "IMF World Economic Outlook (real GDP per head at PPP, GDP in US$)",
                       "iip": "IMF International Investment Position (IMF.STA:IIP)",
                       "bop": "IMF Balance of Payments (IMF.STA:BOP)",
                       "trade": "UN Comtrade partner shares (data/trade_bilateral.csv) for trade weights",
                       "comm": "IMF Primary Commodity Prices (all commodities index)"},
           "partners": PARTNERS, "regimes": {c: [{"from": a, "to": b, "label": l, "kind": k} for a, b, l, k in v] for c, v in REGIMES.items()},
           "it_start": IT_START, "episodes": [{"id": a, "label": b, "start": s} for a, b, s in EPISODES],
           "check_bis": check, "short": short, "episode_moves": eps, "crashes": crash,
           "equilibrium": eq, "labels": LABEL, "misalignment": latest,
           "passthrough": {"by": pt, "panel": panel, "states": states, "race": race},
           "policy": mp, "bop": {"annual": bann, "quarterly": bq}}

    def clean(o):
        if isinstance(o, dict):
            return {str(k): clean(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [clean(v) for v in o]
        if isinstance(o, (np.floating, float)):
            return None if not np.isfinite(o) else float(o)
        if isinstance(o, np.integer):
            return int(o)
        if isinstance(o, np.bool_):
            return bool(o)
        return o
    with open(D("fx.json"), "w") as f:
        json.dump(clean(out), f, separators=(",", ":"))
    print("wrote fx.json", os.path.getsize(D("fx.json")) // 1024, "KB")


if __name__ == "__main__":
    main()
