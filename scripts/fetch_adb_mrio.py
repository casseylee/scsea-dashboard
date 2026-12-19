"""Global value chain (GVC) indicators from the ADB Multiregional Input-Output (MRIO) tables.

Source: ADB MRIO, 62-economy series (2000, 2007 onward), downloaded from the ADB Key
Indicators Database (https://kidb.adb.org/globalization). The data are licensed under
CC BY 3.0 IGO. Only derived indicators are written to the repository.

Method (Koopman, Wang and Wei 2014; Borin and Mancini 2019 for the source split):
  A = Z / x (input coefficients), B = (I - A)^-1 (global Leontief inverse),
  v = 1 - column sums of A (value added, incl. net product taxes, per unit of output).
  Gross exports e_s of economy s: intermediate and final sales to all other economies.
  DVA_s  = v_s B_ss e_s                       domestic value added in s's exports
  FVA_s  = sum_{r!=s} v_r B_rs e_s            foreign value added in s's exports (backward)
  DVX_s  = sum_{r!=s} v_s B_sr e_r            s's value added in other economies' exports (forward)
  GVC participation = (FVA + DVX) / gross exports.
  VAX_{s,p} = v_s B_s. y_.p                   s's value added absorbed in p's final demand.

Outputs:
  data/gvc.csv           country, year, exports, dva, fva, dvx, fva_share, dvx_share, gvc_part, vax, vax_ratio
  data/gvc_partners.csv  country, year, partner, fva_from_share, vax_to_share, vax_from_share
  data/gvc_sectors.csv   country, year, sector, exports, fva_share
  data/gvc_meta.json
Production-network indicators (scripts/mrio_network.py) are computed from the same tables:
  data/net.csv, data/net_sectors.csv, data/net_partners.csv, data/net_shock.csv
"""
import json, re, html, time, os, sys, urllib.request
import numpy as np
import openpyxl

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mrio_network  # noqa: E402

UA = {"User-Agent": "seasc-dashboard-bot (+https://seasc.org)"}
LIST_URL = "https://kidb.adb.org/globalization/current"
BASE = "https://kidb.adb.org"
OUT = os.path.join(os.path.dirname(__file__), "..", "data")

SEA = {"BRU": "BRN", "CAM": "KHM", "INO": "IDN", "LAO": "LAO", "MAL": "MYS",
       "PHI": "PHL", "SIN": "SGP", "THA": "THA", "VIE": "VNM"}
EU27 = {"AUT", "BEL", "BGR", "CYP", "CZE", "GER", "DEN", "SPA", "EST", "FIN", "FRA", "GRC", "HRV",
        "HUN", "IRE", "ITA", "LTU", "LUX", "LVA", "MLT", "NET", "POL", "POR", "ROM", "SVK", "SVN", "SWE"}
# partner groups shown on the site (codes follow the Bilateral linkages panel)
PARTNERS = {"CHN": {"PRC"}, "USA": {"USA"}, "JPN": {"JPN"}, "KOR": {"KOR"}, "TWN": {"TAP"},
            "HKG": {"HKG"}, "IND": {"IND"}, "AUS": {"AUS"}, "EU": EU27, "DEU": {"GER"},
            "FRA": {"FRA"}, "GBR": {"UKG"}, "NLD": {"NET"}}
PARTNERS.update({iso: {adb} for adb, iso in SEA.items()})
SECTOR_NAMES = {}
FD_CODES = []   # final-demand column codes (F1 = household consumption) of the last table read


def get(url, tries=4, timeout=600):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except Exception as e:
            print("  retry", k + 1, url, e)
            time.sleep(10 * (k + 1))
    raise RuntimeError("download failed: " + url)


def file_list():
    t = html.unescape(get(LIST_URL).decode("utf-8", "replace")).replace("\\/", "/")
    items = re.findall(r'"href":"([^"]*mrio-file/\d+)","title":"([^"]*)","filename":"([^"]*)",'
                       r'"historical_year":"([^"]*)","file_update_date":"([^"]*)"', t)
    # Candidates per year: files named as the 62-economy series first, then plain
    # "ADB-MRIO-<year>" files (the 62-economy tables before the 72-economy series
    # appeared). Each candidate is checked for 62 economies + RoW when it is read.
    cand = {}
    for href, title, fn, year, upd in items:
        txt = fn + " " + title
        if re.search(r"LAC|MRIO[- _]?7\d|Correspondence|Metadata", txt, re.I):
            print("  not used:", year, fn, "|", title)
            continue
        m = re.search(r"(19|20)\d\d", year) or re.search(r"(19|20)\d\d", fn)
        if not m:
            continue
        prio = 0 if re.search(r"MRIO[- _]?62|_62\b|62[- ]econom", txt, re.I) else 1
        cand.setdefault(int(m.group(0)), []).append((prio, href if href.startswith("http") else BASE + href, upd, fn))
    out = {}
    for y, v in sorted(cand.items()):
        v.sort(key=lambda c: c[2], reverse=True)   # newest release first ...
        v.sort(key=lambda c: c[0])                 # ... within 62-named, then plain files
        out[y] = [c[1:] for c in v]
    return out


