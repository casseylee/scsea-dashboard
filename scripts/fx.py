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
    for r in imf(f"IMF.RES,WEO/{keys}.NGDPRPPPPC+NGDPD+GGXCNL_NGDP+GGXWDG_NGDP.A?startPeriod=1980"):
        c = {v: k for k, v in wcode.items()}.get(r["COUNTRY"], r["COUNTRY"])
        weo.setdefault((c, r["INDICATOR"]), {})[int(r["TIME_PERIOD"][:4])] = float(r["OBS_VALUE"])

    # IIP: annual assets, liabilities, net; quarterly reserves
    iip = {}
    for r in imf(f"IMF.STA,IIP/{'+'.join(SEA)}.A_P+L_P+NETAL_P.IIP+NIIP+R+P_F3_S13_MV.USD.A+Q?startPeriod=1980"):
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


# ---------------------------------------------------------------- 6. domestic risk premium
def elections():
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        from policy_horizons import ELECTIONS
        return ELECTIONS
    except Exception as exc:
        print("elections calendar not loaded:", exc)
        return {}


RISK_LABEL = {"fisc": "Government budget balance, % of GDP", "debt": "Government debt, % of GDP",
              "infl": "Inflation above trading partners', points", "gov": "Governance (average of five WGI scores)",
              "elec": "Election year (or the year before a national election)", "resm": "Reserves, months of imports",
              "fbond": "Government bonds held by non-residents, % of GDP"}
RISK_SPEC = ["fisc", "debt", "infl", "gov", "elec", "resm"]
VDEM_URL = "https://raw.githubusercontent.com/vdeminstitute/vdemdata/master/data/vdem.RData"   # V-Dem's own R package
VDEM_VARS = {"v2x_rule": "Rule of law (V-Dem, 0-1)", "v2x_jucon": "Judicial constraints on the executive (V-Dem, 0-1)",
             "v2x_horacc": "Horizontal accountability (V-Dem, z-score)", "v2x_libdem": "Liberal democracy (V-Dem, 0-1)",
             "v2x_execorr": "Executive corruption (V-Dem, 0-1, higher = more corrupt)"}


def fetch_vdem():
    """V-Dem country-year data (CC BY-SA 4.0) for the 10 economies V-Dem covers; cached in data/vdem_sea.csv."""
    cache = D("vdem_sea.csv")
    try:
        import pyreadr, tempfile
        raw = urllib.request.urlopen(urllib.request.Request(VDEM_URL, headers={"User-Agent": UA}), timeout=300).read()
        with tempfile.NamedTemporaryFile(suffix=".RData", delete=False) as f:
            f.write(raw)
            fn = f.name
        df = list(pyreadr.read_r(fn).values())[0]
        os.unlink(fn)
        df = df[df.country_text_id.isin(SEA) & (df.year >= 1980)][["country_text_id", "year"] + list(VDEM_VARS)]
        df = df.rename(columns={"country_text_id": "country"})
        df["year"] = df.year.astype(int)
        df.round(4).to_csv(cache, index=False, lineterminator="\n")
        print("V-Dem:", len(df), "rows to", int(df.year.max()))
    except Exception as exc:
        print("V-Dem fetch failed, using cache:", exc)
    return pd.read_csv(cache) if os.path.exists(cache) else pd.DataFrame(columns=["country", "year"] + list(VDEM_VARS))


