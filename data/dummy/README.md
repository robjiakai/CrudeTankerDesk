# Dummy data

**Nothing here is real.** Prices are simulated. Distances, fuel, dues and port days are rough assumptions that nobody has looked up.

To change a number, edit `make_dummy.py` and run `python data/dummy/make_dummy.py`. Edits made directly in the CSV files are lost on the next run.

| File | One row per | Columns |
|---|---|---|
| `ports.csv` | port | `role` (load or deliver), `lat`, `lon`, `dues_usd` per call, `ships_per_day` |
| `routes.csv` | direction of a route | `via` (canal or strait, or none), `nautical_miles`, `sea_days`, `port_days` (loading plus unloading), `toll_usd` |
| `ship_classes.csv` | ship class | fuel cost per day: loaded, empty, idle |
| `passages.csv` | ship class and canal | whether it fits, `loaded` and `empty` |
| `prices.csv` | day and port | `price_usd_per_bbl`, `kind` (simulated) |
| `futures.csv` | day | `price_usd_per_bbl` of the shared oil price, `kind` (simulated). Used only to work out hedged profit |

Travel days are `sea_days + port_days`, and a trip's fuel is `sea_days` times the class's fuel cost per day.