def read_table(path):
    wb = openpyxl.load_workbook(path, read_only=True)
    ws = wb.worksheets[0]
    # stream rows and stop at the total-output row: some files carry formatting down to
    # row 1,048,576, which would exhaust memory if read in full
    rows, ncol = [], None
    for r in ws.iter_rows(values_only=True):
        if ncol is None and len(r) > 4 and r[4] == "c1":
            ncol = max(i for i, v in enumerate(r) if v is not None) + 1
        rows.append(r[:ncol] if ncol else r[:4000])
        if len(r) > 3 and r[3] == "r69":
            break
        if len(rows) > 6000:
            raise RuntimeError("total-output row r69 not found")
    wb.close()
    start = next(i for i, r in enumerate(rows) if len(r) > 3 and r[3] == "c1" and r[2])
    hdr = next(i for i, r in enumerate(rows[:start]) if len(r) > 4 and r[4] == "c1")
    codes, regs = rows[hdr], rows[hdr - 1]
    reg_rows, sec_rows, k = [], [], start
    while k < len(rows) and isinstance(rows[k][3], str) and re.fullmatch(r"c\d+", rows[k][3]):
        reg_rows.append(rows[k][2]); sec_rows.append(rows[k][3])
        SECTOR_NAMES.setdefault(rows[k][3], rows[k][1])
        k += 1
    n = len(reg_rows)
    c0 = 4
    assert all(codes[c0 + j] == sec_rows[j] and regs[c0 + j] == reg_rows[j] for j in range(n)), "column/row order differ"
    fd_cols = [j for j in range(c0 + n, len(codes)) if isinstance(codes[j], str) and re.fullmatch(r"F\d", codes[j])]
    tot_row = next(i for i in range(k, len(rows)) if rows[i][3] == "r69")
    num = lambda v: float(v) if isinstance(v, (int, float)) else 0.0
    Z = np.array([[num(v) for v in rows[start + i][c0:c0 + n]] for i in range(n)])
    Yfull = np.array([[num(rows[start + i][j]) for j in fd_cols] for i in range(n)])
    x = np.array([num(v) for v in rows[tot_row][c0:c0 + n]])
    fd_reg = [regs[j] for j in fd_cols]
    FD_CODES[:] = [codes[j] for j in fd_cols]
    return Z, Yfull, fd_reg, x, reg_rows, sec_rows


def compute(year, Z, Yfull, fd_reg, x, reg_rows, sec_rows):
    regions = list(dict.fromkeys(reg_rows))
    G, n = len(regions), len(reg_rows)
    ridx = {r: i for i, r in enumerate(regions)}
    rr = np.array([ridx[r] for r in reg_rows])
    # final demand by destination economy (sum of F1..F5)
    Y = np.zeros((n, G))
    for j, r in enumerate(fd_reg):
        Y[:, ridx[r]] += Yfull[:, j]
    # check: row totals vs total output
    # total output = row totals (some older files store the total row as formulas
    # without cached values); compare with the stored total where it exists
    xr = Z.sum(1) + Y.sum(1)
    gap = np.abs(xr - x).sum() / xr.sum() if x.sum() > 0 else float("nan")
    print(f"  {year}: {G} regions, {n} rows, stored-total gap {gap:.2e}")
    x = xr
    xs = np.where(x > 0, x, 1.0)
    A = Z / xs
    A[:, x <= 0] = 0
    v = 1 - A.sum(0)
    v[x <= 0] = 0
    # gross exports by row: sales to other economies' industries and final demand
    zc = np.zeros((n, G))
    for g in range(G):
        zc[:, g] = Z[:, rr == g].sum(1)
    sales = zc + Y
    e = sales.sum(1) - sales[np.arange(n), rr]
    # VB aggregated by source economy: VB[g, :] = sum_{i in g} v_i B_i,:  (solve (I-A)^T X = V^T)
    V = np.zeros((G, n)); V[rr, np.arange(n)] = v
    VB = np.linalg.solve((np.eye(n) - A).T, V.T).T          # G x n
    VBY = VB @ Y                                              # G x G: source VA in dest final demand
    VBe = VB * e                                              # G x n: source VA in exports of row j
    out, part, sect = [], [], []
    for adb, iso in SEA.items():
        if adb not in ridx:
            continue
        s = ridx[adb]; m = rr == s
        E = e[m].sum()
        if E <= 0:
            continue
        dva = VBe[s, m].sum()
        fva = VBe[:, m].sum() - dva
        dvx = VBe[s, ~m].sum()
        vax = VBY[s].sum() - VBY[s, s]
        out.append(dict(country=iso, year=year, exports=E, dva=dva, fva=fva, dvx=dvx,
                        fva_share=100 * fva / E, dvx_share=100 * dvx / E, gvc_part=100 * (fva + dvx) / E,
                        vax=vax, vax_ratio=100 * vax / E))
        fd_s = VBY[:, s].sum() - VBY[s, s]  # foreign VA in s's final demand
        for code, grp in PARTNERS.items():
            gi = [ridx[g] for g in grp if g in ridx and ridx[g] != s]
            if not gi:
                continue
            part.append(dict(country=iso, year=year, partner=code,
                             fva_from_share=100 * VBe[gi][:, m].sum() / E,
                             vax_to_share=100 * VBY[s, gi].sum() / vax if vax > 0 else None,
                             vax_from_share=100 * VBY[gi, s].sum() / fd_s if fd_s > 0 else None))
        for j in np.where(m)[0]:
            if e[j] > 0:
                sect.append(dict(country=iso, year=year, sector=sec_rows[j], exports=e[j],
                                 fva_share=100 * (VBe[:, j].sum() - VBe[s, j]) / e[j]))
    return out, part, sect