def risk_annual(df, eqres, weo, iip, ser, eer, cpi, ELEC, vdem):
    """Two-step: misalignment from the equilibrium model regressed on domestic risk-premium drivers with economy
    effects. Positive coefficients mean a stronger currency than fundamentals predict."""
    path = eqres["paths"]
    rows = []
    for c, P in path.items():
        for p in P:
            if p["q"] is None or p["qs"] is None:
                continue
            y = p["y"]
            rec = {"country": c, "year": y, "mis": p["q"] - p["qs"]}
            rec["fisc"] = weo.get((c, "GGXCNL_NGDP"), {}).get(y, np.nan)
            rec["debt"] = weo.get((c, "GGXWDG_NGDP"), {}).get(y, np.nan)
            if c in cpi and "pstar" in eer.get(c, {}):
                lc = 100 * np.log(cpi[c])
                ps = eer[c]["pstar"]
                a = lc[lc.index.year == y].mean() - lc[lc.index.year == y - 1].mean()
                b = ps[ps.index.year == y].mean() - ps[ps.index.year == y - 1].mean()
                rec["infl"] = a - b
            k = (c, y)
            if k in ser.index:
                z = ser.loc[k]
                w = [z.get(i, np.nan) for i in ("WGI.GE", "WGI.RL", "WGI.RQ", "WGI.CC", "WGI.PV")]
                w = [v for v in w if np.isfinite(v)]
                rec["gov"] = np.mean(w) if len(w) >= 4 else np.nan
                rec["resm"] = z.get("FI.RES.TOTL.MO", np.nan)
            ey = {e[0] for e in ELEC.get(c, []) if e[3]}
            rec["elec"] = 1.0 if (y in ey or (y + 1) in ey) else 0.0
            gdp = weo.get((c, "NGDPD"), {}).get(y)
            fb = iip.get((c, "L_P.P_F3_S13_MV", "A"), {}).get(str(y))
            rec["fbond"] = 100 * fb / gdp if gdp and fb is not None else np.nan
            rows.append(rec)
    R = pd.DataFrame(rows)
    # governance and reserves: carry the last value forward one or two years (published with a lag)
    for v in ("gov", "resm"):
        R[v] = R.groupby("country")[v].transform(lambda s: s.ffill(limit=2))
    out = {}
    for name, spec in (("main", RISK_SPEC), ("bonds", RISK_SPEC + ["fbond"])):
        d = R.dropna(subset=["mis"] + spec)
        econs = sorted(d.country.unique())
        if len(d) < 40:
            continue
        X = np.column_stack([d[spec].values] + [(d.country == c).astype(float).values for c in econs])
        b, u = ols(d.mis.values, X)
        se = dk_se(X, u, d.year.values, 2)
        dm = d.mis - d.groupby("country").mis.transform("mean")
        r2 = 1 - (u ** 2).sum() / (dm ** 2).sum()
        k = len(spec)
        coef = {v: {"b": r(b[i], 3), "se": r(se[i], 3), "t": r(b[i] / se[i] if se[i] > 0 else None, 2)} for i, v in enumerate(spec)}
        fe = dict(zip(econs, b[k:]))
        # risk-premium component of misalignment: drivers against each economy's own average
        comp = {}
        for c, g in d.groupby("country"):
            mu = g[spec].mean()
            comp[c] = [{"y": int(y), "mis": r(m, 1), "risk": r(sum(b[i] * (row[v] - mu[v]) for i, v in enumerate(spec)), 1),
                        "by": {v: r(b[i] * (row[v] - mu[v]), 1) for i, v in enumerate(spec)}}
                       for y, m, (_, row) in zip(g.year, g.mis, g.iterrows())]
        out[name] = {"spec": spec, "coef": coef, "n": int(len(d)), "econs": econs, "r2_within": r(r2, 2),
                     "years": [int(d.year.min()), int(d.year.max())], "paths": comp}
        print(f"risk {name}: n={len(d)} r2={r2:.2f}", {v: coef[v]["b"] for v in spec}, {v: coef[v]["t"] for v in spec})
    # which governance dimension? swap the average for each WGI score in turn (main specification)
    dims = {}
    vd = vdem.set_index(["country", "year"]) if len(vdem) else None
    for i, lab in list(VDEM_VARS.items()) + [("WGI.GE", "Government effectiveness"), ("WGI.RL", "Rule of law"), ("WGI.RQ", "Regulatory quality"),
                   ("WGI.CC", "Control of corruption"), ("WGI.PV", "Political stability"), ("WGI.VA", "Voice and accountability"),
                   ("CPI.SCORE", "Corruption Perceptions Index (Transparency International, 0-100, /10)")]:
        R2 = R.copy()
        if i.startswith("v2x"):
            if vd is None:
                continue
            R2["g1"] = [vd.loc[(c, y), i] if (c, y) in vd.index else np.nan for c, y in zip(R2.country, R2.year)]
        else:
            R2["g1"] = [ser.loc[(c, y)].get(i, np.nan) if (c, y) in ser.index else np.nan for c, y in zip(R2.country, R2.year)]
        if i == "CPI.SCORE":
            R2["g1"] = R2["g1"] / 10            # comparable to a WGI-sized unit
        R2["g1"] = R2.groupby("country")["g1"].transform(lambda s: s.ffill(limit=2))
        spec = [v if v != "gov" else "g1" for v in RISK_SPEC]
        d = R2.dropna(subset=["mis"] + spec)
        if len(d) < 40:
            continue
        econs = sorted(d.country.unique())
        X = np.column_stack([d[spec].values] + [(d.country == c).astype(float).values for c in econs])
        bb, uu = ols(d.mis.values, X)
        ss = dk_se(X, uu, d.year.values, 2)
        j = spec.index("g1")
        dims[i] = {"label": lab, "src": "V-Dem" if i.startswith("v2x") else "TI" if i == "CPI.SCORE" else "WGI", "b": r(bb[j], 2), "se": r(ss[j], 2), "t": r(bb[j] / ss[j] if ss[j] > 0 else None, 2), "n": int(len(d))}
    out["wgi_dims"] = dims
    latest = {}
    for c, g in R.groupby("country"):
        z = g.sort_values("year").iloc[-1]
        latest[c] = {v: r(z[v], 2) for v in RISK_SPEC + ["fbond"]}
        latest[c]["year"] = int(z.year)
    return out, latest


