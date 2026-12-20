"""Raw inputs for the Geoeconomics tab that the site does not already collect.

1  UN Comtrade: each Southeast Asian economy's exports and imports by BEC Rev.4 end use
   (intermediate, capital, consumption) with the major powers named in the ISEAS
   "State of Southeast Asia" survey (China, US, Japan, EU-27, Korea, India, Australia, UK)
   plus the other Southeast Asian economies, Hong Kong and Taiwan. Needs the repository
   secret COMTRADE_API_KEY; skipped without it. Only shares are written (Comtrade allows
   transformed data such as shares to be re-disseminated; raw records are not published).
       -> data/geoecon_trade.csv  country,year,flow,partner,cls,share
          share = % of the economy's exports (or imports) of that end-use class, to the world,
          that go to (come from) the partner. cls: int (intermediate), fin (capital + consumption),
          all (the three classes together).

2  UN General Assembly recorded votes (UN Digital Library dataset, record 4060887;
   "Copyright, United Nations; non-commercial use, with attribution"). Only derived
   agreement scores are written, never the vote records.
       -> data/geoecon_unga.csv   country,year,partner,agree,n
          agree = mean vote agreement on recorded votes in that calendar year, scored
          1 (same vote), 0.5 (one abstains), 0 (opposite), counting only votes where both
          took part (Yes/No/Abstain). EU = average over the EU-27 members voting.

Run by .github/workflows/update-geoecon.yml (monthly), followed by scripts/geoecon.py.
"""
import csv, io, json, os, re, sys, time, urllib.parse, urllib.request
from collections import defaultdict
from datetime import date

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
M49 = {"BRN": 96, "KHM": 116, "IDN": 360, "LAO": 418, "MYS": 458, "MMR": 104,
       "PHL": 608, "SGP": 702, "THA": 764, "TLS": 626, "VNM": 704}
ISO = {v: k for k, v in M49.items()}
EU27 = {40, 56, 100, 191, 196, 203, 208, 233, 246, 251, 276, 300, 348, 372, 381, 428,
        440, 442, 470, 528, 616, 620, 642, 703, 705, 724, 752}
SINGLE = {"CHN": 156, "USA": 842, "JPN": 392, "KOR": 410, "IND": 699, "AUS": 36, "GBR": 826, "HKG": 344, "TWN": 490}
INTERMEDIATE = {"111", "121", "21", "22", "31", "322", "42", "53"}
CAPITAL = {"41", "521"}
CONSUMPTION = {"112", "122", "51", "522", "61", "62", "63"}


def partner_of(pc, rep_iso):
    if pc == 0:
        return "WLD"
    if pc in EU27:
        return "EU"
    if pc in ISO:
        return None if ISO[pc] == rep_iso else "ASEAN"
    for k, v in SINGLE.items():
        if v == pc:
            return k
    return None


