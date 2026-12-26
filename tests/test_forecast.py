"""Run from the project folder: python -m pytest

The AR(1) on port gaps. All prices are simulated or made up.
"""
from functools import partial

import pandas as pd
import pytest

from desk.backtest import run_backtest
from desk.forecast import fit_ar_1, forcast_ar_1
from desk.load_data import load_tables, training_tables

DAYS = pd.date_range("2024-01-01", periods=4)
FUTURES = pd.DataFrame({"date": DAYS, "price_usd_per_bbl": [70.0, 75.0, 60.0, 80.0]})
GAPS = [10.0, 6.0, 4.0, 3.0]   # halfway back to 2 each day, so c = 1 and phi = 0.5
HISTORY = pd.DataFrame({"date": DAYS, "port": "Ningbo", "price_usd_per_bbl": FUTURES["price_usd_per_bbl"] + GAPS})


def test_fit_and_forecast_by_hand():
    models = fit_ar_1(HISTORY, FUTURES)
    assert models["Ningbo"]["c"] == pytest.approx(1)
    assert models["Ningbo"]["phi"] == pytest.approx(0.5)
    # The last known gap is 3 and oil is 80. Day 0 is the next day, so its gap is 2.5.
    expected = forcast_ar_1(HISTORY, 2, FUTURES, models)
    assert expected == pytest.approx({("Ningbo", 0): 82.5, ("Ningbo", 1): 82.25, ("Ningbo", 2): 82.125})


def test_the_loop_gives_a_forecast_only_the_past():
    tables, train = load_tables("data/dummy_5y"), training_tables("data/dummy_5y")
    models = fit_ar_1(train["prices"], train["futures"])
    assert all(0.9 < model["phi"] < 1 for model in models.values())
    last_days = []

    def watched(history, window, futures, models):
        last_days.append((history["date"].max(), futures["date"].max()))
        return forcast_ar_1(history, window, futures, models)

    results = run_backtest(tables, forecast=partial(watched, models=models),
                           start="2024-01-01", end="2024-03-30", window=60)
    decision_days = results["trades"]["date"].unique()
    assert last_days[0] == (pd.Timestamp("2023-12-31"),) * 2
    assert all(prices == oil for prices, oil in last_days)
    assert {day + pd.Timedelta(days=1) for day, _ in last_days} >= set(decision_days)
