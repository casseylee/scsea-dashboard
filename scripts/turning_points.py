"""Speed of change, growth turning points and how external shocks interact with internal conditions.

Writes data/turning_points.json (read by the "Speed and turning points" panel on the
Structural breaks tab) and data/tp_external.csv (cached world inputs).

Four parts, all re-computed after every data refresh:
  1. speed     - for every indicator: pace (years the typical annual change takes to cover
                 one cross-country standard deviation) and persistence (variance of 5-year
                 changes / 5 x variance of 1-year changes). Tiered slow / medium / fast.
                 Also computed for each economy on the same yardstick (speed_country: how fast
                 each economy moves relative to the region, overall and by group).
  2. turning   - growth turning points: years when average real GDP growth over the next
                 7 years differs from the previous 7 by 2 points or more (largest shift
                 within +-4 years; upward ones must reach 3.5% growth).
  3. interact  - "same shock, different damage": panel regressions of the change in growth
                 (next 2 years, and years 2-7 after) on an external shock, an internal state
                 (lagged one year), their interaction and economy fixed effects; errors
                 clustered by year. Each row carries robustness checks (drop each economy,
                 drop each global crisis) and an automatic verdict.
  4. exposure  - latest internal state of each economy on the channels that matter.
  5. stress    - what a severe external shock would cost each economy in average growth over
                 the next 5 and 10 years, given its current exposure on the channels whose
                 interaction "holds", plus the historical odds of a sharp slowdown. Used by
                 the Economic potential tab to put a shock range under the baseline.

External shocks (scaled to 1 SD, positive = bad):
  real      = fall in world growth below its previous 5-year mean (IMF WEO, www.imf.org
              datamapper) + fall in real commodity prices (World Bank Pink Sheet, energy and
              non-energy average) weighted by the economy's primary-export share.
  financial = 2-year rise in the US policy rate + 2-year dollar appreciation (data/ext_fin.csv), 1992+.

Exploratory statistics on about ten economies: associations, not causal estimates.
"""
import csv, json, math, re, urllib.request, warnings
from datetime import date
from io import BytesIO

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

warnings.filterwarnings("ignore")
D = "data/"
UAS = ["Python-urllib/3.12", "Mozilla/5.0 (compatible; SEASC-dashboard-data-pipeline/1.0; +https://seasc.org)"]
EXCL_TP = {"TLS"}            # oil dominates GDP
EXCL_REG = {"TLS", "MMR"}    # + Myanmar GDP data quality
CRISES = [1998, 2009, 2020]


def get(url, timeout=60):
    """Some hosts refuse custom user agents and others refuse the default one, so try both."""
    err = None
    for ua in UAS:
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": ua}), timeout=timeout).read()
        except Exception as e:
            err = e
    raise err


# ---------------------------------------------------------------- external inputs
def fetch_external():
    """World growth (WEO) and real commodity price indices (Pink Sheet); cached in tp_external.csv."""
    try:
        old = pd.read_csv(D + "tp_external.csv").set_index("year")
    except FileNotFoundError:
        old = pd.DataFrame()
    new = {}
    try:
        v = json.loads(get("https://www.imf.org/external/datamapper/api/v1/NGDP_RPCH/WEOWORLD"))["values"]["NGDP_RPCH"]["WEOWORLD"]
        new["world_growth"] = pd.Series({int(y): float(x) for y, x in v.items() if x is not None and int(y) <= date.today().year - 1})
    except Exception as e:
        print("WEO fetch failed:", e)
    try:
        page = get("https://www.worldbank.org/en/research/commodity-markets").decode("utf-8", "ignore")
        url = re.search(r'https://thedocs\.worldbank\.org/[^"\']*CMO-Historical-Data-Annual\.xlsx', page).group(0)
        x = pd.read_excel(BytesIO(get(url, 120)), "Annual Indices (Real)", header=None)
        x = x[pd.to_numeric(x[0], errors="coerce").notna()]
        new["energy"] = pd.Series(pd.to_numeric(x[2], errors="coerce").values, index=x[0].astype(int))
        new["nonenergy"] = pd.Series(pd.to_numeric(x[3], errors="coerce").values, index=x[0].astype(int))
    except Exception as e:
        print("Pink Sheet fetch failed:", e)
    out = old.copy()
    for k, s in new.items():
        s = s.dropna()
        if len(s) > 20:
            out = out.reindex(out.index.union(s.index))
            out[k] = s
    out.index.name = "year"
    out.sort_index().round(4).to_csv(D + "tp_external.csv")
    return out.sort_index()


