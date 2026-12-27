"""
backtest.py

PURPOSE
    The daily loop. Each day: ask a strategy for today's moves, carry them out at
    today's real prices, and update the ships. This is the only file that moves
    from one day to the next, and the only one that uses today's real price.

STRATEGIES, all carried out and scored by the same loop
    greedy      the best next trip at the last known prices, see desk/greedy.py
    optimizer   plan the whole window at the forecast prices, do only today's part
    hindsight   one plan for the whole period at the real prices. It cheats, so no
                desk could do it. It shows the most that was there to be made.

USAGE
    python -m desk.backtest                  # runs all three on DATA and writes results/<its name>/
    python -m desk.backtest data/dummy_5y    # the same for another folder
                                             # a folder with a split date runs on its test days only,
                                             # and adds the optimizer with the AR(1) forecast

    from desk.backtest import compare, run_backtest
    results = run_backtest(load_tables())    # the optimizer: {"trades": ..., "ships": ..., "profit": ...}
    results = run_backtest(load_tables(), "greedy")
    results = compare(load_tables())         # all three, stacked, with a strategy column
    results = compare(load_tables("data/dummy_5y"), start=TEST_START["data/dummy_5y"])   # test days only

A SHIP'S STATUS, all that carries over between days besides cash
    port             where it is, or where it is heading
    loaded           True if there is oil on board
    from_port, route, departed         its latest trip, None before the first one
    planned_arrival, actual_arrival    the day it is free to act at port. These are
                                       equal until port waiting is added.
    futures_at_load  futures price on the day its cargo was loaded, None when empty

THE HEDGE, a second way to score the same trips
    On loading, sell futures for the whole cargo. On selling, buy them back. A fall
    in oil then costs nothing overall, and a rise earns nothing, which leaves the
    port gaps minus the costs. It is worked out after the moves are made, so it
    never changes them. SIMPLIFIED: one futures price for every port, barrel for
    barrel, with no trading or roll costs.
"""
import sys
from functools import partial
from pathlib import Path

import pandas as pd

from desk.config import DATA, LATE_CHARGE, TEST_START, WINDOW
from desk.forecast import fit_ar_1, forcast_ar_1, hold_flat
from desk.greedy import greedy_moves
from desk.load_data import ROOT, build_data, load_tables, prices_before, training_tables
from desk.optimizer import solve

STRATEGIES = ["greedy", "optimizer", "hindsight"]


# ---------------- The loop ----------------
def run_backtest(tables, strategy="optimizer", forecast=hold_flat, start=None, end=None,
                 window=WINDOW, late_charge=LATE_CHARGE):
    """Run one strategy every day from start to end. Returns three tables: trades, ships, profit.

    start and end default to the second and the last day in the price table. The
    first day can't be used, because there is no earlier price to forecast from.
    Whatever the start, the ships begin empty in port with no cash.
    Hindsight has no use for forecast, window and late_charge.
    """
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown strategy {strategy!r}. Expected one of {STRATEGIES}")
    prices = tables["prices"]
    real = prices.set_index(["date", "port"])["price_usd_per_bbl"].to_dict()
    futures = tables["futures"].set_index("date")["price_usd_per_bbl"].to_dict()
    first = pd.Timestamp(start) if start else prices["date"].min() + pd.Timedelta(days=1)
    last = pd.Timestamp(end) if end else prices["date"].max()

    fleet = tables["fleet"].to_dict("records")
    barrels = {ship["ship"]: ship["barrels"] for ship in fleet}
    ships = {ship["ship"]: new_ship(ship["start_port"], first + pd.Timedelta(days=ship["start_day"]))
             for ship in fleet}
    cash = closed_hedges = 0.0
    trades, ship_days, profit_days = [], [], []
    if strategy == "hindsight":
        data, sol = hindsight_plan(tables, real, futures, first, last)

    for day, today in enumerate(pd.date_range(first, last)):
        # Nothing to decide while every ship is at sea.
        if any(ship["actual_arrival"] <= today for ship in ships.values()):
            if strategy == "hindsight":
                moves, t = planned_moves(sol, day), day   # the plan was made once, so look up today
            else:
                expected = forecast(prices_before(prices, today), window, prices_before(tables["futures"], today))
                data = build_data(tables, expected, window=window, late_charge=late_charge)
                data["E0"], data["L0"] = starting_points(ships, today, window)
                moves, t = greedy_moves(data) if strategy == "greedy" else optimizer_moves(data, today), 0

            for move in moves:
                trade = carry_out(move, ships, data, t, real, futures[today], today)
                cash += trade["cash_usd"]
                closed_hedges += trade["hedge_usd"]
                trades.append(trade)

        cargo = sum(barrels[s] * real[today, ship["port"]] for s, ship in ships.items() if ship["loaded"])
        open_hedges = sum(hedge_result(barrels[s], ship, futures[today]) for s, ship in ships.items() if ship["loaded"])
        profit, hedge = cash + cargo, closed_hedges + open_hedges
        profit_days.append({"date": today, "cash_usd": cash, "cargo_value_usd": cargo, "profit_usd": profit,
                            "hedge_usd": hedge, "hedged_profit_usd": profit + hedge})
        ship_days += [{"date": today, "ship": s,
                       "status": "at sea" if ship["actual_arrival"] > today else "in port", **ship}
                      for s, ship in ships.items()]

    results = {"trades": trades, "ships": ship_days, "profit": profit_days}
    kinds = " and ".join(sorted(prices["kind"].unique()))
    return {name: pd.DataFrame(rows).assign(strategy=strategy, kind=f"simulated desk, {kinds} prices")
            for name, rows in results.items()}