def risk_monthly(usd, fs, ELEC, start="2005-01", fit_end="2025-12", from_="2025-12"):
    """Global, regional and domestic parts of monthly currency moves against the US dollar.
    Step 1 (global): d100 log(USD price) on the change in the broad dollar (BIS NEER), the US 10-year yield and log
    crude oil, estimated per economy over 2005-2025. Step 2 (regional): the residual on the average residual of the
    other ASEAN market currencies. What is left is the economy's own (domestic) part. Contributions are cumulated
    from a chosen month."""
    mk = [c for c in SEA if usd.get(c) is not None and c not in ("BRN", "MMR")]
    idx = pd.period_range(start, max(usd[c].index.max() for c in mk), freq="M")
    dx = pd.DataFrame({c: 100 * np.log(usd[c].reindex(idx)).diff() for c in mk})
    g = pd.DataFrame({"dollar": 100 * np.log(fs["USDNEER"].reindex(idx)).diff(),
                      "ust10": fs["UST10"].reindex(idx).diff(),
                      "oil": 100 * np.log(fs["POILAPSP"].reindex(idx)).diff()}, index=idx)
    fit = (idx <= pd.Period(fit_end, "M"))
    res1, coefs, parts = {}, {}, {}
    for c in mk:
        d = pd.concat([dx[c].rename("y"), g], axis=1)
        ok = d.notna().all(axis=1) & fit
        if ok.sum() < 60:
            continue
        X = np.column_stack([np.ones(ok.sum()), d.loc[ok, ["dollar", "ust10", "oil"]].values])
        b, u = ols(d.loc[ok, "y"].values, X)
        se = nw_se(X, u, 3)
        coefs[c] = {k: {"b": r(b[i + 1], 3), "se": r(se[i + 1], 3)} for i, k in enumerate(["dollar", "ust10", "oil"])}
        coefs[c]["r2"] = r(1 - u.var() / d.loc[ok, "y"].var(), 2)
        okall = d[["dollar", "ust10", "oil"]].notna().all(axis=1) & d.y.notna()
        pr = pd.DataFrame({k: b[i + 1] * d[k] for i, k in enumerate(["dollar", "ust10", "oil"])})
        res1[c] = (d.y - b[0] - pr.sum(axis=1)).where(okall)
        parts[c] = pr.where(okall)
    R1 = pd.DataFrame(res1)
    out = {"coef": coefs, "from": from_, "series": {}, "since": {}}
    for c in R1.columns:
        others = [k for k in R1.columns if k != c and k != "TLS"]
        reg = R1[others].mean(axis=1)
        d = pd.concat([R1[c].rename("e"), reg.rename("reg")], axis=1)
        ok = d.notna().all(axis=1) & fit
        X = np.column_stack([np.ones(ok.sum()), d.loc[ok, "reg"].values])
        b, u = ols(d.loc[ok, "e"].values, X)
        coefs[c]["regional"] = {"b": r(b[1], 3), "se": r(nw_se(X, u, 3)[1], 3)}
        own = d.e - b[1] * d.reg
        P = parts[c].copy()
        P["regional"] = b[1] * d.reg
        P["domestic"] = own                         # includes the small constant
        P["total"] = dx[c]
        # cumulative from from_ and monthly series for the chart
        f0 = pd.Period(from_, "M")
        Z = P.loc[P.index > f0].dropna()
        out["since"][c] = {k: r(Z[k].sum(), 1) for k in ["dollar", "ust10", "oil", "regional", "domestic", "total"]}
        out["since"][c]["to"] = str(Z.index.max()) if len(Z) else None
        cz = P.dropna().loc[pd.Period("2010-01", "M"):]
        out["series"][c] = [[str(p), r(v, 2)] for p, v in cz.domestic.cumsum().items()]
    # elections: domestic part around national elections (event study, months -6..+6)
    ev = []
    for c in R1.columns:
        if c not in out["series"]:
            continue
        own = pd.Series({pd.Period(p, "M"): v for p, v in out["series"][c]}).diff()
        for (y, m, kind, comp) in ELEC.get(c, []):
            if not comp:
                continue
            t0 = pd.Period(f"{y}-{m:02d}", "M")
            w = [own.get(t0 + k, np.nan) for k in range(-6, 7)]
            if sum(np.isfinite(w)) == 13:
                ev.append(w)
    if len(ev) >= 8:
        A = np.array(ev)
        cum = np.cumsum(A, axis=1) - A[:, :1].cumsum(axis=1) * 0  # cumulative from month -6
        mu = cum.mean(0)
        sd = cum.std(0, ddof=1) / np.sqrt(len(cum))
        out["elections"] = {"n": len(ev), "path": [{"k": k - 6, "b": r(mu[k], 2), "se": r(sd[k], 2)} for k in range(13)]}
    return out