# ---------------------------------------------------------------- data
def load_panel():
    s = pd.concat([pd.read_csv(D + "series.csv"), pd.read_csv(D + "wpp_series.csv")])
    s = s.drop_duplicates(["country", "indicator", "year"])
    ga = pd.read_csv(D + "growth_accounting.csv")
    for c, name in [("tfp", "GA.TFP"), ("capital", "GA.CAPITAL")]:
        g = ga[["country", "year", c]].rename(columns={c: "value"}); g["indicator"] = name
        s = pd.concat([s, g])
    return s.dropna(subset=["value"])


# ---------------------------------------------------------------- 1. speed
LOG_SPEED = {"NY.GDP.PCAP.PP.KD", "SL.GDP.PCAP.EM.KD", "EN.GHG.CO2.PC.CE.AR5", "SCT.PAT.PM"}
SKIP_SPEED = {"SP.POP.TOTL", "IP.PAT.RESD", "IP.PAT.NRES", "IP.JRN.ARTC.SC", "CLM.NDGAIN.EXP"}
EXTRA = {"GA.TFP": ("TFP growth (growth accounting)", "Internal", "Growth accounting"),
         "GA.CAPITAL": ("Capital contribution to growth", "Internal", "Growth accounting")}


def tier(pace, pers):
    if pace >= 25 or (pace >= 12 and pers >= 2): return "slow"
    if pace < 8 or (pace < 12 and pers < 0.6): return "fast"
    return "medium"


def speed_one(x):
    """x: annual series indexed by year. Returns (median |1-yr change|, variance ratio) or None."""
    x = x.sort_index(); x = x.reindex(range(x.index.min(), x.index.max() + 1))
    a = x.diff().dropna(); b = (x - x.shift(5)).dropna()
    if len(a) < 10 or len(b) < 5 or a.var() == 0: return None
    return a.abs().median(), b.var() / (5 * a.var())


def speed(s, cat, ext, fin):
    out = []
    for ind, g in s.groupby("indicator"):
        if ind in SKIP_SPEED: continue
        meta = cat.get(ind)
        if meta: name, layer, sub = meta["name"], meta["module"], meta["submodule"]
        elif ind in EXTRA: name, layer, sub = EXTRA[ind]
        else: continue
        if ind in LOG_SPEED:   # levels that grow proportionally: measure speed in logs, or rich economies dominate the spread
            g = g[g.value > 0].assign(value=lambda d: np.log(d.value) * 100)
        spread = g.groupby("year").value.std().median()
        d1, vr, by = [], [], {}
        for c, x in g.groupby("country"):
            r = speed_one(x.set_index("year").value)
            if r:
                d1.append(r[0]); vr.append(r[1])
                if r[0] > 0:   # same yardstick (the regional spread), so economies are comparable
                    pc = spread / r[0]; by[c] = [round(min(pc, 999), 1), round(r[1], 2), tier(pc, r[1])]
        if len(d1) < 5 or not spread or np.median(d1) == 0: continue
        pace, pers = spread / np.median(d1), float(np.median(vr))
        out.append(dict(id=ind, name=name, layer=layer, sub=sub, pace=round(pace, 1), persist=round(pers, 2),
                        tier=tier(pace, pers), n=len(d1), by=by))
    # world environment: no cross-section, so pace uses the spread over time
    world = [("world_growth", "World GDP growth", ext.get("world_growth")),
             ("energy", "Energy prices (real)", np.log(ext["energy"]) * 100 if "energy" in ext else None),
             ("nonenergy", "Non-energy commodity prices (real)", np.log(ext["nonenergy"]) * 100 if "nonenergy" in ext else None),
             ("FEDPOL", "US policy rate", fin.get("FEDPOL")),
             ("USDNEER", "US dollar (nominal effective)", np.log(fin["USDNEER"]) * 100 if "USDNEER" in fin else None)]
    for k, name, x in world:
        if x is None: continue
        x = x.dropna(); r = speed_one(x)
        if not r: continue
        pace = x.std() / r[0]
        out.append(dict(id="W." + k, name=name, layer="External", sub="World environment", pace=round(pace, 1),
                        persist=round(r[1], 2), tier=tier(pace, r[1]), n=1, world=True))
    return sorted(out, key=lambda r: -r["pace"])


