# Real data

One full setup: load at Galveston, Bonny or Ras Tanura, deliver to Rotterdam or Ningbo, with 2 VLCCs and 2 Suezmaxes (`REAL_PORTS` and `REAL_FLEET` in `desk/config.py`). Free sources only, 2018-03-26 to 2025-12-31. **The prices are not in the repo**, because free to download does not mean free to republish. To get them, about 11 minutes:

```
python data/real/download_prices.py
```

| File | In the repo? | What it holds |
|---|---|---|
| `download_prices.py` | yes | fetches the published prices |
| `series_prices.csv` | **no** | every published price, untouched |
| `port_prices.csv` | yes | which port uses which series, what is added, and whether that makes it `real` or `estimated` |
| `make_costs.py` | yes | every cost and distance, marked sourced or assumed. Run it after changing one |
| `ports.csv`, `dues.csv`, `routes.csv`, `ship_classes.csv`, `passages.csv` | yes | written by `make_costs.py` |

There is no `prices.csv` or `futures.csv`. `load_tables("data/real")` works them out with `desk/real_prices.py`, so a change in `port_prices.csv` counts straight away.

## What each price is

| Port | Series | Known problem |
|---|---|---|
| Galveston, **estimated** | WTI spot at Cushing, plus 1.00 | WTI is priced inland, in Oklahoma. The 1.00 is ASSUMED, see below |
| Bonny, real | Bonny Light's daily price from Nigeria's central bank | Has holes and typos, see below. Days without a good price are estimated from Brent and marked `filled` |
| Ras Tanura, **estimated** | Brent futures, plus Dubai futures' difference from them at the start of the month | **Dubai stands in for Arab Light.** The daily moves are Brent's |
| Rotterdam, real | Brent spot | A stand-in: Brent as loaded in the North Sea, not delivered to Rotterdam |
| Ningbo, real | Shanghai crude futures, most traded month, in dollars at the day's Federal Reserve rate | For delivery one to two months later, usually. Settles about half a day before New York |
| The hedge | Brent futures, first contract month | Jumps when the month changes. Flagged in the `roll` column, not removed |

Crude quality is ignored: WTI, Brent and Bonny Light are light and sweet, Arab Light and Shanghai are medium and sour.

**Bonny Light** is cleaned by comparing it with Brent spot (`clean_and_fill` in `desk/real_prices.py`), looking only backwards:
- A price more than $12 from its usual difference is dropped as a typo. The usual difference is the median of the last 10 published days. The $12 is ASSUMED, picked on the years before 2024. It drops four days: 27 and 31 December 2018, 26 November 2020 and 28 December 2022, when the bank's list has $28 against $82 for Brent.
- Those days, and days the bank skipped, use Brent spot plus the usual difference. That is 61 trading days in 2019, mostly an 82-day hole from 17 May, 21 in 2018, and 5 to 8 in other years.
- Two dates are listed twice. The later entry is kept.
- The bank posts late: on 27 December 2026 its list stopped at 11 December. The desk assumes that a trader sees each day's price that evening from a paid service.

**Dubai futures are read once a month.** The contract seems to pay out on the month's average (inferred from the prices, not confirmed in its rules), so its price nearly stops moving late in the month. Its difference from Brent futures is taken on the second trading day and kept until the next month's. Against the IMF's monthly Dubai average, March 2018 to December 2023, this misses by $0.83 typically, against $2.70 for the earlier method of last month's average.

Brent *futures* are the base here, not Brent spot, because the difference is measured against futures. Spot was up to $7 above futures in 2022, and adding the difference to spot missed by $2.46.

The gap of Ras Tanura over the hedge is therefore flat within a month, so a daily gap forecast has nothing to learn there.

**Why Dubai and not Arab Light.** Arab Light's price is in OPEC's monthly reports, but OPEC's site refuses downloads from a script, and no other complete free list was found. Dubai is a similar Gulf crude, a little heavier and more sour, so Arab Light would usually cost somewhat more.

**The Galveston amount.** `add_usd` in `port_prices.csv` is the one number to change. WTI at Houston averaged 4.50 above Cushing in 2019 and 0.80 from June to September 2020, and was 6.00 *below* it on 30 March 2020 [9]. It was 0.75 above on 24 December 2025 [10]. A pipeline from Cushing to the coast charged 0.62 to 2.06 in August 2023 [11]. So 1.00 fits from mid 2020 on, and is much too low for 2018 and 2019. Test 0.75 and 4.50.

**Closed days** keep the last published price, never a later one. The `filled` column marks them.

## What stays assumed

