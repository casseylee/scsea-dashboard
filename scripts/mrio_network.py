"""Production-network indicators from the ADB Multiregional Input-Output (MRIO) tables.

Called from fetch_adb_mrio.py for each year, so every table is downloaded only once.
Only derived indicators are written (ADB data are CC BY 3.0 IGO).

Notation (one MRIO year, n = 63 regions x 35 sectors):
  Z  intermediate flows (row i sells to column j), x gross output, A = Z / x  (input coefficients)
  B  = (I - A)^-1          global Leontief inverse
  v  = 1 - colsum(A)       value added per unit of output
For a Southeast Asian economy s with domestic block d (35 sectors):
  Domar weight      d_i = x_i / GDP_s                     (Hulten 1978; = influence vector in
                                                           Acemoglu et al. 2012 under their assumptions)
  network scale     sqrt(sum d_i^2)                       volatility of GDP per unit of i.i.d. sector shocks
  no-network scale  sqrt(sum (VA_i/GDP)^2)                same if shocks hit value added only
  effective sectors (sum d)^2 / sum d^2
  outdegree_i       sum_j W_ij, W_ij = Z_dd_ij / sum_k Z_kj (domestic supplier i's share in buyers' input bills)
  backward linkage  BL_j = colsum(L)_j / mean(colsum(L)),  L = (I - A_dd)^-1          (Rasmussen 1956)
  forward linkage   FL_i = rowsum(G)_i / mean(rowsum(G)),  G = (I - D_dd)^-1, D_ij = Z_ij / x_i  (Ghosh 1958)
  key sector        BL > 1 and FL > 1                     (Hirschman 1958)
  upstreamness      U = (I - D)^-1 1 with the global D    (Antras, Chor, Fally and Hillberry 2012)
  downstreamness    N_j = colsum(B)_j                      (Fally 2012; Antras and Chor 2018)
  domestic depth    sum_{i in s} B_ij / sum_i B_ij         domestic share of the total output multiplier
  partner VA share  sum_{k in p} v_k B_kj                  share of the value of j's output that is p's value added
  demand exposure   v_s B y_p / GDP_s                      s's GDP absorbed in partner p's final demand
  cost-push shock   dp_j / dp_k = B_kj / B_kk              Leontief price model: effect on j's price of a rise
                                                           in sector k's price, holding k's price fixed (exact)

Energy price shock (Shock watch tab, energy()): single-economy Leontief price model with imports and
the refined-fuel price exogenous. For economy s, E = {c2 mining incl. crude oil and gas, c8 refined
petroleum}; m2_j = sum over foreign regions of A[(r,c2),(s,j)] (imported crude/gas/coal per unit of j).
  imported-energy channel  dp = 10 * m2_N (I - A_NN)^-1       10% rise in imported c2 prices, domestic
                                                               refined-fuel prices (c8) held fixed
  refined-fuel channel     dp = 10 * f_N (I - A_NN)^-1        10% rise in the price of refined fuel, domestic
                                                               and imported (f_j = all c8 inputs per unit of j)
  N = all domestic sectors except c8. The two channels add up linearly, so the site can scale each by the
  observed price change and by a pass-through share for retail fuel (subsidy scenarios).
  CPI weights: household final consumption (ADB final-demand column F1) of s, by product and origin.
"""
import numpy as np

SEA = {"BRU": "BRN", "CAM": "KHM", "INO": "IDN", "LAO": "LAO", "MAL": "MYS",
       "PHI": "PHL", "SIN": "SGP", "THA": "THA", "VIE": "VNM"}
EU27 = {"AUT", "BEL", "BGR", "CYP", "CZE", "GER", "DEN", "SPA", "EST", "FIN", "FRA", "GRC", "HRV",
        "HUN", "IRE", "ITA", "LTU", "LUX", "LVA", "MLT", "NET", "POL", "POR", "ROM", "SVK", "SVN", "SWE"}
# partner groups for exposure tables (linear measures, so groups can be summed)
GROUPS = {"CHN": {"PRC"}, "USA": {"USA"}, "JPN": {"JPN"}, "KOR": {"KOR"}, "TWN": {"TAP"},
          "HKG": {"HKG"}, "IND": {"IND"}, "AUS": {"AUS"}, "EU": EU27, "DEU": {"GER"}}
GROUPS.update({iso: {adb} for adb, iso in SEA.items()})
# single-region sources for the cost-push simulator (exact formula needs one region)
SHOCK_SRC = {"CHN": "PRC", "JPN": "JPN", "KOR": "KOR", "TWN": "TAP", "USA": "USA", "IND": "IND", "DEU": "GER"}
SHOCK_SRC.update({iso: adb for adb, iso in SEA.items()})


