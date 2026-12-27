"""Run from the project folder: python -m pytest

The daily loop on the dummy data, over all 729 days. All prices are simulated.
"""
import pandas as pd
import pytest

from desk.backtest import STRATEGIES, compare, hindsight_plan, run_ar_1, run_backtest
from desk.config import FLEET, TEST_START
from desk.load_data import load_tables
from desk.optimizer import solve
from desk.trips import allowed_trips

SHORT = 60   # days, small enough for the free Gurobi licence
SHORT_HINDSIGHT = "2024-03-31"   # hindsight solves its whole period at once, so 90 days fits too
G, R, N = "Galveston", "Rotterdam", "Ningbo"


@pytest.fixture(scope="module")
def tables():
    return load_tables("data/dummy")


@pytest.fixture(scope="module")
def results(tables):
    return run_backtest(tables, window=SHORT)


@pytest.fixture(scope="module", params=STRATEGIES)
def any_results(request, tables):
    """The same checks on the money and the ships have to hold for every strategy."""
    end = SHORT_HINDSIGHT if request.param == "hindsight" else None
    return run_backtest(tables, request.param, window=SHORT, end=end)


def test_cash_adds_up_from_the_trades(tables, any_results):
    results = any_results
    trades, profit = results["trades"], results["profit"]
    real = tables["prices"].set_index(["date", "port"])["price_usd_per_bbl"]

    # Every trade uses that day's real price, not the planned one.
    oil = trades[trades["action"].isin(["sell", "load and sail"])]
    for row in oil.itertuples():
        sign = 1 if row.action == "sell" else -1
        assert row.oil_usd == pytest.approx(sign * row.barrels * real[row.date, row.port])

    by_day = trades.groupby("date")["cash_usd"].sum().reindex(profit["date"], fill_value=0).cumsum()
    assert profit["cash_usd"].tolist() == pytest.approx(by_day.tolist())
    assert (profit["profit_usd"] - profit["cash_usd"]).tolist() == pytest.approx(profit["cargo_value_usd"].tolist())


def test_hedged_profit_is_the_port_gaps_minus_costs(tables, any_results):
    """Rebuilt from the price tables and the trips: a gap is the port price minus the futures price."""
    trades, end = any_results["trades"], any_results["profit"].iloc[-1]
    real = tables["prices"].set_index(["date", "port"])["price_usd_per_bbl"]
    futures = tables["futures"].set_index("date")["price_usd_per_bbl"]

    def gap(day, port):
        return real[day, port] - futures[day]

    total = -trades["cost_usd"].sum()
    for _, own in trades.groupby("ship"):
        loads = own[own["action"] == "load and sail"]
        sales = list(own.loc[own["action"] == "sell", "date"])
        sales += [end["date"]] * (len(loads) - len(sales))   # a cargo still on board is valued on the last day
        for load, sold in zip(loads.itertuples(), sales):
            total += load.barrels * (gap(sold, load.to_port) - gap(load.date, load.port))
    assert end["hedged_profit_usd"] == pytest.approx(total)
    assert end["hedged_profit_usd"] != pytest.approx(end["profit_usd"])


@pytest.mark.parametrize("strategy", ["greedy", "optimizer"])   # hindsight plans on hedged profit, so it does use them
def test_futures_never_change_a_move(tables, strategy):
    results = run_backtest(tables, strategy, window=SHORT)
    futures = tables["futures"].assign(price_usd_per_bbl=1.0)
    flat = run_backtest({**tables, "futures": futures}, strategy, window=SHORT)
    moves = ["date", "ship", "action", "port", "to_port", "route", "cash_usd"]
    pd.testing.assert_frame_equal(results["trades"][moves], flat["trades"][moves])
    assert (flat["profit"]["hedge_usd"] == 0).all()   # futures that never move earn nothing


def test_a_ship_never_does_two_things_at_once(tables, any_results):
    results = any_results
    days = {(r.from_port, r.to_port): r.sea_days + r.port_days for r in tables["routes"].itertuples()}
    last = results["profit"]["date"].max()
    first = results["profit"]["date"].min()
    assert set(results["trades"]["ship"]) == {ship["ship"] for ship in FLEET}
    for ship in FLEET:
        trades = results["trades"][results["trades"]["ship"] == ship["ship"]]
        port, loaded, free = ship["start_port"], False, first + pd.Timedelta(days=ship["start_day"])
        for row in trades.itertuples():
            # It acts on the very day it is free, at the port it sailed to. So no day is unaccounted for.
            assert (row.date, row.port) == (free, port)
            if row.action == "sell":
                assert loaded
                loaded = False   # it can still leave today
            elif row.action == "wait":
                free += pd.Timedelta(days=1)
            else:
                assert not loaded
                loaded = row.action == "load and sail"
                free, port = row.date + pd.Timedelta(days=days[row.port, row.to_port]), row.to_port
        assert free > last


@pytest.mark.parametrize("strategy", ["greedy", "optimizer"])   # hindsight is the one that is allowed to peek
def test_future_prices_never_change_earlier_moves(tables, strategy):
    results = run_backtest(tables, strategy, window=SHORT)
    # From a day when a ship sails to Rotterdam, crash Rotterdam's price.
    # A loop that peeked at that day's price would never sail there.
    trades = results["trades"]
    day = trades.loc[(trades["action"] == "load and sail") & (trades["to_port"] == R), "date"].iloc[2]
    prices = tables["prices"].copy()
    prices.loc[(prices["date"] >= day) & (prices["port"] == R), "price_usd_per_bbl"] = 1
    changed = run_backtest({**tables, "prices": prices}, strategy, window=SHORT)["trades"]

    # Moves on the day itself are decided before its price is known, so they match too.
    moves = ["date", "ship", "action", "port", "to_port", "route"]
    pd.testing.assert_frame_equal(trades.loc[trades["date"] <= day, moves],
                                  changed.loc[changed["date"] <= day, moves])
    assert not trades[moves].equals(changed[moves])   # later moves do react


