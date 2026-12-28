"""Turn saved runs on real prices into the tables the dashboard needs.

Notebooks 8 and 9 saved each run's trades and daily profit. This file adds the two things
the page is missing:
    ships    where each ship was each day, worked out again from the trades
    hedges   the same trips scored with no hedge, one for one, and fitted ratios

Each real page has a line in RUNS. To show another run, save its trades and profit the
way notebook 8 does and add a line. A run can only show days from the split date on if
its line has test_years True, so the test years can't appear by accident.
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))   # so that desk can be imported from this folder

from desk.hedge import fit_hedge_ratios, score_hedge, without_roll_jumps
from desk.load_data import load_tables, prices_before, training_tables

DATA = "data/real"
RUNS = {   # name of the page: the saved run it shows
    "real": {"folder": "results/real/notebook_8", "test": "three years", "start": "2021-01-01", "test_years": False},
    "real_test": {"folder": "results/real/notebook_9", "test": "test years", "start": "2024-01-01", "test_years": True},
}

# The name of each run in the saved files, and its short name in build_dashboard.py
RUN_NAMES = {"greedy": "greedy", "optimizer, flat": "optimizer", "optimizer, AR(1)": "optimizer_ar1",
             "optimizer, Kalman": "optimizer_kalman", "hindsight": "hindsight"}

# The same choices as in notebooks 8 and 9
TRIP_DAYS = {"Rotterdam": 31, "Ningbo": 65}   # from Galveston, for fitting the ratios
HEDGE_COST = 0.05                             # ASSUMED, USD per barrel of futures
HEDGES = {"none": "No hedge", "one": "One for one", "ratios": "Fitted ratios"}


def read_real(page):
    """Return the tables of data/real with trades, ships and profit for the run in RUNS[page].

    profit has one column per hedge: none_usd, one_usd and ratios_usd.
    """
    chosen = RUNS[page]
    tables = load_tables(DATA) if chosen["test_years"] else training_tables(DATA)
    trades, profit = [read_run(chosen, name) for name in ["trades", "profit"]]
    if profit["date"].max() > tables["prices"]["date"].max():
        raise ValueError(f"The run goes to {profit['date'].max():%Y-%m-%d}, into the test years. "
                         "Set its test_years to True in saved_runs.py if that is what you want")

    days = pd.DatetimeIndex(profit["date"].unique())
    hedges = hedge_choices(tables["prices"], tables["futures"], days.year.unique())
    scored, ships = [], []
    for strategy, rows in profit.groupby("strategy", sort=False):
        run = {"trades": trades[trades["strategy"] == strategy].reset_index(drop=True),
               "profit": rows.reset_index(drop=True)}
        for hedge, settings in hedges.items():
            rows = rows.assign(**{f"{hedge}_usd": score_hedge(run, **settings)["profit"]["hedged_profit_usd"].to_numpy()})
        scored.append(rows)
        ships.append(ships_from_trades(run["trades"], tables["fleet"], tables["routes"], days).assign(strategy=strategy))
    return {**tables, "trades": trades, "profit": pd.concat(scored), "ships": pd.concat(ships)}


def read_run(chosen, name):
    """The rows of trades.csv or profit.csv that belong to one line of RUNS, with the short strategy names."""
    path = ROOT / chosen["folder"] / f"{name}.csv"
    if not path.exists():
        raise FileNotFoundError(f"Missing {path}. The notebook with that number makes it")
    table = pd.read_csv(path, parse_dates=["date"])
    table = table[(table["test"] == chosen["test"]) & (table["start"] == chosen["start"])]
    return table.assign(strategy=table["run"].map(RUN_NAMES))


def hedge_choices(prices, futures, years):
    """Return {hedge: settings for score_hedge}. A year's ratios are fitted on the days before that year."""
    spot = prices[prices["port"] == "Rotterdam"].set_index("date")["price_usd_per_bbl"]   # Rotterdam's price is Brent spot
    price = without_roll_jumps(futures, spot)
    smooth = futures.assign(price_usd_per_bbl=futures["date"].map(price))
    ratios = {year: fit_hedge_ratios(prices_before(prices, f"{year}-01-01"), prices_before(smooth, f"{year}-01-01"), TRIP_DAYS)
              for year in years}
    return {"none": dict(price=price, ratio=lambda port, day: 0),
            "one": dict(price=price, ratio=lambda port, day: 1, cost=HEDGE_COST),
            "ratios": dict(price=price, ratio=lambda port, day: ratios[day.year][port], cost=HEDGE_COST)}


def ships_from_trades(trades, fleet, routes, days):
    """Where each ship is at the end of each day, in the same form as the ships.csv of a backtest.

    A ship's place changes only when it sails, and the length of each trip is in
    routes.csv, so the trades are enough. This stops being true if port waiting is
    added, because a late arrival is not in the trades. Use the run's own ships then.
    """
    trip_days = routes.set_index(["from_port", "to_port", "route"])[["sea_days", "port_days"]].sum(axis=1)
    moves = {key: list(rows.itertuples()) for key, rows in trades.groupby(["date", "ship"])}
    rows = []
    for ship in fleet.itertuples():
        now = {"port": ship.start_port, "loaded": False, "from_port": None, "route": None, "departed": None,
               "actual_arrival": days[0] + pd.Timedelta(days=ship.start_day)}
        for day in days:
            for move in moves.get((day, ship.ship), []):
                if move.action == "sell":
                    now["loaded"] = False
                elif move.action in ["load and sail", "sail empty"]:
                    length = pd.Timedelta(days=int(trip_days[move.port, move.to_port, move.route]))
                    now = {"port": move.to_port, "loaded": move.action == "load and sail", "from_port": move.port,
                           "route": move.route, "departed": day, "actual_arrival": day + length}
            rows.append({"date": day, "ship": ship.ship, "status": "at sea" if now["actual_arrival"] > day else "in port", **now})
    return pd.DataFrame(rows)