SPEED_GROUP = [("Demography", ("Demographic",)), ("Governance", ("governance",)), ("Economic structure", ("Industry structure", "Expenditure structure", "Firm dynamics")),
               ("Macro and finance", ("Macro-fiscal", "External buffers", "Financial system")), ("Technology and innovation", ("Technology", "innovation")),
               ("Trade and investment links", ("Trade", "Investment")), ("Climate", ("Climate",))]
STALLED = 100   # years per regional SD: the indicator has all but stopped moving (finished transition, floor or ceiling)


def speed_by_country(sp):
    """How fast each economy moves relative to the region: median ratio of its pace to the regional pace, overall and by group.
    Ratio below 1 = faster than the region. Stalled indicators are left out of the ratios and listed separately."""
    out = {}
    for c in sorted({c for r in sp for c in r.get("by", {})}):
        rel = []
        for r in sp:
            v = r.get("by", {}).get(c)
            if not v or r.get("world"): continue
            grp = next((gname for gname, keys in SPEED_GROUP if any(k in r["sub"] for k in keys)), "Other")
            rel.append(dict(id=r["id"], grp=grp, lr=math.log10(v[0] / r["pace"]), own=v[0], reg=r["pace"], stalled=v[0] >= STALLED, diff=v[2] != r["tier"]))
        live = [x for x in rel if not x["stalled"]]
        if len(live) < 10: continue
        groups = {}
        for gname, _ in SPEED_GROUP:
            a = [x["lr"] for x in live if x["grp"] == gname]
            if len(a) >= 3: groups[gname] = round(10 ** float(np.median(a)), 2)
        srt = sorted(live, key=lambda x: x["lr"])
        out[c] = dict(overall=round(10 ** float(np.median([x["lr"] for x in live])), 2), groups=groups,
                      faster=[[x["id"], x["own"], x["reg"]] for x in srt[:3] if x["lr"] < -0.15],
                      slower=[[x["id"], x["own"], x["reg"]] for x in srt[::-1][:3] if x["lr"] > 0.15],
                      stalled=[x["id"] for x in rel if x["stalled"]], tier_diff=sum(x["diff"] for x in rel), n=len(rel))
    return out


# ---------------------------------------------------------------- 2. turning points
def turning_points(W):
    g = W["NY.GDP.MKTP.KD.ZG"].unstack(0)
    rows = []
    for c in g.columns:
        if c in EXCL_TP: continue
        x = g[c].dropna(); d = {}
        for t in x.index:
            pre, post = x.loc[t - 7:t - 1], x.loc[t:t + 6]
            if len(pre) == 7 and len(post) == 7: d[t] = (post.mean() - pre.mean(), pre.mean(), post.mean())
        D_ = pd.Series({t: v[0] for t, v in d.items()})
        for t, v in D_.items():
            win = D_.loc[t - 4:t + 4]
            typ = "down" if v <= -2 and v == win.min() else "up" if v >= 2 and v == win.max() and d[t][2] >= 3.5 else None
            if typ: rows.append(dict(country=c, year=int(t), type=typ, shift=round(d[t][0], 1), pre=round(d[t][1], 1), post=round(d[t][2], 1)))
    return rows


