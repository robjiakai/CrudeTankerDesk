"""Run from the project folder: python -m pytest

One day at a time, with prices chosen so the answer can be worked out by hand.
"""
import pytest

from desk.greedy import best_next_load, best_round_trip, greedy_moves
from desk.load_data import build_data, load_tables

SHORT = 60
G, R, N = "Galveston", "Rotterdam", "Ningbo"


def day(prices, empty=None, loaded=None):
    """The data dict when each port keeps one price. empty and loaded are {ship: port}, all free today."""
    expected = {(port, t): price for port, price in prices.items() for t in range(SHORT + 1)}
    data = build_data(load_tables("data/dummy"), expected, window=SHORT)
    data["E0"] = {(s, p, 0): 1 for s, p in (empty or {}).items()}
    data["L0"] = {(s, p, 0): 1 for s, p in (loaded or {}).items()}
    return data


def test_it_picks_profit_per_day_not_profit_per_trip():
    data = day({G: 70, R: 71.5, N: 72.6}, empty={"Ship 1": G})
    # Rotterdam: 2m x 1.5 - 1,128,000 out - 440,000 back = 1,432,000 over 40 days
    # Ningbo:    2m x 2.6 - 2,150,000 out - 1,375,000 back = 1,675,000 over 108 days
    assert best_round_trip("Ship 1", G, data) == (1_432_000 / 40, R, "Atlantic")
    assert greedy_moves(data) == [("load and sail", "Ship 1", G, R, "Atlantic")]


def test_it_waits_when_no_trip_pays_for_the_way_back():
    # Rotterdam would cover the loaded trip (2m x 0.7 > 1,128,000) but not the empty trip home.
    data = day({G: 70, R: 70.7, N: 70.7}, empty={"Ship 1": G})
    assert greedy_moves(data) == [("wait", "Ship 1", G, None, None)]


def test_it_sells_and_leaves_on_the_same_day():
    # Even at a loss, because this rule never holds a cargo.
    data = day({G: 70, R: 60, N: 60}, loaded={"Ship 1": R})
    assert greedy_moves(data) == [("sell", "Ship 1", R, None, None), ("sail empty", "Ship 1", R, G, "Atlantic")]


def test_it_sails_home_to_the_port_with_the_best_next_trip():
    """Two loading ports: a far one with cheap oil, a near one where nothing pays."""
    trip = {"Q": {"A": 1}, "Sell": {("End", 0): 100}, "Buy": {("Near", 0): 99, ("Far", 0): 50},
            "CE": {("A", "End", "Near", "x"): 1, ("A", "End", "Far", "x"): 10},
            "CL": {("A", "Near", "End", "x"): 5, ("A", "Far", "End", "x"): 10},
            "n": {("End", "Near", "x"): 1, ("Near", "End", "x"): 1, ("End", "Far", "x"): 5, ("Far", "End", "x"): 5},
            "AE": [("A", "End", "Near", "x", 0), ("A", "End", "Far", "x", 0)],
            "AL": [("A", "Near", "End", "x", 0), ("A", "Far", "End", "x", 0)]}
    assert best_next_load("A", "End", trip) == ("Far", "x")


@pytest.mark.parametrize("where", ["empty", "loaded"])
def test_one_ship_a_day_per_port(where):
    port = G if where == "empty" else R
    data = day({G: 70, R: 75, N: 70}, **{where: {"Ship 1": port, "Ship 2": port}})
    moves = greedy_moves(data)
    assert [m[0] for m in moves if m[1] == "Ship 1"] == (["load and sail"] if port == G else ["sell", "sail empty"])
    assert [m for m in moves if m[1] == "Ship 2"] == [("wait", "Ship 2", port, None, None)]
