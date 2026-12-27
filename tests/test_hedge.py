"""Run from the project folder: python -m pytest

Scoring the hedge after a backtest. All prices are simulated or made up.
"""
import pandas as pd
import pytest

from desk.backtest import run_backtest
from desk.hedge import score_hedge, without_roll_jumps
from desk.load_data import load_tables

DAYS = pd.date_range("2024-01-01", periods=5)


@pytest.fixture(scope="module")
def dummy():
    tables = load_tables("data/dummy")
    return tables, run_backtest(tables, "greedy")


def test_one_for_one_is_what_the_backtest_already_does(dummy):
    tables, results = dummy
    price = tables["futures"].set_index("date")["price_usd_per_bbl"]
    again = score_hedge(results, price, lambda port, day: 1)
    for name in results:
        pd.testing.assert_frame_equal(again[name], results[name])


def test_no_hedge_leaves_the_profit_alone(dummy):
    tables, results = dummy
    price = tables["futures"].set_index("date")["price_usd_per_bbl"]
    none = score_hedge(results, price, lambda port, day: 0, cost=1)["profit"]
    assert none["hedged_profit_usd"].tolist() == pytest.approx(none["profit_usd"].tolist())


def test_a_hedge_by_hand():
    """1,000 barrels for Ningbo at a ratio of 0.8, so 800 barrels of futures at a cost of $0.50 each."""
    trades = pd.DataFrame({"date": [DAYS[1], DAYS[3]], "ship": "Ship 1", "action": ["load and sail", "sell"],
                           "port": ["Galveston", "Ningbo"], "to_port": ["Ningbo", None], "barrels": 1000})
    results = {"trades": trades, "profit": pd.DataFrame({"date": DAYS, "profit_usd": 0.0})}
    price = pd.Series([70, 60, 55, 58, 90], index=DAYS)
    ratios = {"Ningbo": 0.8, "Rotterdam": 1.1}
    new = score_hedge(results, price, lambda port, day: ratios[port], cost=0.5)
    # Nothing before loading. Then 800 * (fall in the price - 0.50), fixed once the cargo is sold.
    assert new["profit"]["hedged_profit_usd"].tolist() == pytest.approx([0, -400, 3600, 1200, 1200])
    assert new["trades"]["hedge_usd"].tolist() == pytest.approx([0, 1200])


def test_a_roll_day_moves_with_spot():
    futures = pd.DataFrame({"date": DAYS, "price_usd_per_bbl": [80.0, 81, 77, 78, 79], "roll": ["no", "no", "yes", "no", "no"]})
    spot = pd.Series([82.0, 83, 84, 80, 80], index=DAYS)
    # The third day fell 4 because the contract changed. Spot rose 1, so that counts instead.
    assert without_roll_jumps(futures, spot).tolist() == pytest.approx([80, 81, 82, 83, 84])
