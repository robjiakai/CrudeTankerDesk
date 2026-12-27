# Dashboard

A replay of saved results: ships on a map, profit over time, and port prices with each trade marked. There are two pages, each one file that needs no server or internet:

- **`dashboard.html`: simulated prices.** Costs and distances are rough assumptions. This is the one to share.
- **`dashboard_real.html`: real and estimated prices, not in the repo.** The page holds the prices, and some may not be republished. `.gitignore` skips every file in this folder with `real` in its name, so screenshots of it need `real` in their name too.

To rebuild it after the results change, from the project folder:
```
python -m desk.backtest data/dummy_5y        # runs the strategies, needs the full Gurobi licence
python interactive/build_dashboard.py        # only reads files
```
`python interactive/build_dashboard.py dummy` does the same for `results/dummy`.

For the real page, which takes no solver and about 10 seconds:
```
python interactive/build_dashboard.py real
```
It shows the 2021 to 2023 runs that notebook 8 saved, under three hedges. To show another run, save it the way notebook 8 does and change `RUN` at the top of `saved_runs.py`. The test years (2024 on) stay off the page until `SHOW_TEST_YEARS` there is `True`.

## Files, in the order to read them
| File | What it does |
|---|---|
| `build_dashboard.py` | reads the CSV files, turns them into rows, draws the map and charts, writes the page |
| `saved_runs.py` | real page only: picks the run, works out the ships' places from the trades, scores the hedges |
| `positions.py` | turns "left on day 3, free on day 57" into a place on the map for each day |
| `replay.js` | when the day, strategy or a switch changes, picks which rows to show |
| `page.html` | where everything sits on the page, and the styling |
| `make_routes.py` | works out the sea paths. Run it with `data/real`, which has every route, and only after adding a port or a route |
| `map_data/` | the coastline and the saved sea paths |

## Simplifications in the drawing
- A ship moves evenly along its path for the whole trip, including the days counted for loading and unloading.
- Ships are drawn beside the path, each in its own lane, so two on the same route can both be seen. Near a coast or a canal that can put them on land.
- On the real page the Suezmaxes have a smaller hull.
- The paths are for drawing only. The desk uses the miles and days in `routes.csv`.

## Credits
- **Coastline:** [Natural Earth](https://www.naturalearthdata.com), 1:110m land, public domain, from [nvkelso/natural-earth-vector](https://github.com/nvkelso/natural-earth-vector).
- **Sea paths:** made with [searoute-py](https://github.com/genthalili/searoute-py) by Gent Halili (code under Apache 2.0). Its shipping network is based on [Eurostat's SeaRoute](https://github.com/eurostat/searoute) (EUPL 1.2) and the Oak Ridge National Laboratory Global Shipping Lane Network. The licence of the network data itself is not stated clearly.
- **Charts:** [Bokeh](https://bokeh.org), BSD 3-Clause, included in `dashboard.html`.
