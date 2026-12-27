"""Run from the project folder: python -m pytest

The AR(1) and the Kalman filter on port gaps. All prices are simulated or made up.
"""
from functools import partial

import numpy as np
import pandas as pd
import pytest

from desk.backtest import run_backtest
from desk.forecast import by_year, drifting_average, fit_ar_1, fit_kalman, forcast_ar_1, forecast_kalman, kalman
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


# ---------------- The Kalman filter ----------------
def test_one_step_of_the_filter_by_hand():
    # Start: slow 0, var = 3 / (1 - 0.25) = 4. Predict: slow 0, var 0.25 * 4 + 3 = 4.
    # The gap is 10 and the average 2, so the surprise is 8. Gain = 4 / (4 + 4) = 0.5.
    settings = {"average": 2, "phi": 0.5, "slow_var": 3, "wobble_var": 4}
    path, _ = kalman([10.0, 99.0], [True, False], **settings)
    assert path.tolist() == pytest.approx([4, 2])   # day 2 has no published price, so 99 is ignored


def test_the_average_looks_back_and_never_at_the_day_itself():
    assert drifting_average([10, 6, 2, 1], 2).tolist() == pytest.approx([10, 10, 8, 4, 1.5])   # the last is for tomorrow
    assert drifting_average([10, 6, 2, 1], None).tolist() == pytest.approx([10, 10, 8, 6, 4.75])
    assert drifting_average([10, 6, 2, 99], 2)[:4].tolist() == drifting_average([10, 6, 2, 1], 2)[:4].tolist()


def test_the_filter_forecast_shrinks_the_slow_part():
    models = {"Ningbo": {"average_days": 2, "phi": 0.5, "slow_var": 1.0, "wobble_var": 0.0}}
    # The last gap is 3, and before that day the average was (6 + 4) / 2 = 5. With no wobble the slow part is 3 - 5 = -2.
    # Tomorrow's average is (4 + 3) / 2 = 3.5, and oil is 80.
    expected = forecast_kalman(HISTORY, 2, FUTURES, models)
    assert expected == pytest.approx({("Ningbo", 0): 82.5, ("Ningbo", 1): 83.0, ("Ningbo", 2): 83.25})


def test_the_fit_finds_the_slow_part_behind_a_wobble():
    """The one-day AR(1) takes the wobble for drifting back. The filter should not."""
    rng, days = np.random.default_rng(1), pd.date_range("2015-01-01", periods=3000)
    slow = np.zeros(3000)
    for t in range(1, 3000):
        slow[t] = 0.97 * slow[t - 1] + rng.normal(0, 0.5)
    oil = pd.DataFrame({"date": days, "price_usd_per_bbl": 70.0})
    history = pd.DataFrame({"date": days, "port": "Ningbo", "price_usd_per_bbl": 71 + slow + rng.normal(0, 1.5, 3000)})
    model = fit_kalman(history, oil)["Ningbo"]
    assert model["phi"] == pytest.approx(0.97, abs=0.015)
    assert model["wobble_var"] ** 0.5 == pytest.approx(1.5, abs=0.15)
    assert fit_ar_1(history, oil)["Ningbo"]["phi"] < 0.8


def test_each_year_uses_its_own_models():
    seen = []

    def watched(history, window, futures, models):
        seen.append(models)

    for last_known in ["2021-12-30", "2021-12-31"]:   # planning on 31 December, then on 1 January
        by_year(pd.DataFrame({"date": [pd.Timestamp(last_known)]}), 1, None, watched, {2021: "old", 2022: "new"})
    assert seen == ["old", "new"]
