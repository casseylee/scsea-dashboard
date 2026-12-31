# SEASC: Southeast Asia Structural Change Observatory

Public dashboard at [seasc.org](https://seasc.org), part of the ISEAS – Yusof Ishak Institute project *Monitoring and Assessing Structural Change in Southeast Asia* (Regional Economic Studies Programme).
A static site served by GitHub Pages: no server, no database, no build step.

## What is in this repository

| File | Role |
|---|---|
| `index.html` | The whole website: tabs, charts, filters, CSV download. |
| `data/indicators.json` | Catalogue of countries and indicators. Add a row here to add an indicator. |
| `data/series.csv` | All time series, long format `country,indicator,year,value`. Rebuilt by the *Update indicators* workflow. |
| `data/manual_series.csv` | Series from non-World Bank sources (Comtrade, V-Dem, IFR, hand-coded). Kept on every rebuild. |
| `data/events.json` | Event annotations (date, countries, type, sub-module, tags, title, body, source, author). Overwritten by the *Update events* workflow. |
| `data/meta.json` | Last-updated date and a flag for sample data. |
| `scripts/fetch_wdi.py` | Pulls every indicator whose `source` is `WDI` from the World Bank API. |
| `scripts/breaks.py` | Structural-break tests (Bai–Perron, Chow at 1998/2009/2020, Zivot–Andrews, CUSUM) on every series; writes `data/breaks.json` and `data/breaks.csv`. |
| `scripts/turning_points.py` | Speed of change of every indicator, growth turning points and how external shocks interact with internal conditions; writes `data/turning_points.json` (Speed and turning points panel) and caches world growth (IMF WEO) and real commodity prices (World Bank Pink Sheet) in `data/tp_external.csv`. Runs in the monthly Update indicators workflow. |
| `scripts/sector_growth.py` | Contributions of agriculture, manufacturing, other industry and services to GDP growth, and how fast sector shares of output and jobs change; writes `data/sector_growth.json` and a CSV. Runs after `turning_points.py` in the monthly Update indicators workflow. |
| `scripts/recessions.py` | Whether sector shares of jobs and output leave their earlier path when GDP falls, and whether they come back, with a randomised-date test; writes `data/recessions.json` (Recessions & structure page). Runs after `crisis.py` in the monthly Update indicators workflow. |
| `scripts/growth_breaks.py` | Breaks in average GDP growth and how long each lasted, and which structural variables (by speed) go with upward and downward breaks; writes `data/growth_breaks.json` and two CSVs. Runs after `turning_points.py` in the monthly Update indicators workflow. |
| `scripts/expectations.py` | Past IMF growth forecasts against outcomes: persistent misses, what was expected before each growth break, speed of revision; adds each new WEO edition to `data/weo_vintages.csv` (built once by `scripts/build_weo_vintages.py`) and writes `data/expectations.json` |
| `scripts/expectations_investment.py` | Whether upgrades to IMF growth forecasts come before stronger domestic investment or FDI, and whether over-predicted growth goes with later falls in investment; writes `data/expectations_investment.json`. Runs after `expectations.py` in the monthly Update indicators workflow. |
| `scripts/growth_stress.py` | Experimental growth stress gauge: equal-weighted vulnerability score by economy and year, and its track record against past downward growth breaks; writes `data/growth_stress.json` and a CSV, and adds each year's reading once to `data/growth_stress_log.csv` (frozen formula, never revised; delete nothing there). Runs after `growth_breaks.py`, `turning_points.py` and `crisis.py` in the monthly Update indicators workflow. |
| `scripts/growth_stress_world.py` | One-off test of the unchanged stress gauge on economies outside Southeast Asia, following `data/growth_stress_protocol.md`; writes `data/growth_stress_world.json` and a CSV. Run by hand, not in a workflow. |
| `scripts/fetch_hf.py`, `scripts/hf_breaks.py` | Quarterly break tests for fast indicators: quarterly real GDP, monthly trade, prices and exchange rates (IMF) and quarterly private credit (BIS) in `data/hf_raw.csv`; seasonality test and STL adjustment, one-off shocks, Bai–Perron mean breaks and an end-of-sample check, written to `data/hf_breaks.json` and `data/hf_q.csv`. `disasters.py` reads `hf_q.csv` for the quarterly disaster estimates. Workflow `update-hf.yml`, 12th of each month. |
| `data/breaks_review.csv` | Analysts' verdicts on Bai–Perron flags: `confirmed` (solid line on charts) or `rejected` (hidden). |
| `scripts/write_events.py` | Turns the spreadsheet's Events table into `events.json` (approved rows only). |
| `.github/workflows/update-indicators.yml` | Runs the fetch on the 1st of each month, or by hand. |
| `.github/workflows/update-events.yml` | Runs when Power Automate sends the `update-events` signal. |
| `scripts/fetch_wgi.py` | Worldwide Governance Indicators (World Bank, CC BY 4.0) from the full WGI workbook on worldbank.org. Writes `data/wgi_series.csv` and `data/wgi_meta.json`; `fetch_wdi.py` merges them into `series.csv`. Runs in the monthly Update indicators workflow. |
| `scripts/fetch_pwt.py` | Penn World Table 11.0 (CC BY 4.0): growth accounting (`data/growth_accounting.csv`, `_meta.json`) and the labour share of income (`data/pwt_series.csv`, only years PWT flags as based on data; no assumed values), merged into `series.csv` by `fetch_wdi.py`. Runs in the quarterly Update growth accounting workflow. |
| `scripts/fetch_cpi.py` | Corruption Perceptions Index (Transparency International, CC BY 4.0), 2012 onward, from the latest CPI results workbook. Writes `data/cpi_series.csv` and `data/cpi_meta.json`; merged into `series.csv` by `fetch_wdi.py`. |
| `scripts/fetch_external.py` | External drivers (External drivers tab): partner economies (IMF WEO, World Bank), FDI by source (IMF DIP), financial conditions (Federal Reserve H.15, BIS, IMF commodity prices) and climate exposure (ND-GAIN, INFORM). Writes `data/ext_*.csv`, `data/ext_meta.json` and `data/climate_series.csv`, and merges the climate series into `series.csv`. |
| `.github/workflows/update-external.yml` | Runs `fetch_external.py` and the break tests on the 10th of each month, or by hand. |

## Two update paths

1. **Headline indicators** (monthly, automatic): GitHub Action → World Bank API → `series.csv` → break tests → site.
2. **Event annotations** (hourly, from the spreadsheet): Excel `Events` table in SharePoint → Power Automate →
   `update-events` signal → GitHub Action → `events.json` → site.

## Adding an indicator

* **World Bank indicator:** add a row to `data/indicators.json` with its WDI code and `"source": "WDI"`, then run
  *Actions → Update indicators → Run workflow*.
* **Other source:** add the row with your own `id` and source name, and add its values to `data/manual_series.csv`.

## Reviewing structural-break flags

The break tests are automated flags, not findings. To record a verdict, edit `data/breaks_review.csv` on GitHub
(pencil icon) and add a row, for example:

```
MYS,NV.IND.MANF.ZS,2008,confirmed,C. Lee,2026-12-17,GFC; matches export collapse
```

`break_year` is the first year of the new regime, as shown on the *Structural breaks* tab. Confirmed breaks are drawn
as solid lines, unreviewed ones dashed, rejected ones hidden. Avoid commas inside the note.

## Previewing locally

```
python3 -m http.server
```
then open http://localhost:8000. (Opening `index.html` directly from disk will not load the data files.)

## Note on the gated layer

GitHub Pages sites are public. Do not commit firm-level or restricted data to this repository.
The gated government layer described in the proposal needs a host with log-in (e.g. the institute's IT hosting).
