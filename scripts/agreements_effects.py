"""Do trade agreements change Southeast Asia's long-term trade structure?

Three tests, all built on the agreement inventory (data/agreements.json) and data already in the repo:

1. Structural gravity on bilateral trade volume (Baier and Bergstrand 2007; Yotov et al. 2016).
   Directed flows between each SEA reporter and 22 partners (13 major economies without the EU aggregate,
   plus the other SEA economies), rebuilt as reported share x WDI merchandise total, every 4 years 1992-2024.
   PPML with pair, exporter-year and importer-year fixed effects. An event study by years since the pair's
   first agreement (leads test for pre-trends) and a phase-in model (in force now, 4, 8 and 12 years ago, and
   a lead 4 years ahead).
2. The same PPML on pair-level value-chain links from the ADB MRIO tables (data/gvc_partners.csv):
   the partner's share of the foreign value added in SEA exports, and of SEA value-added exports absorbed.
3. Country-level structure (export mix, comparative advantage, concentration, GVC participation) on
   "agreement coverage": the share of the economy's exports (base-period weights) going to partners with which
   an agreement is in force. Country and year fixed effects; standard errors clustered by economy with a
   wild cluster bootstrap p-value, since there are only about ten economies.

Writes data/agreements_effects.json. Needs pyfixest (and wildboottest for the bootstrap).
"""
import csv, json, math, os, sys, urllib.request, warnings
import numpy as np
import pandas as pd
import pyfixest as pf

warnings.filterwarnings("ignore")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, "data")
SEA = ["BRN", "KHM", "IDN", "LAO", "MYS", "MMR", "PHL", "SGP", "THA", "TLS", "VNM"]
MAJOR = ["CHN", "USA", "JPN", "KOR", "TWN", "HKG", "IND", "AUS", "DEU", "FRA", "GBR", "NLD"]  # EU-27 aggregate left out (overlaps DEU/FRA/NLD)
YEARS = list(range(1992, 2025, 4))
INTRA_GROUPS = {"ASEAN internal", "Mega-regional", "Plurilateral"}
CLASS = {"ASEAN internal": "asean", "ASEAN+1": "plus1", "Mega-regional": "mega", "Plurilateral": "mega"}
CLASS_LAB = {"asean": "ASEAN agreements (intra-SEA pairs)", "plus1": "ASEAN+1 FTAs", "mega": "RCEP and CPTPP", "bilat": "Bilateral FTAs (incl. EU, US, Japan, Korea)"}
DEEP = {"CS", "TSD", "GP"}  # beyond-WTO disciplines


def yfrac(d):
    y, m, dd = (d.split("-") + ["07", "01"])[:3]
    return int(y) + (int(m) - 1) / 12


def load_agreements():
    A = json.load(open(os.path.join(D, "agreements.json")))["agreements"]
    return [a for a in A if a["pair"] and "G" in a["prov"]]


def pair_events(A, i, j):
    """Agreements with goods provisions in force (or entering into force) for the pair i (SEA) - j."""
    out = []
    for a in A:
        ei = a["members"].get(i)
        if not ei or ei["s"] != "P" or not ei.get("f"):
            continue
        if j in SEA:
            ej = a["members"].get(j)
            if a["group"] not in INTRA_GROUPS or not ej or ej["s"] != "P" or not ej.get("f"):
                continue
            f = max(yfrac(ei["f"]), yfrac(ej["f"]))
        else:
            if j not in a["pc"]:
                continue
            f = yfrac(ei["f"])
        out.append(dict(id=a["id"], short=a["short"], f=f, cls=CLASS.get(a["group"], "bilat"), deep=bool(DEEP & set(a["prov"]))))
    return sorted(out, key=lambda e: e["f"])


def treat(evs, t):
    """Treatment variables for year t (in force by the end of year t)."""
    inf = [e for e in evs if e["f"] < t + 1]
    r = dict(fta=int(bool(inf)), n=len(inf), deep=int(any(e["deep"] for e in inf)))
    for c in CLASS_LAB:
        r["c_" + c] = int(any(e["cls"] == c for e in inf))
    r["first"] = math.floor(evs[0]["f"]) if evs else None
    return r


