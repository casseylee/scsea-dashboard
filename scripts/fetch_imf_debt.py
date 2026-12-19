"""Fetch general government gross debt (% of GDP) for the Southeast Asian economies
from the IMF World Economic Outlook database and write data/imf_series.csv in the
long format of series.csv (indicator IMF.GGXWDG_NGDP).

WDI's central government debt series (GC.DOD.TOTL.GD.ZS) is missing or stale for
most of the region, so the resilience index on the Economic potential tab uses
the WEO series instead. Only actual data are kept: years after each economy's
"latest actual annual data" year (IMF staff projections) are dropped.

fetch_wdi.py merges the output into series.csv. Standard library only.
"""
import csv, io, json, re, sys, time, urllib.request
from datetime import date

URL = "https://api.imf.org/external/sdmx/2.1/data/IMF.RES,WEO/{keys}.GGXWDG_NGDP.A?startPeriod=1990"
SEA = ["BRN", "KHM", "IDN", "LAO", "MYS", "MMR", "PHL", "SGP", "THA", "TLS", "VNM"]
HDR = {"User-Agent": "SEASC-dashboard-data-pipeline/1.0 (+https://seasc.org)",
       "Accept": "application/vnd.sdmx.data+csv;version=1.0.0"}


def fetch(url, tries=4):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HDR), timeout=180) as r:
                return r.read().decode("utf-8")
        except Exception as exc:
            print(f"  retry {k + 1}: {exc}")
            time.sleep(8 * (k + 1))
    raise RuntimeError("IMF WEO request failed")


def latest_year(s):
    """'2025' -> 2025; fiscal years such as 'FY2024/25' -> 2025 (the later calendar year,
    which WEO's calendar-year conversion weights most)."""
    m = re.fullmatch(r"(?:FY)?(\d{4})(?:/(\d{2}))?", (s or "").strip())
    if not m:
        return None
    return int(m.group(1)) + (1 if m.group(2) else 0)


def main():
    data = list(csv.DictReader(io.StringIO(fetch(URL.format(keys="+".join(SEA))))))
    out, latest, release = [], {}, None
    for r in data:
        la = latest_year(r.get("LATEST_ACTUAL_ANNUAL_DATA", ""))
        y = int(r["TIME_PERIOD"][:4])
        try:
            v = float(r["OBS_VALUE"])
        except (TypeError, ValueError):
            continue
        if la is None or y > la or v != v:
            continue
        latest[r["COUNTRY"]] = la
        release = release or (r.get("PUBLICATION_DATE") or "")[:10]
        out.append([r["COUNTRY"], "IMF.GGXWDG_NGDP", y, round(v, 3)])
    if len(out) < 100:
        sys.exit(f"Only {len(out)} WEO rows; leaving imf_series.csv untouched.")
    out.sort(key=lambda r: (r[0], r[2]))
    with open("data/imf_series.csv", "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n"); w.writerow(["country", "indicator", "year", "value"]); w.writerows(out)
    json.dump({"updated": date.today().isoformat(), "release": release, "latest_actual": latest, "rows": len(out)},
              open("data/imf_meta.json", "w"), indent=2)
    print(f"Wrote {len(out)} WEO debt rows; latest actual year by economy {latest}")


if __name__ == "__main__":
    main()
