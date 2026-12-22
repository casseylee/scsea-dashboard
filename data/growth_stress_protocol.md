# Growth stress gauge: rules for testing it on data it has not seen

Written on 22 December 2026, before any data for economies outside Southeast Asia were downloaded or any result was seen. The commit that adds this file comes before the commit that adds the results.

## Why

The gauge was built and tested on the same Southeast Asian history. Its weights are not fitted, but its measures and final version were chosen by people who knew that history. Two tests answer this: economies outside the region, now, and the region's own future.

## Part A. Economies outside Southeast Asia

**Economies.** Every economy in the World Bank list (not aggregates) except the eleven in Southeast Asia, with a population of at least 1 million in the latest year and at least 40 years of real GDP growth in WDI. None is removed afterwards for any reason.

**Index, unchanged.** The same eight measures, equal weights, minimum of three, cap of three standard deviations and 50% cap on inflation as `scripts/growth_stress.py`. The yardstick is also the published one: each value is compared with the mean and spread of the *Southeast Asian* values up to that year, and the alarm line is the published Southeast Asian line for that year. Nothing is re-estimated. Credit is WDI bank credit throughout; public debt is IMF WEO.

**Event.** The same downward Bai-Perron break in average growth (at least five years apart, zero to five breaks, BIC) starting within three years. Years from 1975. The break year and the two years after are left out.

**Main result.** AUC: the chance that a pre-break year scores higher than a calm year (0.5 = coin toss).

**Pass mark.**

| Verdict | Condition |
| --- | --- |
| Pass | AUC of at least 0.70, and both conditions below |
| Weak | AUC below 0.70, but both conditions below hold |
| Fail | either condition below does not hold |

1. The lower end of the 95% interval, from 2,000 resamples of whole economies, is above 0.5.
2. The AUC is above the 95th percentile of 200 runs on simulated growth with no breaks (each economy's own mean, spread and persistence) and the real scores.

**Also reported, whatever they show, but not used for the verdict:** how often a break follows an alarm and a non-alarm year; breaks caught and missed; the downward turning points as the event; the index re-standardised on the outside economies; high-income and other economies separately (World Bank groups today); the ranking of years within each economy only; without breaks in 2008-2010 and from 2020; scores one year older.

## Part B. The future

**Frozen formula.** Version 1 is the formula in `scripts/growth_stress.py` on 22 December 2026. Any change to it starts a new version with its own record; version 1 rows stay.

**Record.** `data/growth_stress_log.csv`. The reading for year Y is recorded once, at the first data update on or after 1 December of year Y+1, and is never revised, even when the data are. The first is the reading for 2025.

**Outcome.** A downward break starting in Y+1 to Y+3, by the same dating method. A break needs five years of growth from its first year to be dated, so the outcome of the reading for Y is settled when growth data for Y+7 are in: about 2033 for the first reading. All readings count, including quiet ones.