def compare(tables, **settings):
    """Run every strategy on the same prices and stack the tables. The strategy column tells them apart."""
    return stack([run_backtest(tables, strategy, **settings) for strategy in STRATEGIES])


def run_ar_1(folder, **settings):
    """The optimizer with the AR(1) gap forecast, for a folder with a split date.

    The forecast is fitted on the training days only, and the run covers the test
    days. It is called optimizer_ar1 in the strategy column.
    """
    train = training_tables(folder)
    models = fit_ar_1(train["prices"], train["futures"])
    run = run_backtest(load_tables(folder), forecast=partial(forcast_ar_1, models=models),
                       start=TEST_START[folder], **settings)
    return {name: table.assign(strategy="optimizer_ar1") for name, table in run.items()}


def stack(runs):
    """Put several runs into one set of tables."""
    return {name: pd.concat([run[name] for run in runs], ignore_index=True) for name in runs[0]}


# ---------------- Strategies ----------------
def optimizer_moves(data, today):
    """Plan the whole window, but return only today's moves."""
    sol = solve(data)
    if sol["status"] != "OPTIMAL":
        raise RuntimeError(f"No plan on {today:%Y-%m-%d}: Gurobi status {sol['status']}")
    return planned_moves(sol, 0)


def hindsight_plan(tables, real, futures, first, last):
    """Solve once, from first to last, knowing every real price. Returns (data, sol).

    The plan makes the most hedged profit, because that is what strategies are
    compared on. Hedged profit counts each barrel at its gap, the port price minus
    the futures price, so the model is given gaps as its prices. The end is scored
    as in the loop: a cargo still on board is worth the last day's price, with no
    late charge.
    """
    days = pd.date_range(first, last)
    known = {(port, t): real[day, port] for port in tables["prices"]["port"].unique() for t, day in enumerate(days)}
    gaps = {(port, t): price - futures[days[t]] for (port, t), price in known.items()}
    window = len(days) - 1
    sol = solve(build_data(tables, gaps, window=window, late_charge=0))
    if sol["status"] != "OPTIMAL":
        raise RuntimeError(f"No hindsight plan: Gurobi status {sol['status']}")
    return build_data(tables, known, window=window, late_charge=0), sol


# ---------------- Ships into the model ----------------
def new_ship(port, day):
    return {"port": port, "loaded": False, "from_port": None, "route": None,
            "departed": None, "planned_arrival": day, "actual_arrival": day, "futures_at_load": None}


def starting_points(ships, today, window):
    """Return (E0, L0): where and on which day of the plan each ship is next free."""
    E0, L0 = {}, {}
    for s, ship in ships.items():
        t = max((ship["planned_arrival"] - today).days, 0)   # 0 means free today
        if t <= window:   # otherwise it has nothing to decide in this plan
            (L0 if ship["loaded"] else E0)[s, ship["port"], t] = 1
    return E0, L0