def comtrade():
    key = os.environ.get("COMTRADE_API_KEY", "").strip()
    if not key:
        print("COMTRADE_API_KEY not set; skipping the Comtrade end-use pull.")
        return
    base = "https://comtradeapi.un.org/data/v1/get/C/A/B4"
    partners = sorted({0, *EU27, *M49.values(), *SINGLE.values()})
    cmd = sorted(INTERMEDIATE | CAPITAL | CONSUMPTION)
    years = list(range(1995, date.today().year))
    val = defaultdict(float)   # (iso, year, flow, partner, cls) -> US$
    calls = 0
    for i in range(0, len(years), 3):
        ys = years[i:i + 3]
        for reps in (list(M49.values())[:6], list(M49.values())[6:]):
            q = {"reporterCode": ",".join(map(str, reps)), "period": ",".join(map(str, ys)), "partnerCode": ",".join(map(str, partners)),
                 "partner2Code": 0, "flowCode": "X,M", "cmdCode": ",".join(cmd), "customsCode": "C00", "motCode": 0, "includeDesc": "false"}
            url = base + "?" + urllib.parse.urlencode(q)
            req = urllib.request.Request(url, headers={"Ocp-Apim-Subscription-Key": key, "User-Agent": "seasc-dashboard-bot"})
            data = None
            for attempt in range(5):
                try:
                    calls += 1
                    with urllib.request.urlopen(req, timeout=240) as r:
                        js = json.load(r)
                    data = js.get("data") or []
                    if js.get("error"):
                        print("  API error:", str(js["error"])[:200])
                    break
                except urllib.error.HTTPError as e:
                    if e.code in (401, 403):
                        sys.exit("Comtrade refused the key (401/403).")
                    wait = 60 if e.code == 429 else 10 * (attempt + 1)
                    print(f"  HTTP {e.code}, retry in {wait}s"); time.sleep(wait)
                except Exception as e:
                    print(f"  {type(e).__name__}: {e}; retry"); time.sleep(10 * (attempt + 1))
            time.sleep(1.5)
            data = data or []
            if len(data) >= 100000:
                print("  WARNING: hit the 100,000-record cap")
            print(f"B4 {ys[0]}-{ys[-1]} reporters {reps[0]}..: {len(data)} records")
            for r in data:
                c = ISO.get(r.get("reporterCode")); code = str(r.get("cmdCode")); f = r.get("flowCode")
                if not c or f not in ("X", "M"):
                    continue
                p = partner_of(r.get("partnerCode"), c)
                cls = "int" if code in INTERMEDIATE else "fin" if code in CAPITAL | CONSUMPTION else None
                v = r.get("primaryValue") or r.get("fobvalue") or r.get("cifvalue") or 0
                if p and cls and v:
                    val[(c, int(r["period"]), f, p, cls)] += v
                    val[(c, int(r["period"]), f, p, "all")] += v
    rows = []
    for (c, y, f, p, cls), v in val.items():
        if p == "WLD":
            continue
        w = val.get((c, y, f, "WLD", cls))
        if w and w > 0:
            rows.append([c, y, f, p, cls, round(100 * v / w, 3)])
    rows.sort()
    if not rows:
        print("No Comtrade end-use rows; keeping the old file.")
        return
    with open(os.path.join(OUT, "geoecon_trade.csv"), "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n"); w.writerow(["country", "year", "flow", "partner", "cls", "share"]); w.writerows(rows)
    print(f"geoecon_trade.csv: {len(rows)} rows, {calls} API calls")


# ---------------- UN General Assembly voting ----------------
UN_ISO = dict(BRN="BRN", KHM="KHM", IDN="IDN", LAO="LAO", MYS="MYS", MMR="MMR", PHL="PHL", SGP="SGP", THA="THA", TLS="TLS", VNM="VNM")
POWERS = ["CHN", "USA", "JPN", "KOR", "IND", "AUS", "GBR", "RUS"]
EU27_ISO = "AUT BEL BGR HRV CYP CZE DNK EST FIN FRA DEU GRC HUN IRL ITA LVA LTU LUX MLT NLD POL PRT ROU SVK SVN ESP SWE".split()
VOTE = {"Y": 1.0, "YES": 1.0, "N": -1.0, "NO": -1.0, "A": 0.0, "ABSTAIN": 0.0, "ABSTENTION": 0.0}
REC = "https://digitallibrary.un.org/record/4060887"