def compute(year, Z, Yfull, fd_reg, x_stored, reg_rows, sec_rows, shock_years=()):
    regions = list(dict.fromkeys(reg_rows))
    G, n = len(regions), len(reg_rows)
    ridx = {r: i for i, r in enumerate(regions)}
    rr = np.array([ridx[r] for r in reg_rows])
    Y = np.zeros((n, G))
    for j, r in enumerate(fd_reg):
        Y[:, ridx[r]] += Yfull[:, j]
    x = Z.sum(1) + Y.sum(1)
    pos = x > 0
    xs = np.where(pos, x, 1.0)
    A = Z / xs
    A[:, ~pos] = 0
    v = 1 - A.sum(0)
    v[~pos] = 0
    B = np.linalg.inv(np.eye(n) - A)
    D = Z / xs[:, None]
    D[~pos, :] = 0
    U = np.linalg.solve(np.eye(n) - D, np.ones(n))
    N = B.sum(0)
    VB = np.zeros((G, n))
    for g in range(G):
        m = rr == g
        VB[g] = v[m] @ B[m]                       # share of j's output value that is g's value added
    VBY = VB @ Y                                  # G x G
    zc = np.zeros((n, G))
    for g in range(G):
        zc[:, g] = Z[:, rr == g].sum(1)
    sales = zc + Y
    e = sales.sum(1) - sales[np.arange(n), rr]   # gross exports by row

    econ, sect, part, shock = [], [], [], []
    for adb, iso in SEA.items():
        if adb not in ridx:
            continue
        s = ridx[adb]
        idx = np.where(rr == s)[0]
        xd = x[idx]
        if xd.sum() <= 0:
            continue
        va = v[idx] * xd
        gdp = va.sum()
        if gdp <= 0:
            continue
        w = xd / xd.sum()
        dom = xd / gdp
        vas = va / gdp
        Zd = Z[np.ix_(idx, idx)]
        inbill = Z[:, idx].sum(0)
        W = np.divide(Zd, inbill[None, :], out=np.zeros_like(Zd), where=inbill[None, :] > 0)
        outdeg = W.sum(1)
        Ad = A[np.ix_(idx, idx)]
        L = np.linalg.inv(np.eye(len(idx)) - Ad)
        bl_raw = L.sum(0)
        Dd = D[np.ix_(idx, idx)]
        Gh = np.linalg.inv(np.eye(len(idx)) - Dd)
        fl_raw = Gh.sum(1)
        act = xd > 0
        bl = bl_raw / bl_raw[act].mean()
        fl = fl_raw / fl_raw[act].mean()
        key = (bl > 1) & (fl > 1) & act
        Bcol = B[:, idx]
        depth = Bcol[idx].sum(0) / Bcol.sum(0)
        dva = VB[s, idx]                               # domestic VA share of output value
        top = np.argsort(-dom)[:5]
        ex = e[idx]
        econ.append(dict(
            country=iso, year=year, gdp=gdp, output=xd.sum(), domar_sum=dom.sum(),
            vol_net=float(np.sqrt((dom ** 2).sum())), vol_va=float(np.sqrt((vas ** 2).sum())),
            amp=float(np.sqrt((dom ** 2).sum()) / np.sqrt((vas ** 2).sum())),
            n_eff=float(dom.sum() ** 2 / (dom ** 2).sum()), top5=float(100 * dom[top].sum() / dom.sum()),
            outdeg_cv=float(outdeg[act].std() / outdeg[act].mean()) if outdeg[act].mean() > 0 else None,
            upstream=float(w @ U[idx]), upstream_x=float(ex @ U[idx] / ex.sum()) if ex.sum() > 0 else None,
            downstream=float(w @ N[idx]), dom_mult=float(w @ bl_raw), dom_depth=float(100 * (w @ depth)),
            foreign_va=float(100 * (1 - w @ dva)), n_key=int(key.sum()),
            top_sector=sec_rows[idx[top[0]]]))
        for t, j in enumerate(idx):
            if not act[t]:
                continue
            sect.append(dict(country=iso, year=year, sector=sec_rows[j], domar=float(dom[t]),
                             va_share=float(100 * vas[t]), outdeg=float(outdeg[t]), bl=float(bl[t]),
                             fl=float(fl[t]), key=int(key[t]), upstream=float(U[j]), downstream=float(N[j]),
                             dom_depth=float(100 * depth[t]), foreign_va=float(100 * (1 - dva[t]))))
        for code, grp in GROUPS.items():
            gi = [ridx[g] for g in grp if g in ridx and ridx[g] != s]
            if not gi:
                continue
            part.append(dict(country=iso, year=year, partner=code,
                             va_origin=float(100 * (w @ VB[gi][:, idx].sum(0))),
                             demand_gdp=float(100 * VBY[s, gi].sum() / gdp)))
        if year in shock_years:
            srcs = dict(SHOCK_SRC)
            srcs.pop(iso, None)
            srcs["DOM"] = adb
            for code, radb in srcs.items():
                if radb not in ridx:
                    continue
                kidx = np.where(rr == ridx[radb])[0]
                for k in kidx:
                    if x[k] <= 0 or B[k, k] <= 0:
                        continue
                    eff = 10 * B[k, idx] / B[k, k]      # % rise in s's sector prices per 10% rise in k's price
                    mask = idx != k
                    ww = xd * mask
                    avg = float(eff @ ww / ww.sum())
                    order = [t for t in np.argsort(-eff) if mask[t]][:2]
                    shock.append(dict(country=iso, year=year, source=code, sector=sec_rows[k], impact=avg,
                                      hit1=sec_rows[idx[order[0]]], hit1_v=float(eff[order[0]]),
                                      hit2=sec_rows[idx[order[1]]], hit2_v=float(eff[order[1]])))
    return econ, sect, part, shock