# ---------------------------------------------------------------- 7. governance, policy credibility and horizon
def gov_policy(ser, vdem, data_neer, comm, pol, usd, fedm, from_):
    """Does weaker governance change how policy works? State = governance below the economy's own 1996-2025 average
    (WGI average of five scores, previous year), so the comparison is within economies over time."""
    gv = {}
    for c in SEA:
        vals = {}
        for y in range(1996, date.today().year + 1):
            if (c, y) in ser.index:
                z = ser.loc[(c, y)]
                w = [z.get(i, np.nan) for i in ("WGI.GE", "WGI.RL", "WGI.RQ", "WGI.CC", "WGI.PV")]
                w = [v for v in w if np.isfinite(v)]
                if len(w) >= 4:
                    vals[y] = float(np.mean(w))
        if vals:
            s_ = pd.Series(vals).reindex(range(1996, date.today().year + 1)).ffill()
            gv[c] = s_
    def weak(c, full):
        g = gv.get(c)
        if g is None:
            return np.zeros(len(full))
        mu = g.mean()
        return np.array([1.0 if (q.year - 1) in g.index and g[q.year - 1] < mu else 0.0 for q in full])
    out = {"note": "weak = governance below the economy's own average since 1996 (previous year)"}
    # pass-through
    pt = erpt_panel({c: v for c, v in data_neer.items() if c in gv}, comm, lambda c, full, p, x: weak(c, full))
    if pt:
        out["passthrough"] = pt
    # Fed following and the dollar rate
    polser = {c: pol[c].reindex(fedm.index).ffill().loc[max(from_, pol[c].index.min()):].dropna() for c in POL4 if c in pol}
    st = {c: pd.Series(weak(c, s_.index), index=s_.index) for c, s_ in polser.items()}
    out["fed_policy"] = fed_panel(polser, fedm, H=12, state=st)
    usdser = {c: (100 * np.log(usd[c])).loc[from_:].dropna() for c in SEA if usd.get(c) is not None and c not in ("BRN", "TLS") and c in gv}
    st2 = {c: pd.Series(weak(c, s_.index), index=s_.index) for c, s_ in usdser.items()}
    out["fed_usd"] = fed_panel(usdser, fedm, H=12, state=st2)
    # own policy rate moves and the currency: d log USD price h months after a 1-point own hike, controls for the Fed
    res = []
    for h in range(13):
        frames = []
        for c, p_ in polser.items():
            if usd.get(c) is None:
                continue
            x = (100 * np.log(usd[c])).reindex(p_.index)
            dpol, dx = p_.diff(), x.diff()
            f = pd.DataFrame({"s": dpol, "dep": x.shift(-h) - x.shift(1), "fed": fedm.reindex(p_.index).diff()})
            for l in range(1, 7):
                f[f"s{l}"] = dpol.shift(l)
                f[f"x{l}"] = dx.shift(l)
            f["st"] = weak(c, p_.index)
            f["c"] = c
            f["t"] = [q.ordinal for q in p_.index]
            frames.append(f.dropna())
        f = pd.concat(frames)
        econs = sorted(f.c.unique())
        lags = [k for k in f.columns if k[0] in "sx" and k[1:].isdigit()]
        X = np.column_stack([f.s * (1 - f.st), f.s * f.st, f.st, f.fed, f[lags].values] + [(f.c == c).astype(float).values for c in econs])
        b, u = ols(f.dep.values, X)
        se = dk_se(X, u, f.t.values, h + 1)
        res.append({"off": {"b": r(b[0], 2), "se": r(se[0], 2)}, "on": {"b": r(b[1], 2), "se": r(se[1], 2)}})
    out["own_hike_usd"] = res
    # fiscal horizon: log(long-term spending / transfers) on governance, economy effects
    try:
        ph = pd.read_csv(D("policy_horizons_panel.csv"))
        ph = ph[ph.ratio > 0]
        ph["lr"] = np.log(ph.ratio)
        rows = []
        vd = vdem.set_index(["country", "year"]) if len(vdem) else None
        for _, z in ph.iterrows():
            g = gv.get(z.country)
            gval = g.get(int(z.year) - 1, np.nan) if g is not None else np.nan
            rows.append({"c": z.country, "y": int(z.year), "lr": z.lr, "gov": gval,
                         "rule": vd.loc[(z.country, int(z.year) - 1), "v2x_rule"] if vd is not None and (z.country, int(z.year) - 1) in vd.index else np.nan})
        P = pd.DataFrame(rows)
        hz = {}
        for v, lab in (("gov", "Governance (WGI average)"), ("rule", "Rule of law (V-Dem)")):
            d = P.dropna(subset=["lr", v])
            econs = sorted(d.c.unique())
            if len(d) < 40:
                continue
            X = np.column_stack([d[v].values] + [(d.c == c).astype(float).values for c in econs])
            b, u = ols(d.lr.values, X)
            se = dk_se(X, u, d.y.values, 2)
            sd_within = (d[v] - d.groupby("c")[v].transform("mean")).std()
            hz[v] = {"label": lab, "b": r(b[0], 3), "se": r(se[0], 3), "t": r(b[0] / se[0] if se[0] > 0 else None, 2), "n": int(len(d)),
                     "per_sd": r(100 * (np.exp(b[0] * sd_within) - 1), 1)}
        out["horizon"] = hz
    except Exception as exc:
        print("horizon regression failed:", exc)
    gva = gov_series(ser)   # actual years only (no carry-forward to the current year)
    out["gov_latest"] = {c: {"y": int(g.index[-1]), "y0": int(g.index[0]), "v": r(g.iloc[-1], 2), "mean": r(g.mean(), 2)} for c, g in gva.items() if len(g)}
    return out


