# MASC-SEA Dashboard

Public dashboard for **Monitoring and Assessing Structural Change in Southeast Asia** (ISEAS – Yusof Ishak Institute).
A static site served by GitHub Pages: no server, no database, no build step.

## What is in this repository

| File | Role |
|---|---|
| `index.html` | The whole website: tabs, charts, filters, CSV download. |
| `data/indicators.json` | Catalogue of countries and indicators. Add a row here to add an indicator. |
| `data/series.csv` | All time series, long format `country,indicator,year,value`. Rebuilt by the *Update indicators* workflow. |
| `data/manual_series.csv` | Series from non-World Bank sources (Comtrade, V-Dem, IFR, hand-coded). Kept on every rebuild. |
| `data/events.json` | Event annotations. Overwritten by the *Update events* workflow. |
| `data/meta.json` | Last-updated date and a flag for sample data. |
| `scripts/fetch_wdi.py` | Pulls every indicator whose `source` is `WDI` from the World Bank API. |
| `scripts/write_events.py` | Turns the spreadsheet's Events table into `events.json` (approved rows only). |
| `.github/workflows/update-indicators.yml` | Runs the fetch on the 1st of each month, or by hand. |
| `.github/workflows/update-events.yml` | Runs when Power Automate sends the `update-events` signal. |

## Two update paths

1. **Headline indicators** (monthly, automatic): GitHub Action → World Bank API → `series.csv` → site.
2. **Event annotations** (hourly, from the spreadsheet): Excel `Events` table in SharePoint → Power Automate →
   `update-events` signal → GitHub Action → `events.json` → site.

## Adding an indicator

* **World Bank indicator:** add a row to `data/indicators.json` with its WDI code and `"source": "WDI"`, then run
  *Actions → Update indicators → Run workflow*.
* **Other source:** add the row with your own `id` and source name, and add its values to `data/manual_series.csv`.

## Previewing locally

```
python3 -m http.server
```
then open http://localhost:8000. (Opening `index.html` directly from disk will not load the data files.)

## Note on the gated layer

GitHub Pages sites are public. Do not commit firm-level or restricted data to this repository.
The gated government layer described in the proposal needs a host with log-in (e.g. the institute's IT hosting).