# ---------------------------------------------------------------- features
def features(W, ext, fin):
    W = W.reset_index().sort_values(["country", "year"])
    W = W[~W.country.isin(EXCL_TP)]
    grp = lambda col: W.groupby("country")[col]
    F = pd.DataFrame({"country": W.country, "year": W.year, "g": W["NY.GDP.MKTP.KD.ZG"]})
    F["gdebt"] = W.get("IMF.GGXWDG_NGDP")
    F["demog_weak"] = -(W["WPP.POP.1564.ZS"] - grp("WPP.POP.1564.ZS").shift(5))
    F["wa_share"] = W["WPP.POP.1564.ZS"]
    F["tfp_weak"] = -grp("GA.TFP").transform(lambda x: x.rolling(10, min_periods=7).mean())
    F["gov_weak"] = -W[["WGI.GE", "WGI.RQ", "WGI.RL"]].mean(axis=1, skipna=False)
    F["extdebt"] = W["DT.DOD.DECT.GN.ZS"]
    F["credit_boom"] = W["FS.AST.PRVT.GD.ZS"] - grp("FS.AST.PRVT.GD.ZS").shift(3)
    F["stdebt_res"] = W["DT.DOD.DSTC.IR.ZS"]
    F["ca_deficit"] = -W["BN.CAB.XOKA.GD.ZS"]
    F["reserves_low"] = -W["FI.RES.TOTL.MO"]
    F["inflation"] = W["FP.CPI.TOTL.ZG"].clip(upper=50)
    prim = grp("TRD.X.PPRB").transform(lambda x: x.bfill().ffill()).fillna(40)
    wg = ext["world_growth"]
    F["world_shock"] = -(F.year.map(wg) - F.year.map(wg.rolling(5).mean().shift(1)))
    dl = np.log(ext[["energy", "nonenergy"]]).diff() * 100
    F["comm_shock"] = -(F.year.map(dl.energy) + F.year.map(dl.nonenergy)) / 2 * prim / 100
    real = F.world_shock.fillna(0) + F.comm_shock.fillna(0)
    real[F.world_shock.isna() & F.comm_shock.isna()] = np.nan
    F["real"] = (real - real.mean()) / real.std()
    fs = fin["FEDPOL"] - fin["FEDPOL"].shift(2); fs = (fs - fs.mean()) / fs.std()
    nr = np.log(fin["USDNEER"]).diff(2) * 100; nr = (nr - nr.mean()) / nr.std()
    f = F.year.map(fs.add(nr, fill_value=0) / 2).where(F.year >= 1992)
    F["financial"] = (f - f.mean()) / f.std()
    g = F.groupby("country").g
    F["pre"] = g.transform(lambda x: x.shift(1).rolling(5, min_periods=4).mean())
    F["short"] = g.transform(lambda x: (x + x.shift(-1)) / 2) - F.pre
    F["long"] = g.transform(lambda x: pd.concat([x.shift(-k) for k in range(2, 8)], axis=1).mean(axis=1, skipna=False)) - F.pre
    for m in STATES:
        z = F.groupby("country")[m].shift(1)
        F[m + "_z"] = (z - z.mean()) / z.std()
        F[m + "_mean"], F[m + "_sd"] = z.mean(), z.std()
    return F


STATES = ["gdebt", "demog_weak", "tfp_weak", "gov_weak", "extdebt", "credit_boom", "stdebt_res", "ca_deficit", "reserves_low", "inflation"]
STATE_LABEL = {"gdebt": "public debt", "demog_weak": "shrinking working-age share", "tfp_weak": "weak TFP growth (10-yr)",
               "gov_weak": "weak governance", "extdebt": "external debt", "credit_boom": "credit boom (3-yr rise in credit/GDP)",
               "stdebt_res": "short-term external debt / reserves", "ca_deficit": "current account deficit",
               "reserves_low": "low reserves", "inflation": "inflation"}