# ---------------------------------------------------------------- 7. political structure, governance and the policy gap
# Political-structure events, AI-assisted draft compiled from public sources; check before citing.
# kind: coup | open (democratic opening or first turnover) | irregular (change of government outside elections)
POL_EVENTS = [
    ("KHM", 1997, 7, "coup", "Hun Sen ousts co-premier Ranariddh in armed clashes"),
    ("IDN", 1998, 5, "open", "Suharto resigns; democratic transition begins"),
    ("PHL", 2001, 1, "irregular", "EDSA II: Estrada removed after street protests and a court ruling"),
    ("TLS", 2002, 5, "open", "Independence; first constitutional government"),
    ("THA", 2006, 9, "coup", "Military coup removes the Thaksin government"),
    ("MMR", 2011, 3, "open", "Quasi-civilian government under the 2008 constitution"),
    ("THA", 2014, 5, "coup", "Military coup; junta rule until 2019"),
    ("MMR", 2016, 3, "open", "First NLD-led elected government"),
    ("MYS", 2018, 5, "open", "First change of ruling coalition since independence"),
    ("THA", 2019, 7, "open", "Return to an elected (military-backed) government"),
    ("MYS", 2020, 2, "irregular", "Sheraton Move: government falls through defections"),
    ("MMR", 2021, 2, "coup", "Military coup removes the elected government"),
    ("KHM", 2023, 8, "irregular", "Hun Manet succeeds his father as prime minister"),
    ("THA", 2024, 8, "irregular", "Constitutional Court removes Prime Minister Srettha"),
    ("THA", 2025, 8, "irregular", "Constitutional Court removes Prime Minister Paetongtarn"),
]
POL_KIND = {"coup": "Coups", "open": "Democratic openings and turnovers", "irregular": "Other changes outside elections",
            "elec": "Competitive national elections"}


