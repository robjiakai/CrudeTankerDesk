# Dashboard

A replay of saved results: ships on a map, profit over time, and port prices with each trade marked. **The prices are simulated, and the costs and distances are rough assumptions.**

Open `dashboard.html` in a browser. It is one file and needs no server or internet.

To rebuild it after the results change, from the project folder:
```
python -m desk.backtest data/dummy_5y        # runs the strategies, needs the full Gurobi licence
python interactive/build_dashboard.py        # only reads files
```
`python interactive/build_dashboard.py dummy` does the same for `results/dummy`.

## Files, in the order to read them
| File | What it does |
|---|---|
| `build_dashboard.py` | reads the CSV files, turns them into rows, draws the map and charts, writes the page |
| `positions.py` | turns "left on day 3, free on day 57" into a place on the map for each day |
| `replay.js` | when the day, strategy or a switch changes, picks which rows to show |
| `page.html` | where everything sits on the page, and the styling |
| `make_routes.py` | works out the sea paths. Run it again only after adding a port or a route |
| `map_data/` | the coastline and the saved sea paths |

## Simplifications in the drawing
- A ship moves evenly along its path for the whole trip, including the days counted for loading and unloading.
- Ships are drawn beside the path, each in its own lane, so two on the same route can both be seen.
- The paths are for drawing only. The desk uses the miles and days in `routes.csv`.

## Credits
- **Coastline:** [Natural Earth](https://www.naturalearthdata.com), 1:110m land, public domain, from [nvkelso/natural-earth-vector](https://github.com/nvkelso/natural-earth-vector).
- **Sea paths:** made with [searoute-py](https://github.com/genthalili/searoute-py) by Gent Halili (code under Apache 2.0). Its shipping network is based on [Eurostat's SeaRoute](https://github.com/eurostat/searoute) (EUPL 1.2) and the Oak Ridge National Laboratory Global Shipping Lane Network. The licence of the network data itself is not stated clearly.
- **Charts:** [Bokeh](https://bokeh.org), BSD 3-Clause, included in `dashboard.html`.