STATE_SPEED = {"gdebt": "medium", "demog_weak": "slow", "tfp_weak": "fast", "gov_weak": "medium", "extdebt": "medium",
               "credit_boom": "medium", "stdebt_res": "medium", "ca_deficit": "fast", "reserves_low": "fast", "inflation": "fast"}


# ---------------------------------------------------------------- 3. interactions
def fit(d, shock, m, out):
    d = d.dropna(subset=[out, shock, m + "_z"])
    if len(d) < 60 or d.year.nunique() < 10: return None
    r = smf.ols(f"{out} ~ {shock} * {m}_z + C(country)", d).fit(cov_type="cluster", cov_kwds={"groups": d.year})
    k = f"{shock}:{m}_z"
    return dict(b=r.params[k], t=r.tvalues[k], n=len(d), shock_b=r.params[shock], state_b=r.params[m + "_z"], state_t=r.tvalues[m + "_z"])


def verdict(b, t, loo, drops):
    """b is the interaction coefficient on growth: negative = a weaker state deepens the loss."""
    if abs(t) < 2: return "not significant", ""
    lo = [x for x in loo if x is not None]
    flip = [c for c, x in zip(LOO_C, loo) if x is not None and (x * b <= 0 or abs(x) < 0.25 * abs(b))]
    if flip: return "fragile", f"rests on {', '.join(flip)}"
    weak = [y for y, x in drops.items() if x is None or x * b <= 0 or abs(x) < 0.4 * abs(b)]
    if weak: return "one episode", f"mostly the {'/'.join(str(y) for y in weak)} crisis"
    if b > 0: return "reverse", "a weaker state goes with less damage; not explained yet"
    return "holds", ""


LOO_C = []


def interactions(F):
    global LOO_C
    R = F[~F.country.isin(EXCL_REG)]
    LOO_C = sorted(R.country.unique())
    rows = []
    for shock in ["financial", "real"]:
        for m in STATES:
            for out in ["short", "long"]:
                r = fit(R, shock, m, out)
                if not r: continue
                loo = [(fit(R[R.country != c], shock, m, out) or {}).get("b") for c in LOO_C]
                drops = {y: (fit(R[~R.year.between(y - 1, y + 1)], shock, m, out) or {}).get("b") for y in CRISES}
                v, why = verdict(r["b"], r["t"], loo, drops)
                lv = [x for x in loo if x is not None]
                rows.append(dict(shock=shock, state=m, label=STATE_LABEL[m], speed=STATE_SPEED[m], horizon=out, n=r["n"],
                                 extra_loss=round(-r["b"], 2), t=round(-r["t"], 1),
                                 loo=[round(-max(lv), 2), round(-min(lv), 2)],
                                 drop_crisis={str(y): (round(-x, 2) if x is not None else None) for y, x in drops.items()},
                                 verdict=v, why=why))
    # direct effects of fast vulnerabilities, whatever the external weather
    direct = []
    for m in ["credit_boom", "stdebt_res", "ca_deficit", "reserves_low"]:
        for out in ["short", "long"]:
            d = R.dropna(subset=[out, m + "_z"])
            if len(d) < 60: continue
            r = smf.ols(f"{out} ~ {m}_z + C(country)", d).fit(cov_type="cluster", cov_kwds={"groups": d.year})
            direct.append(dict(state=m, label=STATE_LABEL[m], horizon=out, n=len(d), effect=round(r.params[m + "_z"], 2), t=round(r.tvalues[m + "_z"], 1)))
    return rows, direct