def unga():
    ua = {"User-Agent": "Mozilla/5.0 (compatible; seasc-dashboard-bot)"}
    try:
        html = urllib.request.urlopen(urllib.request.Request(REC + "/files", headers=ua), timeout=120).read().decode("utf-8", "ignore")
    except Exception as e:
        print("UN Digital Library page not reached:", e); html = ""
    links = sorted(set(re.findall(r'(?:https://digitallibrary\.un\.org)?/record/4060887/files/[^"\'?#\s<>]+\.csv', html)))
    url = ("https://digitallibrary.un.org" + links[-1]) if links and links[-1].startswith("/") else (links[-1] if links else REC + "/files/2025_7_23_ga_voting.csv")
    print("UNGA voting file:", url)
    import gzip, tempfile
    tmp = None
    for u in (url, url + "?ln=en", url + "?download=1"):
        try:
            resp = urllib.request.urlopen(urllib.request.Request(u, headers={**ua, "Accept": "text/csv,*/*"}), timeout=900)
            print("  GET", u, resp.status, resp.headers.get("Content-Type"), resp.headers.get("Content-Length"), resp.headers.get("Content-Encoding"))
            fd, tmp = tempfile.mkstemp(suffix=".csv")
            with os.fdopen(fd, "wb") as fh:
                while True:
                    b = resp.read(1 << 20)
                    if not b:
                        break
                    fh.write(b)
            size = os.path.getsize(tmp)
            head = open(tmp, "rb").read(300)
            print("  bytes:", size, "head:", head[:200])
            if head[:2] == b"\x1f\x8b":
                with gzip.open(tmp, "rb") as g, open(tmp + ".u", "wb") as o:
                    o.write(g.read())
                tmp = tmp + ".u"; head = open(tmp, "rb").read(300)
            if size > 1_000_000 and b"<html" not in head.lower():
                break
            if b"<html" in head.lower():
                page = open(tmp, encoding="utf-8", errors="ignore").read()
                hrefs = sorted(set(h for h in re.findall(r'href="([^"]+)"', page) if ".csv" in h.lower()))
                print("  landing page; csv links:", hrefs[:5], "title:", re.findall(r"<title>(.*?)</title>", page, re.S)[:1])
        except Exception as e:
            print("  download failed:", u, e)
        tmp = None
    if not tmp:
        print("UN Digital Library file not available to scripts; trying the Voeten dataset on Harvard Dataverse.")
        return unga_dataverse()
    fh = open(tmp, encoding="utf-8-sig", errors="ignore", newline="")
    first = fh.readline()
    while first and not first.strip():
        first = fh.readline()
    rd = csv.DictReader(fh, fieldnames=next(csv.reader([first])))
    cols = {c.lower(): c for c in (rd.fieldnames or [])}
    print("columns:", rd.fieldnames)
    pick = lambda *names: next((cols[n] for n in names if n in cols), None)
    c_iso, c_vote, c_date, c_res = pick("ms_code", "iso3", "country_code"), pick("ms_vote", "vote"), pick("date", "vote_date"), pick("undl_id", "resolution", "rcid")
    if not all([c_iso, c_vote, c_date, c_res]):
        print("UNGA: unexpected columns; skipping."); return
    want = set(UN_ISO) | set(POWERS) | set(EU27_ISO)
    votes = defaultdict(dict)       # (year, res) -> iso -> vote
    for r in rd:
        iso = (r[c_iso] or "").strip().upper()
        if iso not in want:
            continue
        v = VOTE.get((r[c_vote] or "").strip().upper())
        if v is None:
            continue
        m = re.search(r"(19|20)\d\d", r[c_date] or "")
        if not m:
            continue
        votes[(int(m.group(0)), r[c_res])][iso] = v
    agg = defaultdict(lambda: [0.0, 0])
    for (y, _), d in votes.items():
        for c in UN_ISO:
            if c not in d:
                continue
            for p in POWERS + ["EU"]:
                if p == "EU":
                    eu = [d[e] for e in EU27_ISO if e in d]
                    if not eu:
                        continue
                    s = sum(1 - abs(d[c] - e) / 2 for e in eu) / len(eu)
                elif p in d:
                    s = 1 - abs(d[c] - d[p]) / 2
                else:
                    continue
                a = agg[(c, y, p)]; a[0] += s; a[1] += 1
    rows = [[c, y, p, round(s / n, 4), n] for (c, y, p), (s, n) in sorted(agg.items()) if n >= 5]
    if not rows:
        print("UNGA: no rows; keeping the old file."); return
    with open(os.path.join(OUT, "geoecon_unga.csv"), "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n"); w.writerow(["country", "year", "partner", "agree", "n"]); w.writerows(rows)
    print(f"geoecon_unga.csv: {len(rows)} rows")