def test_no_ship_ever_takes_a_canal(tables):
    canal = [{"from_port": a, "to_port": b, "route": "Canal", "via": "Suez",
              "sea_days": 1, "port_days": 1, "toll_usd": 0} for a, b in [(G, N), (N, G)]]
    routes = pd.concat([tables["routes"], pd.DataFrame(canal)], ignore_index=True)
    trades = run_backtest({**tables, "routes": routes}, window=SHORT, end="2024-06-30")["trades"]
    assert N in set(trades["to_port"])
    assert "Canal" not in set(trades["route"])


@pytest.mark.parametrize("start", ["2024-01-02", "2024-07-01", "2025-02-01", "2025-10-01"])
def test_nothing_beats_hindsight_on_hedged_profit(tables, start):
    """Not true of unhedged profit, because hindsight does not try to maximise that."""
    end = pd.Timestamp(start) + pd.Timedelta(days=89)
    profit = compare(tables, start=start, end=end, window=SHORT)["profit"]
    best = profit.groupby("strategy")["hedged_profit_usd"].last()
    assert best["hindsight"] >= best["greedy"] - 5   # the tie bonus can cost hindsight up to $4
    assert best["hindsight"] >= best["optimizer"] - 5


def test_hindsight_is_scored_on_exactly_what_it_maximises(tables):
    """The loop carries out the plan day by day. Its hedged profit must equal the model's own objective."""
    first, last = pd.Timestamp("2024-07-01"), pd.Timestamp("2024-09-28")
    real = tables["prices"].set_index(["date", "port"])["price_usd_per_bbl"].to_dict()
    futures = tables["futures"].set_index("date")["price_usd_per_bbl"].to_dict()
    _, sol = hindsight_plan(tables, real, futures, first, last)
    end = run_backtest(tables, "hindsight", start=first, end=last)["profit"].iloc[-1]
    assert end["hedged_profit_usd"] == pytest.approx(sol["objective"], abs=1)


def one_trip(buy_tomorrow):
    """One ship with time for one 3-day trip in a 5-day window. Oil costs 70 and sells at 75."""
    ship, i, j, r, H = "Ship 1", "Load", "Deliver", "Sea", 5
    AL, AE = allowed_trips({ship: "VLCC"}, {(i, j, r): {"leg": "loaded", "via": "none", "days": 3}}, {}, set(), H)
    T = range(H + 1)
    return {"S": [ship], "I": [i], "J": [j], "T": list(T), "AL": AL, "AE": AE, "Q": {ship: 1_000_000},
            "n": {(i, j, r): 3}, "Buy": {(i, t): buy_tomorrow if t == 1 else 70 for t in T},
            "Sell": {(j, t): 75 for t in T}, "CL": {(ship, i, j, r): 1_000_000}, "CE": {},
            "idle": {ship: 100_000}, "K": {i: 1, j: 1}, "E0": {(ship, i, 0): 1}, "L0": {},
            "end_price": {j: 0}, "c": 0}


@pytest.mark.parametrize("buy_tomorrow, sails_on", [
    (70, 0),       # a tie between day 0, 1 and 2: go today
    (69.99, 1),    # one cent a barrel cheaper tomorrow: the tie rule must not get in the way
])
def test_ties_go_to_the_earlier_sailing(buy_tomorrow, sails_on):
    sol = solve(one_trip(buy_tomorrow))
    assert [key[-1] for key, on in sol["x"].items() if on] == [sails_on]
    assert sum(sol["pieces"].values()) == pytest.approx(sol["objective"])


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_the_test_period_starts_fresh(strategy):
    """Training prices may feed the forecast, but no trade, cash or cargo comes from before the split."""
    folder = "data/dummy_5y"
    split = pd.Timestamp(TEST_START[folder])
    tables = load_tables(folder)
    results = run_backtest(tables, strategy, start=split, end=split + pd.Timedelta(days=89), window=SHORT)
    day_one = results["ships"][results["ships"]["date"] == split]
    assert results["profit"]["date"].min() == results["trades"]["date"].min() == split
    assert set(day_one["ship"]) == {ship["ship"] for ship in FLEET}
    first = results["trades"].groupby("ship").first()
    assert (first["date"] == split).all() and (first["port"] == G).all()
    assert first["action"].isin(["load and sail", "wait"]).all()

    if strategy != "hindsight":   # the first plan uses the last training day's price
        load = results["trades"].query("action == 'load and sail'").iloc[0]
        known = tables["prices"].set_index(["date", "port"])["price_usd_per_bbl"]
        assert load["planned_price_usd_per_bbl"] == known[load["date"] - pd.Timedelta(days=1), G]


def test_the_ar_1_run_is_saved_like_the_others():
    """The dashboard reads it next to the other strategies, so the tables need the same columns and days."""
    folder, settings = "data/dummy_5y", {"end": "2024-03-30", "window": SHORT}
    ar_1 = run_ar_1(folder, **settings)
    flat = run_backtest(load_tables(folder), start=TEST_START[folder], **settings)
    for name in flat:
        assert list(ar_1[name].columns) == list(flat[name].columns)
        assert set(ar_1[name]["strategy"]) == {"optimizer_ar1"}
    assert ar_1["profit"]["date"].tolist() == flat["profit"]["date"].tolist()