# ---------------------------------------------------------------- precursors (before turning points)
def precursors(F, tp):
    cols = ["gdebt", "demog_weak", "tfp_weak", "gov_weak", "extdebt", "credit_boom", "stdebt_res", "ca_deficit", "reserves_low", "inflation"]
    X = F.set_index(["country", "year"]).sort_index()[cols]
    Z = X.groupby(level=0).transform(lambda x: (x - x.mean()) / x.std())
    rng = np.random.default_rng(0); out = []
    for typ in ["down", "up"]:
        e = [r for r in tp if r["type"] == typ and r["country"] in Z.index.get_level_values(0)]
        for c in cols:
            vals = [Z.loc[r["country"], c].loc[r["year"] - 3:r["year"] - 1].mean() for r in e]
            vals = [v for v in vals if v == v]
            if len(vals) < 6: continue
            obs = float(np.mean(vals)); sims = []
            for _ in range(400):
                v = []
                for r in e:
                    z = Z.loc[r["country"], c].dropna()
                    if len(z) < 6: continue
                    y = rng.choice(z.index[3:]); v.append(z.loc[y - 3:y - 1].mean())
                sims.append(np.nanmean(v))
            p = float((np.abs(sims) >= abs(obs)).mean())
            out.append(dict(type=typ, state=c, label=STATE_LABEL[c], n=len(vals), mean_z=round(obs, 2), p=round(p, 3)))
    return out


# ---------------------------------------------------------------- 4. exposure + timeline bands
def latest(F, col):
    x = F.dropna(subset=[col]).sort_values("year").groupby("country").last()
    return {c: (round(float(r[col]), 1), int(r.year)) for c, r in x.iterrows()}


def exposure(F, rows):
    out = {}
    L = {k: latest(F, k) for k in ["gdebt", "demog_weak", "stdebt_res", "extdebt", "credit_boom", "reserves_low"]}
    # standardise with the regression sample's pooled mean and SD
    # Singapore is left out of the public-debt scaling: its gross debt is matched by government assets
    base = lambda k: F[~F.country.isin(EXCL_REG | ({"SGP"} if k == "gdebt" else set()))][k].dropna()
    mu = {k: base(k).mean() for k in L}; sd = {k: base(k).std() for k in L}
    holds = {(r["shock"], r["state"]) for r in rows if r["verdict"] in ("holds", "one episode")}
    for c in sorted(F.country.unique()):
        e = {k: L[k].get(c) for k in L}
        z = {k: (e[k][0] - mu[k]) / sd[k] if e[k] else None for k in L}
        out[c] = dict(values={k: list(v) if v else None for k, v in e.items()}, z={k: (round(v, 2) if v is not None else None) for k, v in z.items()},
                      holds=sorted(f"{s}|{m}" for s, m in holds))
    return out


def bands(F):
    out = {}
    for c, g in F.groupby("country"):
        g = g.sort_values("year")
        out[c] = {k: [[int(y), round(float(v), 2)] for y, v in zip(g.year, g[k]) if v == v]
                  for k in ["g", "wa_share", "gdebt", "credit_boom", "stdebt_res", "real", "financial"]}
    return out


# ---------------------------------------------------------------- 5. stress (Economic potential tab)
STRESS_PCT = 95      # shock size: the 95th percentile of the pooled shock series (about 1 year in 20)
Z_CAP = (-2.0, 3.0)  # cap on exposure z-scores, so one extreme value cannot dominate
MAX_AGE = 5          # exposure values older than this many years are treated as average (z = 0)