- Fuel at $600 a tonne in every year
- A Suezmax burns 58 tonnes a day loaded and 44 empty. ESTIMATED as 54/65 of a VLCC, from the Baltic Exchange's CO2 figures. 7 a day when idle and 165 to unload are ASSUMED
- **Suez toll for a Suezmax: $406,000 loaded, $345,000 empty.** The rates are the 2024 ones [13], used for every year. 78,000 canal tons is the middle of a sourced range [12], and 1.33 dollars per SDR is ASSUMED
- **Suez is open every day.** Many tankers avoided it from December 2023 because of attacks in the Red Sea, so the test years make Suez look easier than it was. Extra insurance is not included
- Suezmaxes don't use Panama, loaded or empty. Sources disagree on a loaded one, and the toll is not confirmed
- Lightering at $0.50 a barrel, inside a sourced range of 0.35 to 0.75
- Ras Tanura port charges: $100,000 for a VLCC, $60,000 for a Suezmax. No figure found
- Bonny: ship dues of $1.28 per gross ton [14], from 2019. No other harbour charges
- Pilots, tugs and berth in Ningbo: $150,000 for a VLCC, $100,000 for a Suezmax
- Gross and net tons of both ships, 1.10 dollars per euro and 7 yuan per dollar, for the dues
- No pilots or tugs in Rotterdam, and no other port charges in Galveston
- 10 days to load off Galveston. The source is from 2018, for a VLCC. A Suezmax should be quicker, but no figure was found
- 2 days to load at Bonny, the same as Ras Tanura
- One ship a day at each port

The dues also include the fuel burned in port, because the desk charges fuel only for days at sea. All port days are on the loaded trip.

## Sources

1. Baltic Exchange, [VLCC calculation](https://www.balticexchange.com/content/dam/balticexchange/consumer/data-services-/historicalcircular_docs/TD3C-TCE_Calculation_Process_0717.pdf), 2017
2. Ship & Bunker, [average fuel prices](https://shipandbunker.com/news/world/223373-analysis-average-vlsfo-bunker-prices-at-key-ports-fall-20-in-2025)
3. Baltic Exchange, [route distances](https://emissions.balticexchange.com/content/dam/balticexchange/esg/documents/EEOI%20Comparison%20with%20Baltic%20Tanker%20Routes%20(V7).pdf)
4. S&P Global, [loading VLCCs in the US Gulf](https://www.spglobal.com/energy/en/news-research/blog/crude-oil/072318-the-vlcc-race-us-midstream-companies-plan-to-export-more-oil-faster), 2018
5. Columbia Center on Global Energy Policy, [Gulf of Mexico congestion](https://www.energypolicy.columbia.edu/sites/default/files/pictures/GulfofMexCongestionRisk_CGEP_commentary.pdf)
6. Port of Rotterdam, [2025 tariff](https://portofrotterdam.com/sites/default/files/2024-12/General%20Terms%20and%20Condition%202025.pdf)
7. China's [Vessel Tonnage Tax Law](https://faolex.fao.org/docs/pdf/chn172978.pdf), preferential 30-day rate, in Chinese
8. Seatrade, [Suez toll for empty VLCCs](https://www.seatrade-maritime.com/ship-operations/new-suez-canal-toll-could-save-vlcc-s-70-000-as-authority-looks-to-boost-traffic), 2016
9. CME Group, [the WTI Houston benchmark](https://www.cmegroup.com/education/articles-and-reports/the-recovery-of-exports-a-review-of-the-wti-houston-benchmark)
10. Argus, [sample issue](https://view.argusmedia.com/rs/584-BUW-606/images/Argus_Crude%20_2025_12_24.pdf)
11. TC Energy, [Marketlink rates](https://www.tcenergy.com/siteassets/pdfs/oils-and-liquids/marketlink-shipper-info/ferc/tce-ferc-3.13.0-marketlink-rate-schedule.pdf)
12. Leth Agencies, [canal tons by ship type](https://lethagencies.com/1078)
13. Kanoo Shipping, [Suez tolls from January 2024](https://www.kanooshipping.com/storage/uploads/circulars/1697703461_SUEZ%20CANAL%20-%20REVISED%20TOLL%20FEE%20-%20Circular%207%202023%20-%201.pdf)
14. Nigerian Ports Authority, [2019 tariff](https://nigerianports.gov.ng/wp-content/uploads/2020/09/2019_TARIFF.pdf)

Prices: [Central Bank of Nigeria](https://www.cbn.gov.ng/rates/DailyCrude.html), U.S. Energy Information Administration and Federal Reserve, both through [FRED](https://fred.stlouisfed.org), [Shanghai International Energy Exchange](https://www.ine.cn), and Yahoo Finance.