def gov_series(ser, interp=True):
    """WGI average of five scores (GE RL RQ CC PV) by economy-year; gaps in 1997-2001 interpolated."""
    gv = {}
    for c in SEA:
        vals = {}
        for y in range(1996, date.today().year + 1):
            if (c, y) in ser.index:
                z = ser.loc[(c, y)]
                w = [z.get(i, np.nan) for i in ("WGI.GE", "WGI.RL", "WGI.RQ", "WGI.CC", "WGI.PV")]
                w = [v for v in w if np.isfinite(v)]
                if len(w) >= 4:
                    vals[y] = float(np.mean(w))
        if vals:
            s_ = pd.Series(vals).sort_index()
            gv[c] = s_.reindex(range(s_.index.min(), s_.index.max() + 1)).interpolate() if interp else s_
    return gv


def event_lp(panel, events, H=4, fe_year=True):
    """Local projections y(t+h) - y(t-1) on event dummies (onset year), economy (and year) effects,
    one lag of the outcome change, Driscoll-Kraay SEs. panel: {c: Series by year}. events: {kind: set((c, y))}."""
    kinds = [k for k in events if events[k]]
    out = {k: [] for k in kinds}
    for h in range(H + 1):
        rows = []
        for c, s_ in panel.items():
            for y in s_.index:
                if y - 1 in s_.index and y + h in s_.index and y - 2 in s_.index:
                    rec = {"c": c, "y": y, "dep": s_[y + h] - s_[y - 1], "lag": s_[y - 1] - s_[y - 2]}
                    for k in kinds:
                        rec[k] = 1.0 if (c, y) in events[k] else 0.0
                    rows.append(rec)
        f = pd.DataFrame(rows)
        if f.empty:
            continue
        econs, yrs = sorted(f.c.unique()), sorted(f.y.unique())
        cols = [f[k].values for k in kinds] + [f.lag.values] + [(f.c == c).astype(float).values for c in econs]
        if fe_year:
            cols += [(f.y == y).astype(float).values for y in yrs[1:]]
        X = np.column_stack(cols)
        b, u = ols(f.dep.values, X)
        se = dk_se(X, u, f.y.values, h + 1)
        for i, k in enumerate(kinds):
            out[k].append({"h": h, "b": r(b[i], 3), "se": r(se[i], 3), "n_ev": int(f[k].sum())})
    return out