def stress(F, rows, direct, expo, tp, W):
    """Growth lost after a severe shock in year 1 of the projection window.

    For each shock (real, financial) and horizon (short = years 1-2, long = years 3-8), one
    panel regression with all the states whose interaction with that shock "holds" at that
    horizon (none: the shock alone):
        out ~ shock + shock x z_1 + ... + z_1 + ... + C(country), errors clustered by year
    (missing z set to 0, the regional average). Loss for an economy = -size x (b_shock +
    sum b_k z_k), floored at 0. A current credit boom adds its direct long-horizon drag.
    The worse of the two shocks is the stress case. Averages over 5 years use 2 short + 3
    long years; over 10 years 2 short + 6 long + 2 unaffected years."""
    R = F[~F.country.isin(EXCL_REG)].copy()
    ch = {f"{sh}|{h}": sorted({r["state"] for r in rows if r["shock"] == sh and r["horizon"] == h and r["verdict"] == "holds"})
          for sh in ["real", "financial"] for h in ["short", "long"]}
    size = {sh: round(float(np.nanpercentile(F[sh].dropna(), STRESS_PCT)), 2) for sh in ["real", "financial"]}
    coef = {}
    for sh in size:
        for h in ["short", "long"]:
            states = ch[f"{sh}|{h}"]
            d = R.dropna(subset=[h, sh]).copy()
            for m in states:
                d[m + "_z"] = d[m + "_z"].fillna(0)
            rhs = " + ".join([sh] + [f"{sh}:{m}_z + {m}_z" for m in states]) + " + C(country)"
            r = smf.ols(f"{h} ~ {rhs}", d).fit(cov_type="cluster", cov_kwds={"groups": d.year})
            coef[f"{sh}|{h}"] = dict(n=int(len(d)), b_shock=round(float(r.params[sh]), 3), t_shock=round(float(r.tvalues[sh]), 1),
                                    b={m: round(float(r.params[f"{sh}:{m}_z"]), 3) for m in states},
                                    t={m: round(float(r.tvalues[f"{sh}:{m}_z"]), 1) for m in states})
    boom = next((x for x in direct if x["state"] == "credit_boom" and x["horizon"] == "long"), None)
    boom_b = boom["effect"] if boom and boom["t"] <= -2 else 0.0
    last_year = int(F.year.max())
    # historical odds of a sharp slowdown (a down turning point), per economy-year at risk
    g = W["NY.GDP.MKTP.KD.ZG"].unstack(0)
    years = {c: max(0, int(g[c].notna().sum()) - 13) for c in g.columns if c not in EXCL_TP}
    downs = {c: [r["year"] for r in tp if r["country"] == c and r["type"] == "down"] for c in years}
    tot_y, tot_d = sum(years.values()), sum(len(v) for v in downs.values())
    rate = tot_d / tot_y if tot_y else 0
    odds = dict(n_down=tot_d, years_at_risk=tot_y, rate=round(rate, 4), p5=round(1 - (1 - rate) ** 5, 2), p10=round(1 - (1 - rate) ** 10, 2),
                by_country={c: dict(n_down=len(downs[c]), years=years[c], last=max(downs[c]) if downs[c] else None) for c in years})
    out = {}
    for c, e in expo.items():
        z = {}
        for k, v in e["z"].items():
            val = e["values"].get(k)
            ok = v is not None and val and last_year - val[1] <= MAX_AGE and not (c == "SGP" and k == "gdebt")
            z[k] = min(Z_CAP[1], max(Z_CAP[0], v)) if ok else 0.0
        res = {}
        for sh in size:
            L = {}
            for h in ["short", "long"]:
                cf = coef[f"{sh}|{h}"]
                L[h] = max(0.0, -size[sh] * (cf["b_shock"] + sum(b * z.get(m, 0.0) for m, b in cf["b"].items())))
                L[h + "_avg"] = max(0.0, -size[sh] * cf["b_shock"])   # same shock at average exposure
            res[sh] = {k: round(v, 2) for k, v in L.items()}
        drag = round(max(0.0, -boom_b * max(0.0, z.get("credit_boom", 0.0))), 2)
        w5 = {sh: (2 * res[sh]["short"] + 3 * (res[sh]["long"] + drag)) / 5 for sh in res}
        w10 = {sh: (2 * res[sh]["short"] + 6 * (res[sh]["long"] + drag)) / 10 for sh in res}
        worst = max(res, key=lambda sh: w10[sh])
        a5 = (2 * res[worst]["short_avg"] + 3 * res[worst]["long_avg"]) / 5
        a10 = (2 * res[worst]["short_avg"] + 6 * res[worst]["long_avg"]) / 10
        out[c] = dict(shock=worst, short=res[worst]["short"], long=res[worst]["long"], boom_drag=drag,
                      loss5=round(w5[worst], 2), loss10=round(w10[worst], 2), avg5=round(a5, 2), avg10=round(a10, 2),
                      by_shock=res, z={k: round(v, 2) for k, v in z.items()})
    return dict(pct=STRESS_PCT, size=size, channels=ch, coef=coef, boom_effect=boom_b, z_cap=list(Z_CAP), max_age=MAX_AGE,
                last_year=last_year, countries=out, odds=odds, backtest=stress_backtest(F, coef, size, boom_b))