def energy(year, Z, Yfull, fd_reg, fd_code, x_stored, reg_rows, sec_rows):
    """Energy cost-push and CPI pass-through per 10% price rise; energy trade and fuel use, % of GDP."""
    n = len(reg_rows)
    x = Z.sum(1) + Yfull.sum(1)
    pos = x > 0
    A = Z / np.where(pos, x, 1.0)
    A[:, ~pos] = 0
    rr = np.array(reg_rows)
    ss = np.array(sec_rows)
    fd_reg, fd_code = np.array(fd_reg), np.array(fd_code)
    eco, sec = [], []
    for adb, iso in SEA.items():
        idx = np.where(rr == adb)[0]
        if not len(idx):
            continue
        xd = x[idx]
        gdp = float(((1 - A[:, idx].sum(0)) * xd).sum())
        if gdp <= 0 or xd.sum() <= 0:
            continue
        foreign = rr != adb
        f2 = foreign & (ss == "c2")
        f8 = foreign & (ss == "c8")
        c8 = ss == "c8"
        m2 = A[np.ix_(f2, idx)].sum(0)                    # imported mining/energy per unit of output
        fuel = A[np.ix_(c8, idx)].sum(0)                  # refined fuel (domestic + imported) per unit
        sec_dom = ss[idx]
        N = sec_dom != "c8"
        ANN = A[np.ix_(idx[N], idx[N])]
        L = np.linalg.inv(np.eye(N.sum()) - ANN)
        p2 = np.zeros(len(idx)); p8 = np.zeros(len(idx))
        p2[N] = 10 * m2[N] @ L
        p8[N] = 10 * fuel[N] @ L
        p8[~N] = 10.0                                     # refined fuel itself: the shocked price
        # household consumption (F1) in s: domestic products at domestic prices, imported c2/c8 at world prices
        hh = np.where((fd_reg == adb) & (fd_code == "F1"))[0]
        yh = Yfull[:, hh].sum(1) if len(hh) else np.zeros(n)
        C = yh.sum()
        cpi2 = cpi8 = None
        if C > 0:
            cpi2 = float((yh[idx] @ p2 + 10 * yh[f2].sum()) / C)
            cpi8 = float((yh[idx] @ p8 + 10 * yh[f8].sum()) / C)
        # energy trade (intermediate + final), % of GDP
        fd_s = fd_reg == adb
        imp = lambda m: float(Z[np.ix_(m, idx)].sum() + Yfull[np.ix_(m, fd_s)].sum())
        dom_rows = (rr == adb)
        exp = lambda k: float(Z[np.ix_(dom_rows & (ss == k), np.where(foreign)[0])].sum()
                              + Yfull[np.ix_(dom_rows & (ss == k), ~fd_s)].sum())
        fuel_use = float(Z[np.ix_(c8, idx)].sum() + Yfull[np.ix_(c8, fd_s)].sum())
        w = xd / xd.sum()
        eco.append(dict(country=iso, year=year, gdp=gdp,
                        ppi2=float(w @ p2), ppi8=float(w @ p8), cpi2=cpi2, cpi8=cpi8,
                        m2_gdp=100 * imp(f2) / gdp, m8_gdp=100 * imp(f8) / gdp,
                        x2_gdp=100 * exp("c2") / gdp, x8_gdp=100 * exp("c8") / gdp,
                        fuel_gdp=100 * fuel_use / gdp,
                        hh_fuel=100 * float(yh[c8].sum()) / C if C > 0 else None))
        for t, j in enumerate(idx):
            if xd[t] > 0:
                sec.append(dict(country=iso, year=year, sector=sec_rows[j], p2=float(p2[t]), p8=float(p8[t]),
                                share=float(100 * w[t])))
    return eco, sec