def policy_gap(ser, vdem):
    """Gap between what Growth diagnostics says binds and what the budget does: spending on the lever(s) that match
    the leading constraint, measured each year against economies at the same income (z, rolling three years, same
    curve as Policy horizons). The 2015 diagnosis is applied to 2006-2015, the latest one to 2016 on. Then the gap
    is regressed on governance in the previous year with economy effects."""
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import policy_horizons as ph
    try:
        P = ph.world_panel()
    except Exception as exc:
        print("policy gap: world panel failed:", exc)
        return None
    al = json.load(open(D("policy_horizons.json")))["alignment"]
    names = al.get("branch_names", {})
    lever_of = {k: [x for x, _ in v if x in ("edu", "rd", "pubinv")] for k, v in ph.LEVERS.items()}
    Z = {}
    for key in ("edu", "rd", "pubinv"):
        for y in range(2006, 2026):
            g = ph.income_gap(P, key, y, span=3, back=3)
            for c in SEA:
                if c in g and g[c][2] is not None:
                    Z[(c, key, y)] = g[c][2]
    gv = gov_series(ser)
    vd = vdem.set_index(["country", "year"]) if len(vdem) else None
    rows, table = [], {}
    for c, e in al["economies"].items():
        then_b, now_b = e.get("first_then"), e.get("first")
        table[c] = {"then": then_b, "now": now_b, "then_name": names.get(then_b, then_b), "now_name": names.get(now_b, now_b),
                    "then_levers": lever_of.get(then_b, []), "now_levers": lever_of.get(now_b, [])}
        for y in range(2006, 2026):
            b = then_b if y <= 2015 else now_b
            zs = [Z[(c, k, y)] for k in lever_of.get(b, []) if (c, k, y) in Z]
            if not zs:
                continue
            g = gv.get(c)
            rows.append({"c": c, "y": y, "gap": -float(np.mean(zs)), "branch": b,
                         "gov": g.get(y - 1, np.nan) if g is not None else np.nan,
                         "rule": vd.loc[(c, y - 1), "v2x_rule"] if vd is not None and (c, y - 1) in vd.index else np.nan})
    f = pd.DataFrame(rows)
    res = {}
    for v, lab in (("gov", "Governance (WGI average)"), ("rule", "Rule of law (V-Dem)")):
        d = f.dropna(subset=["gap", v])
        if len(d) < 30 or d.c.nunique() < 4:
            continue
        econs = sorted(d.c.unique())
        X = np.column_stack([d[v].values] + [(d.c == c).astype(float).values for c in econs])
        b, u = ols(d.gap.values, X)
        se = dk_se(X, u, d.y.values, 2)
        sdw = (d[v] - d.groupby("c")[v].transform("mean")).std()
        res[v] = {"label": lab, "b": r(b[0], 3), "se": r(se[0], 3), "t": r(b[0] / se[0] if se[0] > 0 else None, 2),
                  "n": int(len(d)), "econ": econs, "per_sd": r(b[0] * sdw, 2)}
        rob = {}
        for tag in ("year", "trend") + tuple("drop_" + c for c in econs):
            dd = d[d.c != tag[5:]] if tag.startswith("drop_") else d
            ec = sorted(dd.c.unique())
            cols = [dd[v].values] + [(dd.c == c).astype(float).values for c in ec]
            if tag == "year":
                cols += [(dd.y == y).astype(float).values for y in sorted(dd.y.unique())[1:]]
            if tag == "trend":
                cols += [((dd.c == c) * (dd.y - 2015)).astype(float).values for c in ec]
            Xr = np.column_stack(cols)
            br_, ur = ols(dd.gap.values, Xr)
            sr = dk_se(Xr, ur, dd.y.values, 2)
            rob[tag] = {"b": r(br_[0], 3), "t": r(br_[0] / sr[0] if sr[0] > 0 else None, 2), "n": int(len(dd))}
        res[v]["robust"] = rob
    # governance change on the constraint itself where appropriability (contracts, property rights) binds now
    app = {}
    for c, e in al["economies"].items():
        g = gv.get(c)
        if g is None:
            continue
        y1 = int(g.index.max())
        rl = {y: ser.loc[(c, y)].get("WGI.RL", np.nan) for y in (2015, y1) if (c, y) in ser.index}
        app[c] = {"now": e.get("first"), "gov15": r(g.get(2015, np.nan), 2), "gov_last": r(g.iloc[-1], 2), "y_last": y1,
                  "rl15": r(rl.get(2015, np.nan), 2), "rl_last": r(rl.get(y1, np.nan), 2),
                  "vr15": r(vd.loc[(c, 2015), "v2x_rule"], 3) if vd is not None and (c, 2015) in vd.index else None,
                  "vr_last": r(vd.loc[(c, 2025), "v2x_rule"], 3) if vd is not None and (c, 2025) in vd.index else None}
    series = {c: [[int(z.y), r(z.gap, 2), z.branch] for z in g.itertuples()] for c, g in f.groupby("c")}
    print("policy gap:", {k: (v["b"], v["t"], v["n"]) for k, v in res.items()})
    return {"reg": res, "table": table, "series": series, "app": app, "branch_names": names}