def stress_loss(z, coef, size, boom_b, h):
    """Average loss over an h-year window (2 short + rest long years, long effect lasts 6 years)."""
    res = {}
    for sh in size:
        L = {hz: max(0.0, -size[sh] * (coef[f"{sh}|{hz}"]["b_shock"] + sum(b * z.get(m, 0.0) for m, b in coef[f"{sh}|{hz}"]["b"].items())))
             for hz in ["short", "long"]}
        drag = max(0.0, -boom_b * max(0.0, z.get("credit_boom", 0.0)))
        res[sh] = (2 * L["short"] + min(6, h - 2) * (L["long"] + drag)) / h
    sh = max(res, key=res.get)
    return sh, res[sh]


def stress_backtest(F, coef, size, boom_b):
    """The severe-shock line re-drawn for each window of the projection backtest
    (data/potential_backtest.csv), using each economy's exposure at the start year.
    The regression coefficients are full-sample, so this is not a pure real-time test."""
    try:
        bt = pd.read_csv(D + "potential_backtest.csv")
    except FileNotFoundError:
        return []
    keys = sorted({m for c in coef.values() for m in c["b"]} | {"credit_boom"})
    base = lambda k: F[~F.country.isin(EXCL_REG | ({"SGP"} if k == "gdebt" else set()))][k].dropna()
    mu = {k: base(k).mean() for k in keys}; sdv = {k: base(k).std() for k in keys}
    X = F.set_index(["country", "year"]).sort_index()
    out = []
    for r in bt.itertuples():
        z = {}
        for k in keys:
            if r.country == "SGP" and k == "gdebt":
                z[k] = 0.0; continue
            try:
                v = X.loc[r.country, k].loc[r.origin - 2:r.origin].dropna()
            except KeyError:
                v = pd.Series(dtype=float)
            z[k] = min(Z_CAP[1], max(Z_CAP[0], (v.iloc[-1] - mu[k]) / sdv[k])) if len(v) else 0.0
        sh, loss = stress_loss(z, coef, size, boom_b, int(r.horizon))
        out.append(dict(country=r.country, origin=int(r.origin), horizon=int(r.horizon), shock=sh, loss=round(loss, 2),
                        shock_line=round(r.baseline - loss, 2)))
    return out


def main():
    cat = {i["id"]: i for i in json.load(open(D + "indicators.json"))["indicators"]}
    ext = fetch_external()
    e = pd.read_csv(D + "ext_fin.csv"); e["year"] = e.period.str[:4].astype(int)
    fin = e[e.year < date.today().year].groupby(["series", "year"]).value.mean().unstack(0)
    s = load_panel()
    W = s.pivot_table(index=["country", "year"], columns="indicator", values="value")
    sp = speed(s, cat, ext, fin)
    tp = turning_points(W)
    F = features(W, ext, fin)
    rows, direct = interactions(F)
    pre = precursors(F, tp)
    out = dict(generated=str(date.today()),
               note="Exploratory: about ten economies, annual data, many tests. Associations, not causal estimates.",
               speed=sp, speed_country=speed_by_country(sp), turning=tp, precursors=pre, interact=rows, direct=direct,
               exposure=(ex := exposure(F, rows)), bands=bands(F), stress=stress(F, rows, direct, ex, tp, W),
               sources=dict(world_growth="IMF World Economic Outlook (datamapper)", commodities="World Bank Commodity Price Data (Pink Sheet), real indices",
                            financial="US policy rate and dollar index from data/ext_fin.csv"))
    json.dump(out, open(D + "turning_points.json", "w"), separators=(",", ":"), allow_nan=False)
    print(f"speed {len(sp)} | turning points {len(tp)} | interactions {len(rows)} "
          f"(holds {sum(r['verdict'] == 'holds' for r in rows)})")


if __name__ == "__main__":
    main()