# ---------------- Moves out of the model ----------------
def planned_moves(sol, day):
    """The plan's decisions for one day, as (action, ship, port, to, route). Day 0 is the plan's first day.

    Sales come first, because a ship can sell and leave on the same day.
    """
    moves = [("sell", s, j, None, None) for (s, j, t), on in sol["u"].items() if on and t == day]
    moves += [("load and sail", s, i, j, r) for (s, i, j, r, t), on in sol["x"].items() if on and t == day]
    moves += [("sail empty", s, j, i, r) for (s, j, i, r, t), on in sol["y"].items() if on and t == day]
    moves += [("wait", s, p, None, None) for name in ["h", "w"]
              for (s, p, t), on in sol[name].items() if on and t == day]
    return moves


def hedge_result(barrels, ship, futures_now):
    """What the futures sold at loading have made so far: a gain when oil fell, a loss when it rose."""
    return -barrels * (futures_now - ship["futures_at_load"])


def carry_out(move, ships, data, t, real, futures_now, today):
    """Do one move: update the ship and return a row for the trades table.

    Costs are paid on the day the ship leaves. The plan used the expected price,
    but the money uses the real one. t is today's place in data: 0, except in hindsight.
    """
    action, s, port, to, route = move
    ship, barrels = ships[s], data["Q"][s]
    price = planned_price = None
    oil = cost = hedge = 0.0

    if action == "sell":
        price, planned_price = real[today, port], data["Sell"][port, t]
        oil = barrels * price
        hedge = hedge_result(barrels, ship, futures_now)   # buy the futures back
        ship.update(loaded=False, futures_at_load=None)
    elif action == "load and sail":
        price, planned_price = real[today, port], data["Buy"][port, t]
        oil = -barrels * price
        cost = data["CL"][s, port, to, route]
        ship.update(loaded=True, futures_at_load=futures_now)   # sell futures
    elif action == "sail empty":
        cost = data["CE"][s, port, to, route]
    elif action == "wait":
        cost = data["idle"][s]

    if to:   # the ship left, so tomorrow's solve sees it at sea
        arrival = today + pd.Timedelta(days=data["n"][port, to, route])
        ship.update(port=to, from_port=port, route=route, departed=today,
                    planned_arrival=arrival, actual_arrival=arrival)

    return {"date": today, "ship": s, "action": action, "port": port, "to_port": to, "route": route,
            "barrels": barrels if price is not None else 0,
            "price_usd_per_bbl": price, "planned_price_usd_per_bbl": planned_price,
            "oil_usd": oil, "cost_usd": cost, "cash_usd": oil - cost,
            "futures_usd_per_bbl": futures_now if price is not None else None, "hedge_usd": hedge}


# ---------------- Files ----------------
def save(results, folder=None):
    """Write one CSV per table to folder, or to results/<name of DATA>/ if none is given."""
    folder = ROOT / (folder or f"results/{Path(DATA).name}")
    folder.mkdir(parents=True, exist_ok=True)
    for name, table in results.items():
        table.to_csv(folder / f"{name}.csv", index=False)
    return folder


if __name__ == "__main__":
    data_folder = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else DATA
    results = compare(load_tables(data_folder), start=TEST_START.get(data_folder))
    if data_folder in TEST_START:
        results = stack([results, run_ar_1(data_folder)])
    folder = save(results, f"results/{Path(data_folder).name}")
    end = results["profit"].groupby("strategy", sort=False).last()
    cargoes = results["trades"].query("action == 'load and sail'").groupby("strategy").size()
    days = results["profit"]["date"]
    print(f"{end['kind'].iloc[0]}, {days.min():%Y-%m-%d} to {days.max():%Y-%m-%d}, {WINDOW}-day window")
    print(f"{'':14}{'hedged $M':>12}{'unhedged $M':>14}{'cargoes':>10}")
    for strategy, row in end.iterrows():
        print(f"{strategy:14}{row['hedged_profit_usd'] / 1e6:12.1f}{row['profit_usd'] / 1e6:14.1f}{cargoes[strategy]:10}")
    print("Hedging is simplified: one futures price, no hedging costs. Hindsight maximises hedged profit only.")
    print(f"Saved to {folder}")
