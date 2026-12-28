# Crude Tanker Desk

We present a small simulated crude oil trading desk. Four tankers load oil at Galveston, Bonny (Nigeria) or Ras Tanura (Saudi Arabia), and deliver it to Rotterdam or Ningbo (China). Each day, every ship in port has to decide: load, sail, sell or wait?

This is an exploratory project. I built it to learn how commodity merchants think: how they earn money by moving oil from where it is cheap to where it is expensive, and what can go wrong while the ship is at sea. It is not a trading system, and no real trades were made.

The question behind it: **does a better price forecast help the desk make better decisions?**

![Dashboard with a map of the ships, the profit of each strategy, and what each ship is doing](dashboard.png)

*The dashboard, replaying the simulated desk over 2021 to 2023, the years used to build the model. It is set to "perfect hindsight", which knows every price in advance, so no real desk could match it. Prices are partly estimated. Map: [Natural Earth](https://www.naturalearthdata.com). Sea paths: [searoute-py](https://github.com/genthalili/searoute-py).*

## What's in the repo

```
CrudeTankerDesk/
├── desk/                      the model
│   ├── config.py              ports, ships and settings
│   ├── load_data.py           reads and checks the data
│   ├── real_prices.py         turns published prices into port prices
│   ├── trips.py               which trips each ship may make
│   ├── forecast.py            AR(1) and Kalman filter forecasts
│   ├── optimizer.py           plans the trips
│   ├── greedy.py              the simple rule to beat
│   ├── hedge.py               hedging with Brent futures
│   └── backtest.py            runs the desk day by day
├── data/
│   ├── dummy/                 simulated prices, 3 ports
│   ├── dummy_5y/              the same, 5 years
│   └── real/                  costs, distances and the price download script
├── notebooks/                 1 to 9, in the order the project was built
├── interactive/               builds the dashboard
├── results/                   saved runs on simulated prices
├── tests/
├── dashboard.png
└── requirements.txt
```

## Try the dashboard

**The quick way:** the dashboard with simulated prices is already in the repo. It is one file and needs no setup. Download the repo and open it in a browser:

```bash
git clone https://github.com/robjiakai/CrudeTankerDesk.git
cd CrudeTankerDesk
open interactive/dashboard.html      # on a Mac. Otherwise, double-click the file
```

Pick a strategy at the top, then press **Play** or drag the slider to move through the days.

**To build it yourself,** install the packages first:

```bash
python -m venv .venv
source .venv/bin/activate            # on Windows: .venv\Scripts\activate
pip install -r requirements.txt
python interactive/build_dashboard.py
```

**For the version with real prices,** as in the picture, you have to make the data yourself, because it isn't in the repo. This needs a full Gurobi licence (free for students and academics):

```bash
python data/real/download_prices.py                            # about 11 minutes
jupyter notebook notebooks/8_hedge_and_forecast_profit.ipynb   # run every cell, may take an hour or more
python interactive/build_dashboard.py real                     # 2021 to 2023
open interactive/dashboard_real.html
```

For the 2024 and 2025 test, run notebook 9 instead, then `python interactive/build_dashboard.py real_test`, which writes `dashboard_real_test.html`.

## Model

**1. Forecast the price gaps.** For each port, we look at the gap between its price and Brent futures. A Kalman filter splits that gap into three parts:

> gap = average of the past year + slow part + daily noise

The noise is ignored, and the slow part is expected to fade over time. So if a gap looks unusually wide today, the model expects it to shrink before a ship arrives.

**2. Plan the trips.** An optimizer, written in Gurobi, picks the most profitable plan for the next 120 days:

```math
\max \; \text{oil sales} - \text{oil purchases} - \text{trip costs} - \text{waiting costs} + \text{value of unsold oil at the end}
```

Every choice is a yes or no:

| Variable | Meaning |
|---|---|
| `x` | load and sail to a delivery port |
| `y` | sail empty to a loading port |
| `u` | sell the cargo |
| `h` | hold the cargo for a day |
| `w` | wait empty for a day |

There are two main rules. A ship can only act from where it is, and each port can load or unload one ship a day.

**3. Do only today's part, then repeat.** The next day the desk sees new prices and plans again. It never uses a later day's price to decide.

**4. Hedge.** For each barrel loaded, the desk sells one barrel of Brent futures, and buys it back when the cargo is sold. This removes much of the risk that oil prices fall during the trip.

## Data

All price sources are free and public, and run from March 2018 to December 2025.

| Used for | Source | Real or estimated? |
|---|---|---|
| Galveston (load) | WTI spot price, [EIA via FRED](https://fred.stlouisfed.org/series/DCOILWTICO) | Estimated: an Oklahoma price plus an assumed $1.00 to reach the coast |
| Bonny, Nigeria (load) | Bonny Light, [Central Bank of Nigeria](https://www.cbn.gov.ng/rates/DailyCrude.html) | Real, with gaps filled from Brent |
| Ras Tanura, Saudi Arabia (load) | Dubai and Brent futures, Yahoo Finance | Estimated: Dubai stands in for Arab Light |
| Rotterdam (deliver) | Brent spot price, [EIA via FRED](https://fred.stlouisfed.org/series/DCOILBRENTEU) | Real, but priced in the North Sea, not at Rotterdam |
| Ningbo, China (deliver) | Shanghai crude futures, [INE](https://www.ine.cn), converted at the [Federal Reserve's yuan rate](https://fred.stlouisfed.org/series/DEXCHUS) | Real, but for delivery a month or two later |
| Hedge | Brent futures, Yahoo Finance | Real, with the monthly contract change estimated |

Distances, fuel use, tolls and port fees come from public documents where we found them, and are assumed where we didn't. The full list is in [`data/real/README.md`](data/real/README.md).

The downloaded prices are not in this repo, because free to download does not always mean free to republish.

## Assumptions

We made many simplifications for this problem setting. The main ones:

- **All oil is the same.** In reality, grades differ in quality and price.
- **The ships are free.** We charge for fuel, tolls and port fees, but not for rent, crew or insurance.
- **Our trades don't move prices.**
- **Trips always take the planned time,** with no storms or queues at port.
- **Fuel costs $600 a tonne** in every year.
- **The Suez Canal is always open,** although many tankers avoided it from December 2023.
- **The fleet is fixed:** two ships of 2 million barrels and two of 1 million. Only the smaller ones may use Suez.

## Results and takeaways

We made our modelling choices on 2021 to 2023, then ran the desk once on 2024 and 2025. Every strategy uses the same ships, prices and costs.

| Strategy | How it decides | Simulated profit | Range over 8 start dates |
|---|---|---|---|
| **Optimizer + Kalman filter** | plans with the forecast above | **$98M** | $59M to $98M |
| Optimizer, no forecast | assumes prices stay where they are | $30M | -$16M to $30M |
| Greedy rule | takes the best-looking next trip | $25M | -$38M to $25M |
| Optimizer + AR(1) | plans with a simpler forecast | $22M | $3M to $28M |
| *Perfect hindsight* | *knows every price in advance* | *$276M* | *$221M to $276M* |

*Hedged profit over two years, starting 1 January 2024, before any ship rent. Best read as a comparison between strategies, not as money a real desk would have made. These saved runs were solved with HiGHS, a free solver, in place of Gurobi.*

**What we learned**

- **Knowing which trips to skip mattered most.** The Kalman desk only ever sailed from Galveston to Rotterdam. Greedy and the no-forecast optimizer also chased Ningbo and Ras Tanura when those looked good, and lost money there on average.
- **A simple rule gets much of the way.** Keeping the greedy rule on that one route gave $49M on average over the 8 start dates, against $76M for Kalman. We checked this after seeing the results, so it is an explanation and not a fair test.
- **Hedging made profit steadier.** It cut the Kalman desk's month-to-month swings by about half.
- **The margin is thin.** The Kalman desk made about $1.20 a barrel, which is close to the $1.00 we assumed for getting oil to the coast. Paying for the ships could wipe it out.
- **It is one test,** on two years and mostly one route. It doesn't show that this would work in the future.

My main takeaway is that a price gap on a screen is not yet a profit. It has to cover the trip, and still be there when the ship arrives.

The full test is in [`notebooks/9_out_of_sample.ipynb`](notebooks/9_out_of_sample.ipynb).