def wdi_totals():
    cache = os.path.join(D, "agreements_wdi_totals.csv")
    try:
        out = {}
        for ind in ["TX.VAL.MRCH.CD.WT", "TM.VAL.MRCH.CD.WT"]:
            url = f"https://api.worldbank.org/v2/country/{';'.join(SEA)}/indicator/{ind}?format=json&per_page=2000&date=1988:2025"
            js = json.load(urllib.request.urlopen(url, timeout=120))
            for r in js[1] or []:
                if r["value"] is not None:
                    out[(r["countryiso3code"], int(r["date"]), ind[:2])] = r["value"]
        with open(cache, "w", newline="") as fh:
            w = csv.writer(fh); w.writerow(["country", "year", "flow", "usd"])
            for (c, y, f), v in sorted(out.items()):
                w.writerow([c, y, "X" if f == "TX" else "M", v])
    except Exception as e:  # offline: use the cached copy
        print("WDI fetch failed, using cache:", e)
    tot = pd.read_csv(cache)
    return {(r.country, r.year, r.flow): r.usd for r in tot.itertuples()}


def bins(e):
    if e is None:
        return None
    for lo, hi, lab in [(-12, -9, "-12to-9"), (-8, -5, "-8to-5"), (-4, -1, "-4to-1"), (0, 3, "0to3"), (4, 7, "4to7"), (8, 11, "8to11"), (12, 15, "12to15"), (16, 99, "16plus")]:
        if lo <= e <= hi:
            return lab
    return None  # <= -13: reference with never-treated pairs


BIN_ORDER = ["-12to-9", "-8to-5", "-4to-1", "0to3", "4to7", "8to11", "12to15", "16plus"]
BIN_MID = {"-12to-9": -10.5, "-8to-5": -6.5, "-4to-1": -2.5, "0to3": 1.5, "4to7": 5.5, "8to11": 9.5, "12to15": 13.5, "16plus": 18}


def coefs(fit, names):
    t = fit.tidy()
    out = {}
    for n in names:
        if n in t.index:
            r = t.loc[n]
            out[n] = dict(b=round(float(r["Estimate"]), 4), se=round(float(r["Std. Error"]), 4), p=round(float(r["Pr(>|t|)"]), 4))
    return out


def lincomb(fit, names):
    b = fit.coef(); V = fit._vcov; idx = [list(b.index).index(n) for n in names if n in b.index]
    w = np.zeros(len(b)); w[idx] = 1
    est = float(w @ b.values); se = float(math.sqrt(w @ V @ w))
    from scipy.stats import norm
    return dict(b=round(est, 4), se=round(se, 4), p=round(float(2 * (1 - norm.cdf(abs(est / se)))), 4))


def phase_in(df, y, fe, cluster):
    for k in (4, 8, 12):
        df[f"fta_l{k}"] = df[f"fta_l{k}"] if f"fta_l{k}" in df else 0
    fml = f"{y} ~ fta + fta_l4 + fta_l8 + fta_l12 + fta_f4 | {fe}"
    fit = pf.fepois(fml, data=df, vcov={"CRV1": cluster})
    r = coefs(fit, ["fta", "fta_l4", "fta_l8", "fta_l12", "fta_f4"])
    r["total"] = lincomb(fit, ["fta", "fta_l4", "fta_l8", "fta_l12"])
    r["nobs"] = int(fit._N)
    return r


def add_lags(df, evmap, ycol="year"):
    for k, nm in [(0, "fta"), (4, "fta_l4"), (8, "fta_l8"), (12, "fta_l12"), (-4, "fta_f4")]:
        df[nm] = [treat(evmap[(i, j)], t - k)["fta"] for i, j, t in zip(df.i, df.j, df[ycol])]
    return df