def political_events(ser, vdem, ELEC):
    """Do political-structure events move governance? Event LPs on WGI average and V-Dem indices."""
    ev = {k: set() for k in ("coup", "open", "irregular", "elec")}
    for c, y, m, k, _ in POL_EVENTS:
        ev[k].add((c, y))
    for c, l in ELEC.items():
        for (y, m, k, cp) in l:
            if cp:
                ev["elec"].add((c, y))
    gv = gov_series(ser)
    out = {"events": [{"c": c, "y": y, "m": m, "kind": k, "what": w} for c, y, m, k, w in POL_EVENTS],
           "kinds": POL_KIND, "lp": {}}
    out["lp"]["wgi"] = {"label": "Governance (WGI average)", "irf": event_lp(gv, ev)}
    if len(vdem):
        for v, lab in (("v2x_rule", "Rule of law (V-Dem)"), ("v2x_libdem", "Liberal democracy (V-Dem)"),
                       ("v2x_execorr", "Executive corruption (V-Dem)")):
            pan = {c: g.set_index("year")[v].dropna() for c, g in vdem[vdem.year >= 1990].groupby("country")}
            out["lp"][v] = {"label": lab, "irf": event_lp(pan, ev)}
    for k, v in out["lp"].items():
        print("events ->", k, {kk: (vv[-1]["b"], vv[-1]["se"], vv[-1]["n_ev"]) for kk, vv in v["irf"].items() if vv})
    return out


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

    # 6. domestic risk premium
    ELEC = elections()
    vdem = fetch_vdem()
    riskA, riskL = {}, {}
    for name in ("full", "core"):
        if name in eq:
            ra, rl = risk_annual(df, eq[name], weo, iip, ser, eer, cpi, ELEC, vdem)
            riskA[name] = ra
            riskL.update({k: v for k, v in rl.items() if k not in riskL})
    riskM = risk_monthly(usd, fs, ELEC)
    govpol = gov_policy(ser, vdem, data_neer, comm, pol, usd, fedm, from_)
    pgap = policy_gap(ser, vdem)
    polev = political_events(ser, vdem, ELEC)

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
           "policy": mp, "bop": {"annual": bann, "quarterly": bq},
           "risk": {"annual": riskA, "latest": riskL, "labels": RISK_LABEL, "monthly": riskM,
                    "govpol": govpol, "gap": pgap, "polev": polev, "vdem": {c: {v: [[int(y), r(x, 3)] for y, x in zip(g.year, g[v]) if y >= 2010 and np.isfinite(x)] for v in VDEM_VARS}
                             for c, g in vdem.groupby("country")}, "vdem_labels": VDEM_VARS,
                    "elections": {c: [{"year": y, "month": m, "kind": k} for (y, m, k, cp) in v if cp] for c, v in ELEC.items()}}}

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
