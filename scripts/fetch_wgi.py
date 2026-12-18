"""Fetch the Worldwide Governance Indicators (World Bank, CC BY 4.0) and write
data/wgi_series.csv in the long format of series.csv.

The WGI are not in the World Bank's WDI API, so the full dataset workbook is
downloaded from the WGI page on www.worldbank.org (its file name carries the
release year, so the link is read from the page). One sheet per dimension;
the "Governance estimate (approx. -2.5 to +2.5)" column is used.
fetch_wdi.py merges the output into series.csv. Needs openpyxl.
"""
import csv, io, json, re, sys, urllib.request

PAGE = "https://www.worldbank.org/en/publication/worldwide-governance-indicators"
BASE = "https://www.worldbank.org"
DIMS = {"va": "WGI.VA", "pv": "WGI.PV", "ge": "WGI.GE", "rq": "WGI.RQ", "rl": "WGI.RL", "cc": "WGI.CC"}
UA = {"User-Agent": "Mozilla/5.0 (compatible; SEASC data pipeline)"}


def get(url, timeout=180):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def main():
    import openpyxl
    codes = {c["code"] for c in json.load(open("data/indicators.json"))["countries"]}
    html = get(PAGE).decode("utf-8", "replace")
    links = re.findall(r'href="([^"]*wgidataset[^"]*\.xlsx)"', html, re.I)
    if not links:
        sys.exit("WGI dataset link not found on the WGI page; leaving wgi_series.csv untouched.")
    url = links[0] if links[0].startswith("http") else BASE + links[0]
    print("WGI workbook:", url)
    wb = openpyxl.load_workbook(io.BytesIO(get(url)), read_only=True, data_only=True)
    rows = []
    for sheet, ind in DIMS.items():
        ws = wb[sheet]
        it = ws.iter_rows(values_only=True)
        head = [str(h or "") for h in next(it)]
        ci = head.index("Economy (code)"); yi = head.index("Year")
        ei = next(i for i, h in enumerate(head) if h.startswith("Governance estimate"))
        n = 0
        for r in it:
            if r[ci] in codes and isinstance(r[ei], (int, float)):
                rows.append([r[ci], ind, int(r[yi]), round(float(r[ei]), 4)]); n += 1
        print(f"{ind}: {n} observations")
    if not rows:
        sys.exit("No WGI rows parsed; leaving wgi_series.csv untouched.")
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    with open("data/wgi_series.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n"); w.writerow(["country", "indicator", "year", "value"]); w.writerows(rows)
    m = re.search(r"(20\d\d)", url.rsplit("/", 1)[-1])
    json.dump({"source_url": url, "release": m.group(1) if m else None, "rows": len(rows)}, open("data/wgi_meta.json", "w"), indent=2)
    print(f"Wrote {len(rows)} rows")


if __name__ == "__main__":
    main()