def wcr_boot(d, xs, w, reps=1999, seed=7):
    """Wild cluster restricted bootstrap (Webb six-point weights) for H0: w'b = 0 in y ~ X + country + year FE,
    clustered by country. Returns the bootstrap p-value (Roodman et al. 2019; Webb 2023)."""
    rng = np.random.default_rng(seed)
    D_ = pd.get_dummies(d[["country", "year"]].astype(str), drop_first=True).astype(float).values
    X = np.column_stack([d[xs].values.astype(float), D_, np.ones(len(d))]); y = d.y.values.astype(float)
    cl = pd.factorize(d.country)[0]; G = cl.max() + 1
    R = np.zeros(X.shape[1]); R[:len(w)] = w
    XtXi = np.linalg.pinv(X.T @ X)
    def tstat(yv):
        b = XtXi @ X.T @ yv; e = yv - X @ b
        meat = sum(np.outer(X[cl == g].T @ e[cl == g], X[cl == g].T @ e[cl == g]) for g in range(G))
        n, k = X.shape; V = XtXi @ meat @ XtXi * G / (G - 1) * (n - 1) / (n - k)
        return float(R @ b / math.sqrt(R @ V @ R))
    t0 = tstat(y)
    # restricted fit: impose R'b = 0 by constrained least squares
    lam = (R @ XtXi @ X.T @ y) / (R @ XtXi @ R)
    br = XtXi @ X.T @ y - lam * XtXi @ R
    yr = X @ br; er = y - yr
    webb = np.array([-math.sqrt(1.5), -1, -math.sqrt(.5), math.sqrt(.5), 1, math.sqrt(1.5)])
    ts = np.array([tstat(yr + er * rng.choice(webb, G)[cl]) for _ in range(reps)])
    return round(float(np.mean(np.abs(ts) >= abs(t0))), 3)


