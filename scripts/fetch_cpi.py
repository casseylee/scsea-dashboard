"""Fetch Transparency International's Corruption Perceptions Index (CC BY 4.0)
and write data/cpi_series.csv in the long format of series.csv.

The results workbook is linked from the latest CPI page on transparency.org
(its file name carries the release year). The workbook is saved in "strict"
Office Open XML, which openpyxl cannot read, so a small standard-library reader
is used. Only the 2012-onward time series is taken: TI says scores before 2012
are not comparable over time. fetch_wdi.py merges the output into series.csv.
"""
import csv, io, json, re, sys, urllib.error, urllib.request, zipfile
import xml.etree.ElementTree as ET
from datetime import date

SHEET = re.compile(r"CPI Timeseries", re.I)
# transparency.org and its file CDN filter user agents differently, so try the
# default Python agent first and then a named pipeline agent.
AGENTS = [{}, {"User-Agent": "SEASC-data-pipeline/1.0 (+https://seasc.org)"}]


def get(url, timeout=180):
    err = None
    for h in AGENTS:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as exc:
            if exc.code != 403:
                raise
            err = exc
    raise err


def find_workbook():
    """Latest CPI results workbook: try this year's page and the previous two."""
    for y in range(date.today().year, date.today().year - 3, -1):
        try:
            html = get(f"https://www.transparency.org/en/cpi/{y}").decode("utf-8", "replace")
        except Exception as exc:
            print(f"  CPI page {y}: {exc}")
            continue
        links = re.findall(r'https://[^"\']*CPI\d{4}_Results\.xlsx', html)
        if links:
            return links[0]
    return None


def local(tag):
    return tag.rsplit("}", 1)[-1]


def read_sheet(data, pattern):
    """Return the rows (lists of str/float) of the first sheet whose name matches."""
    z = zipfile.ZipFile(io.BytesIO(data))
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    target = {r.get("Id"): r.get("Target") for r in rels}
    sheet = None
    for el in wb.iter():
        if local(el.tag) == "sheet" and pattern.search(el.get("name", "")):
            rid = next(v for k, v in el.attrib.items() if local(k) == "id")
            sheet = "xl/" + target[rid].lstrip("/").replace("xl/", "")
            break
    if not sheet:
        return None
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")):
            shared.append("".join(t.text or "" for t in si.iter() if local(t.tag) == "t"))
    rows = []
    for row in ET.fromstring(z.read(sheet)).iter():
        if local(row.tag) != "row":
            continue
        out = {}
        for c in row:
            if local(c.tag) != "c":
                continue
            ref = c.get("r", ""); col = 0
            for ch in re.match(r"[A-Z]+", ref).group(0):
                col = col * 26 + ord(ch) - 64
            v = next((x for x in c if local(x.tag) == "v"), None)
            isn = next((x for x in c if local(x.tag) == "is"), None)
            if c.get("t") == "s" and v is not None:
                val = shared[int(v.text)]
            elif c.get("t") == "inlineStr" and isn is not None:
                val = "".join(t.text or "" for t in isn.iter() if local(t.tag) == "t")
            elif v is not None:
                try:
                    val = float(v.text)
                except (TypeError, ValueError):
                    val = v.text
            else:
                continue
            out[col - 1] = val
        if out:
            rows.append([out.get(i, "") for i in range(max(out) + 1)])
    return rows


def main():
    codes = {c["code"] for c in json.load(open("data/indicators.json"))["countries"]}
    url = find_workbook()
    if not url:
        sys.exit("CPI workbook link not found; leaving cpi_series.csv untouched.")
    print("CPI workbook:", url)
    rows = read_sheet(get(url), SHEET)
    if not rows:
        sys.exit("CPI time-series sheet not found; leaving cpi_series.csv untouched.")
    hi = next(i for i, r in enumerate(rows) if any(str(x).strip().upper() == "ISO3" for x in r))
    head = [str(x).strip() for x in rows[hi]]
    iso = next(i for i, h in enumerate(head) if h.upper() == "ISO3")
    score_cols = {i: int(m.group(1)) for i, h in enumerate(head) if (m := re.fullmatch(r"CPI [Ss]core (\d{4})", h))}
    out = []
    for r in rows[hi + 1:]:
        if len(r) <= iso or r[iso] not in codes:
            continue
        for i, y in score_cols.items():
            if i < len(r) and isinstance(r[i], float) and y >= 2012:
                out.append([r[iso], "CPI.SCORE", y, round(r[i], 2)])
    if not out:
        sys.exit("No CPI rows parsed; leaving cpi_series.csv untouched.")
    out.sort(key=lambda r: (r[0], r[2]))
    with open("data/cpi_series.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n"); w.writerow(["country", "indicator", "year", "value"]); w.writerows(out)
    m = re.search(r"CPI(\d{4})_", url)
    json.dump({"source_url": url, "release": m.group(1) if m else None, "rows": len(out)}, open("data/cpi_meta.json", "w"), indent=2)
    print(f"Wrote {len(out)} CPI rows for {len({r[0] for r in out})} economies")


if __name__ == "__main__":
    main()
