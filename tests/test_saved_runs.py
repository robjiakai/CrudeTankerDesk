"""Run from the project folder: python -m pytest

The dashboard works out where the ships were from the trades alone. All prices are simulated.
"""
import sys

import pandas as pd

from desk.load_data import ROOT, load_tables

sys.path.insert(0, str(ROOT / "interactive"))
from build_dashboard import trade_rows
from saved_runs import ships_from_trades

RESULTS = ROOT / "results/dummy_5y"


def test_ships_from_trades_match_the_backtest():
    tables = load_tables("data/dummy_5y")
    saved = pd.read_csv(RESULTS / "ships.csv", parse_dates=["date", "departed", "actual_arrival"])
    trades = pd.read_csv(RESULTS / "trades.csv", parse_dates=["date"])
    for strategy, expected in saved.groupby("strategy"):
        days = pd.DatetimeIndex(expected["date"].unique())
        again = ships_from_trades(trades[trades["strategy"] == strategy], tables["fleet"], tables["routes"], days)
        expected = expected.sort_values(["ship", "date"], ignore_index=True)
        for column in again.columns:
            left, right = again[column].astype(object), expected[column].astype(object)
            assert ((left == right) | (left.isna() & right.isna())).all(), (strategy, column)


def test_trade_marks_use_the_futures_table():
    """A trade can carry another futures price, as hindsight's do. Its mark must still sit on the port's line."""
    day = pd.Timestamp("2024-01-01")
    trades = pd.DataFrame({"strategy": ["hindsight"], "date": [day], "ship": ["Ship 1"], "port": ["Ningbo"], "action": ["sell"],
                           "barrels": [1000], "price_usd_per_bbl": [80.0], "futures_usd_per_bbl": [95.0]})
    futures = pd.DataFrame({"date": [day], "price_usd_per_bbl": [78.0]})
    assert trade_rows(trades, futures, day)["gap"].tolist() == [2.0]