def write_csv(path, recs, cols):
    with open(path, "w") as f:
        f.write(",".join(cols) + "\n")
        for r in recs:
            vals = []
            for c in cols:
                v = r.get(c)
                vals.append("" if v is None else (f"{v:.4f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v)))
            f.write(",".join(vals) + "\n")


def main():
    files = file_list()
    print("candidates:", {y: [c[2] for c in f] for y, f in files.items()})
    if not files:
        sys.exit("no MRIO files found")
    allo, allp, alls, years = [], [], [], []
    ne, ns, npart, nshock = [], [], [], []
    en_e, en_s = [], []
    shock_years = {2007, 2019, max(files)}
    used = {}
    for y, cands in files.items():
        for url, upd, fn in cands:
            try:
                open("/tmp/mrio.xlsx", "wb").write(get(url))
                tab = read_table("/tmp/mrio.xlsx")
                G = len(set(tab[4]))
                if G != 63:
                    print(f"  {y}: {fn} has {G} regions, not the 62-economy table; trying next")
                    continue
                o, p, s = compute(y, *tab)
                allo += o; allp += p; alls += s; years.append(y); used[y] = (fn, upd)
                a, b, c, d = mrio_network.compute(y, *tab, shock_years=shock_years)
                ne += a; ns += b; npart += c; nshock += d
                if y in shock_years:
                    ee, es = mrio_network.energy(y, tab[0], tab[1], tab[2], list(FD_CODES), *tab[3:])
                    en_e += ee; en_s += es
                break
            except Exception as ex:
                print("  skip", y, fn, ex)
    if not allo:
        sys.exit("no tables processed")
    write_csv(os.path.join(OUT, "gvc.csv"), allo,
              ["country", "year", "exports", "dva", "fva", "dvx", "fva_share", "dvx_share", "gvc_part", "vax", "vax_ratio"])
    write_csv(os.path.join(OUT, "gvc_partners.csv"), allp,
              ["country", "year", "partner", "fva_from_share", "vax_to_share", "vax_from_share"])
    write_csv(os.path.join(OUT, "gvc_sectors.csv"), alls, ["country", "year", "sector", "exports", "fva_share"])
    if ne:
        write_csv(os.path.join(OUT, "net.csv"), ne,
                  ["country", "year", "gdp", "output", "domar_sum", "vol_net", "vol_va", "amp", "n_eff", "top5",
                   "outdeg_cv", "upstream", "upstream_x", "downstream", "dom_mult", "dom_depth", "foreign_va",
                   "n_key", "top_sector"])
        write_csv(os.path.join(OUT, "net_sectors.csv"), ns,
                  ["country", "year", "sector", "domar", "va_share", "outdeg", "bl", "fl", "key", "upstream",
                   "downstream", "dom_depth", "foreign_va"])
        write_csv(os.path.join(OUT, "net_partners.csv"), npart, ["country", "year", "partner", "va_origin", "demand_gdp"])
        write_csv(os.path.join(OUT, "net_shock.csv"), nshock,
                  ["country", "year", "source", "sector", "impact", "hit1", "hit1_v", "hit2", "hit2_v"])
    if en_e:
        write_csv(os.path.join(OUT, "shock_energy.csv"), en_e,
                  ["country", "year", "gdp", "ppi2", "ppi8", "cpi2", "cpi8", "m2_gdp", "m8_gdp", "x2_gdp", "x8_gdp",
                   "fuel_gdp", "hh_fuel"])
        write_csv(os.path.join(OUT, "shock_energy_sectors.csv"), en_s, ["country", "year", "sector", "p2", "p8", "share"])
    json.dump({"source": "ADB Multiregional Input-Output Tables (62 economies), ADB Key Indicators Database",
               "licence": "CC BY 3.0 IGO",
               "attribution": f"Contains information from the ADB Multiregional Input-Output Database, © ADB {max(int(y) for f, u in used.values() for y in re.findall(r'20\d\d', f + ' ' + u))}, "
                              "which is made available under a CC BY 3.0 IGO license.",
               "years": years, "files": {y: used[y][0] for y in years},
               "sectors": SECTOR_NAMES, "updated": time.strftime("%Y-%m-%d")},
              open(os.path.join(OUT, "gvc_meta.json"), "w"), indent=1)
    print("wrote", len(allo), len(allp), len(alls), "rows; years", years)


if __name__ == "__main__":
    main()