def main():
    A = load_agreements()
    tot = wdi_totals()
    bil = pd.read_csv(os.path.join(D, "trade_bilateral.csv"))
    partners = MAJOR + SEA
    evmap = {}
    for i in SEA:
        for j in partners:
            if i != j:
                evmap[(i, j)] = pair_events(A, i, j)
                evmap[(j, i)] = evmap[(i, j)]
    # ---- 1. gravity on volume ----
    rows = []
    for r in bil.itertuples():
        if r.year not in YEARS or r.partner not in partners or r.country == r.partner:
            continue
        X, M = tot.get((r.country, r.year, "X")), tot.get((r.country, r.year, "M"))
        if X and not pd.isna(r.export_share):
            rows.append(dict(exp=r.country, imp=r.partner, year=r.year, v=r.export_share / 100 * X / 1e6, i=r.country, j=r.partner))
        if M and not pd.isna(r.import_share) and r.partner not in SEA:  # SEA->SEA flows taken from the exporter's report only
            rows.append(dict(exp=r.partner, imp=r.country, year=r.year, v=r.import_share / 100 * M / 1e6, i=r.country, j=r.partner))
    g = pd.DataFrame(rows)
    g["pair"] = g.exp + "_" + g.imp
    g["exp_year"] = g.exp + "_" + g.year.astype(str)
    g["imp_year"] = g.imp + "_" + g.year.astype(str)
    tr = [treat(evmap[(i, j)], t) for i, j, t in zip(g.i, g.j, g.year)]
    for k in ["fta", "n", "deep"] + ["c_" + c for c in CLASS_LAB]:
        g[k] = [x[k] for x in tr]
    g["first"] = [x["first"] for x in tr]
    g = add_lags(g, evmap)
    # event study
    g["bin"] = [bins(t - f if f is not None else None) for t, f in zip(g.year, g["first"])]
    for b in BIN_ORDER:
        g["e_" + b.replace("-", "m")] = (g["bin"] == b).astype(int)
    ecols = ["e_" + b.replace("-", "m") for b in BIN_ORDER]
    fe = "pair + exp_year + imp_year"
    es_fit = pf.fepois("v ~ " + " + ".join(ecols) + f" | {fe}", data=g, vcov={"CRV1": "pair"})
    es = coefs(es_fit, ecols)
    event = [dict(bin=b, mid=BIN_MID[b], **es[c]) for b, c in zip(BIN_ORDER, ecols) if c in es]
    from scipy.stats import chi2
    lead_c = [c for c in ecols[:3] if c in es]
    bv = es_fit.coef()[lead_c].values; V = es_fit._vcov
    ix = [list(es_fit.coef().index).index(c) for c in lead_c]
    W = float(bv @ np.linalg.inv(V[np.ix_(ix, ix)]) @ bv)
    lead_test = dict(chi2=round(W, 2), df=len(lead_c), p=round(float(1 - chi2.cdf(W, len(lead_c))), 4))
    vol = phase_in(g.copy(), "v", fe, "pair")
    # by class and depth (cumulative dummies, current + 8-year lag summed)
    cls = {}
    for c in CLASS_LAB:
        g[f"c_{c}_l8"] = [treat(evmap[(i, j)], t - 8)["c_" + c] for i, j, t in zip(g.i, g.j, g.year)]
    terms = " + ".join(f"c_{c} + c_{c}_l8" for c in CLASS_LAB)
    cf = pf.fepois(f"v ~ {terms} | {fe}", data=g, vcov={"CRV1": "pair"})
    for c in CLASS_LAB:
        n_pairs = int(g.loc[g["c_" + c] == 1, "pair"].nunique())
        cls[c] = dict(label=CLASS_LAB[c], pairs=n_pairs, **lincomb(cf, [f"c_{c}", f"c_{c}_l8"]))
    g["deep_l8"] = [treat(evmap[(i, j)], t - 8)["deep"] for i, j, t in zip(g.i, g.j, g.year)]
    g["fta_l8b"] = g["fta_l8"]
    dfit = pf.fepois(f"v ~ fta + fta_l8b + deep + deep_l8 | {fe}", data=g, vcov={"CRV1": "pair"})
    depth = dict(any=lincomb(dfit, ["fta", "fta_l8b"]), extra_deep=lincomb(dfit, ["deep", "deep_l8"]))
    # additional agreements beyond the first (overlap)
    g["n_extra"] = (g["n"] - 1).clip(lower=0)
    nfit = pf.fepois(f"v ~ fta + fta_l8 + n_extra | {fe}", data=g, vcov={"CRV1": "pair"})
    extra = coefs(nfit, ["n_extra"])["n_extra"]
    treated_pairs = int(g.loc[g.fta == 1, "pair"].nunique()); never = int(g.groupby("pair")["fta"].max().eq(0).sum())
    switch = int(g.groupby("pair")["fta"].agg(lambda s: s.nunique() > 1).sum())

    # ---- 2. pair-level value-chain links (ADB MRIO) ----
    gv = pd.read_csv(os.path.join(D, "gvc_partners.csv"))
    gv = gv[gv.partner.isin(partners) & (gv.country != gv.partner) & (gv.year <= 2024)].copy()
    gv["i"], gv["j"] = gv.country, gv.partner
    gv["pair"] = gv.i + "_" + gv.j
    gv["iy"] = gv.i + "_" + gv.year.astype(str); gv["jy"] = gv.j + "_" + gv.year.astype(str)
    gv = add_lags(gv, evmap)
    gvc = {}
    for col, lab in [("fva_from_share", "Partner's value added embodied in the economy's exports, % of gross exports (backward link)"),
                     ("vax_to_share", "Partner's share of the economy's value-added exports absorbed (forward link)")]:
        d = gv.dropna(subset=[col]).copy(); d["y"] = d[col]
        r = phase_in(d, "y", "pair + iy + jy", "pair"); r["label"] = lab
        r["years"] = [int(d.year.min()), int(d.year.max())]
        gvc[col] = r

    # ---- 3. country-level structure on agreement coverage ----
    ts = pd.read_csv(os.path.join(D, "trade_series.csv"))
    gvcc = pd.read_csv(os.path.join(D, "gvc.csv"))
    def coverage(col):
        base = {}
        for i in SEA:
            b = bil[(bil.country == i) & bil.partner.isin(partners) & bil[col].notna()]
            if b.empty:
                continue
            y0 = sorted(b.year.unique())[:3]
            base[i] = b[b.year.isin(y0)].groupby("partner")[col].mean()
        rows_ = []
        for i, w in base.items():
            for t in range(1989, 2026):
                row = dict(country=i, year=t)
                for k, nm in [(0, "cov"), (4, "cov_l4"), (8, "cov_l8"), (-4, "cov_f4")]:
                    row[nm] = sum(w.get(j, 0) * treat(evmap[(i, j)], t - k)["fta"] for j in w.index) / 10  # per 10 percentage points of trade
                rows_.append(row)
        return pd.DataFrame(rows_)
    cov = coverage("export_share")
    covm = coverage("import_share")
    outs = [("TRD.X.INT", "Intermediate goods, % of exports", ts), ("TRD.M.INT", "Intermediate goods, % of imports", ts),
            ("TRD.X.HT", "High-technology manufactures, % of exports", ts), ("TRD.X.MHT", "Medium- and high-tech manufactures, % of exports", ts),
            ("TRD.RCA.N", "Products with comparative advantage (RCA ≥ 1)", ts), ("TRD.HHI", "Export concentration (HHI, 0–10,000)", ts),
            ("gvc_part", "GVC participation, % of gross exports", gvcc), ("fva_share", "Backward GVC (foreign content), % of gross exports", gvcc),
            ("dvx_share", "Forward GVC, % of gross exports", gvcc)]
    def country_test(oid, lab, d, cv, flow="X"):
        d = d.merge(cv, on=["country", "year"]).dropna()
        if d.country.nunique() < 5:
            return None
        fit = pf.feols("y ~ cov + cov_l4 + cov_l8 + cov_f4 | country + year", data=d, vcov={"CRV1": "country"})
        tot_ = lincomb(fit, ["cov", "cov_l4", "cov_l8"])
        lead = coefs(fit, ["cov_f4"]).get("cov_f4", {})
        boot = wcr_boot(d, ["cov", "cov_l4", "cov_l8", "cov_f4"], [1, 1, 1, 0])
        sd = float(d.y.std())
        return dict(id=oid, label=lab, flow=flow, n=int(fit._N), economies=int(d.country.nunique()), years=[int(d.year.min()), int(d.year.max())],
                    total=tot_, lead=lead, boot_p_total=boot, sd=round(sd, 3), mean=round(float(d.y.mean()), 3))

    struct = []
    for oid, lab, src in outs:
        if oid.startswith("TRD."):
            d = src[src.indicator == oid][["country", "year", "value"]].rename(columns={"value": "y"})
        else:
            d = src[["country", "year", oid]].rename(columns={oid: "y"})
        r = country_test(oid, lab, d, covm if oid == "TRD.M.INT" else cov, "M" if oid == "TRD.M.INT" else "X")
        if r:
            struct.append(r)

    # ---- 4. resilience: partner concentration and supplier dependence ----
    top = pd.read_csv(os.path.join(D, "trade_top_partners.csv"))
    top = top[top.partner_code != 0]
    res = []
    for flow, cv, nm in [("X", cov, "export"), ("M", covm, "import")]:
        t_ = top[top.flow == flow]
        hhi = t_.groupby(["country", "year"]).share.apply(lambda s_: float((s_ ** 2).sum())).reset_index(name="y")
        top1 = t_[t_["rank"] == 1][["country", "year", "share"]].rename(columns={"share": "y"})
        top3 = t_[t_["rank"] <= 3].groupby(["country", "year"]).share.sum().reset_index(name="y")
        for oid, lab, d in [(f"P.HHI.{flow}", f"Partner concentration of {nm}s (HHI over the top 10 partners, 0–10,000)", hhi),
                            (f"P.TOP1.{flow}", f"Largest {'export market' if flow == 'X' else 'import supplier'}, % of {nm}s", top1),
                            (f"P.TOP3.{flow}", f"Top 3 {'export markets' if flow == 'X' else 'import suppliers'}, % of {nm}s", top3)]:
            r = country_test(oid, lab, d, cv, flow)
            if r:
                res.append(r)
    single = {"CHN", "USA", "JPN", "KOR", "TWN", "HKG", "IND", "AUS", "DEU", "FRA", "GBR", "NLD"} | set(SEA)
    npart = pd.read_csv(os.path.join(D, "net_partners.csv"))
    npart = npart[npart.partner.isin(single) & (npart.partner != npart.country)]
    sup = npart.groupby(["country", "year"]).va_origin.max().reset_index(name="y")
    r = country_test("SUP", "Largest single foreign supplier: its value added, % of the economy's gross output (ADB MRIO)", sup, covm, "M")
    if r:
        res.append(r)
    gp_ = pd.read_csv(os.path.join(D, "gvc_partners.csv"))
    gp_ = gp_[gp_.partner.isin(single) & (gp_.partner != gp_.country)]
    fmax = gp_.groupby(["country", "year"]).fva_from_share.max().reset_index(name="y")
    r = country_test("FVA.TOP1", "Largest single foreign source of value added in exports, % of gross exports (ADB MRIO)", fmax, covm, "M")
    if r:
        res.append(r)

    # ---- 5. do pairs with agreements hold up better in shocks? (annual flows) ----
    srows = []
    for r_ in bil.itertuples():
        if not (2005 <= r_.year <= 2012 or 2016 <= r_.year <= 2022) or r_.partner not in partners or r_.country == r_.partner:
            continue
        X, M = tot.get((r_.country, r_.year, "X")), tot.get((r_.country, r_.year, "M"))
        if X and not pd.isna(r_.export_share):
            srows.append(dict(exp=r_.country, imp=r_.partner, year=r_.year, v=r_.export_share / 100 * X / 1e6, i=r_.country, j=r_.partner))
        if M and not pd.isna(r_.import_share) and r_.partner not in SEA:
            srows.append(dict(exp=r_.partner, imp=r_.country, year=r_.year, v=r_.import_share / 100 * M / 1e6, i=r_.country, j=r_.partner))
    sg = pd.DataFrame(srows)
    sg["pair"] = sg.exp + "_" + sg.imp
    sg["pair_ep"] = sg.pair + "_" + np.where(sg.year <= 2012, "a", "b")  # pair effects by episode window
    sg["exp_year"] = sg.exp + "_" + sg.year.astype(str); sg["imp_year"] = sg.imp + "_" + sg.year.astype(str)
    sg["fta"] = [treat(evmap[(i, j)], t)["fta"] for i, j, t in zip(sg.i, sg.j, sg.year)]
    shocks = {}
    for nm, yr, lab in [("gfc", 2009, "Global financial crisis (2009)"), ("covid", 2020, "COVID-19 (2020)")]:
        sg[f"x_{nm}"] = sg.fta * (sg.year == yr)
        sg[f"x_{nm}_r"] = sg.fta * (sg.year == yr + 1)
    sfit = pf.fepois("v ~ fta + x_gfc + x_gfc_r + x_covid + x_covid_r | pair_ep + exp_year + imp_year", data=sg, vcov={"CRV1": "pair"})
    sc = coefs(sfit, ["x_gfc", "x_gfc_r", "x_covid", "x_covid_r"])
    for nm, yr, lab in [("gfc", 2009, "Global financial crisis"), ("covid", 2020, "COVID-19")]:
        shocks[nm] = dict(label=lab, year=yr, shock=sc.get(f"x_{nm}"), rebound=sc.get(f"x_{nm}_r"))
    shocks["nobs"] = int(sfit._N); shocks["pairs"] = int(sg.pair.nunique())

    out = dict(
        updated=pd.Timestamp.today().strftime("%Y-%m-%d"),
        gravity=dict(years=YEARS, nobs=int(es_fit._N), pairs=int(g.pair.nunique()), treated_pairs=treated_pairs, never_treated_pairs=never,
                     switching_pairs=switch, event=event, lead_test=lead_test, phase_in=vol, by_class=cls, depth=depth, extra_agreement=extra),
        gvc=gvc, structure=struct, resilience=dict(country=res, shocks=shocks),
        notes=dict(coverage_base="Base weights: each economy's average export shares in its first three reported years (mostly 1989-1994).",
                   flows="Directed flows = reported share x WDI merchandise total (current US$); SEA-to-SEA flows from the exporter's report, partner-to-SEA flows from the SEA importer's report."))
    json.dump(out, open(os.path.join(D, "agreements_effects.json"), "w"), indent=1)
    print(json.dumps(dict(event=event, lead_test=lead_test, total=vol["total"], lead=vol.get("fta_f4"), cls=cls, depth=depth, extra=extra,
                          gvc={k: (v["total"], v.get("fta_f4")) for k, v in gvc.items()}, sw=switch, never=never), indent=1))
    for s_ in struct + res:
        print(s_["id"], s_["flow"], s_["total"], s_["lead"], s_["boot_p_total"], s_["mean"])
    print(json.dumps(shocks, indent=1))


if __name__ == "__main__":
    main()