COW = {"BRN": 835, "KHM": 811, "IDN": 850, "LAO": 812, "MYS": 820, "MMR": 775, "PHL": 840, "SGP": 830, "THA": 800, "TLS": 860, "VNM": 816}
COW_P = {"USA": 2, "CHN": 710, "JPN": 740, "KOR": 732, "IND": 750, "AUS": 900, "GBR": 200, "RUS": 365}
COW_EU = [305, 211, 355, 344, 352, 316, 390, 366, 375, 220, 255, 260, 350, 310, 205, 325, 367, 368, 212, 338, 210, 290, 235, 360, 317, 349, 230, 380]


def unga_dataverse():
    """Bailey, Strezhnev and Voeten, United Nations General Assembly Voting Data (Harvard Dataverse,
    doi:10.7910/DVN/LEJUQZ): dyadic agreement scores. Used only if the dataset carries a CC0 waiver."""
    api = "https://dataverse.harvard.edu/api"
    ua = {"User-Agent": "seasc-dashboard-bot"}
    try:
        meta = json.load(urllib.request.urlopen(urllib.request.Request(api + "/datasets/:persistentId/?persistentId=doi:10.7910/DVN/LEJUQZ", headers=ua), timeout=120))
    except Exception as e:
        print("Dataverse not reached:", e); return
    v = meta["data"]["latestVersion"]
    lic = (v.get("license") or {}).get("name") or v.get("termsOfUse") or ""
    print("Dataverse version", v.get("versionNumber"), v.get("releaseTime"), "licence:", lic)
    if "CC0" not in lic:
        print("Licence is not CC0; not using it."); return
    files = [(f["dataFile"]["id"], f["dataFile"].get("filename", "")) for f in v.get("files", [])]
    ag = [f for f in files if re.search(r"agreement", f[1], re.I)]
    print("files:", [f[1] for f in files][:20])
    if not ag:
        print("No agreement-scores file found."); return
    fid, fname = sorted(ag, key=lambda f: f[1])[-1]
    print("using", fname)
    resp = urllib.request.urlopen(urllib.request.Request(f"{api}/access/datafile/{fid}?format=original", headers=ua), timeout=900)
    raw = resp.read()
    if raw[:2] == b"\x1f\x8b":
        import gzip; raw = gzip.decompress(raw)
    txt = raw.decode("utf-8", "ignore")
    dl = "\t" if txt.split("\n", 1)[0].count("\t") > txt.split("\n", 1)[0].count(",") else ","
    rd = csv.DictReader(io.StringIO(txt), delimiter=dl)
    cols = {c.lower().strip('"'): c for c in rd.fieldnames}
    print("columns:", rd.fieldnames)
    c1, c2, cy, ca = cols.get("ccode1"), cols.get("ccode2"), cols.get("year"), cols.get("agree")
    if not all([c1, c2, cy, ca]):
        print("Unexpected columns; skipping."); return
    sea = {v: k for k, v in COW.items()}; pw = {v: k for k, v in COW_P.items()}
    out = {}; eu = defaultdict(list)
    for r in rd:
        try:
            a, b, y, g = int(float(r[c1])), int(float(r[c2])), int(float(r[cy])), float(r[ca])
        except (ValueError, TypeError):
            continue
        for x, z in ((a, b), (b, a)):
            if x in sea:
                if z in pw:
                    out[(sea[x], y, pw[z])] = g
                elif z in COW_EU:
                    eu[(sea[x], y)].append(g)
    for (c, y), gs in eu.items():
        out[(c, y, "EU")] = sum(gs) / len(gs)
    rows = [[c, y, p, round(g, 4), ""] for (c, y, p), g in sorted(out.items())]
    if not rows:
        print("Dataverse: no rows."); return
    with open(os.path.join(OUT, "geoecon_unga.csv"), "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n"); w.writerow(["country", "year", "partner", "agree", "n"]); w.writerows(rows)
    print(f"geoecon_unga.csv (Dataverse {fname}): {len(rows)} rows")


if __name__ == "__main__":
    what = sys.argv[1:] or ["comtrade", "unga"]
    if "comtrade" in what:
        comtrade()
    if "unga" in what:
        unga()
