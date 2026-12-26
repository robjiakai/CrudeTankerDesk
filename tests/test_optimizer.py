"""Run from the project folder: python -m pytest

The 10-day exercise: 1 million barrel ships, two ports 3 days apart. Prices are made up.
"""
import pytest

from desk.optimizer import solve
from desk.trips import allowed_trips

BUY = [68, 70, 69, 68, 70, 70, 69, 69, 70, 70, 70]    # Galveston, days 0 to 10
SELL = [70, 76, 74, 72, 75, 73, 74, 71, 71, 71, 73]   # Rotterdam
G, R, OUT = "Galveston", "Rotterdam", "Atlantic"


def exercise(ships=("Ship 1",), start_day=0, ships_per_day=1):
    H = 10
    routes = {(G, R, OUT): {"leg": "loaded", "via": "none", "days": 3},
              (R, G, OUT): {"leg": "empty", "via": "none", "days": 3}}
    AL, AE = allowed_trips({s: "VLCC" for s in ships}, routes, {}, set(), H)
    return {
        "S": list(ships), "I": [G], "J": [R], "T": list(range(H + 1)),
        "AL": AL, "AE": AE,
        "Q": {s: 1_000_000 for s in ships},
        "n": {key: route["days"] for key, route in routes.items()},
        "Buy": {(G, t): price for t, price in enumerate(BUY)},
        "Sell": {(R, t): price for t, price in enumerate(SELL)},
        "CL": {(s, G, R, OUT): 1_000_000 for s in ships},
        "CE": {(s, R, G, OUT): 500_000 for s in ships},
        "idle": {s: 100_000 for s in ships},
        "K": {G: ships_per_day, R: ships_per_day},
        "E0": {(s, G, start_day): 1 for s in ships}, "L0": {},
        "end_price": {R: 0}, "c": 0,
    }


def days(choices):
    """Days on which a decision equals 1."""
    return sorted(key[-1] for key, value in choices.items() if value == 1)


def test_exercise_matches_the_hand_answer():
    sol = solve(exercise())
    assert sol["objective"] == pytest.approx(8_300_000)
    assert sum(sol["pieces"].values()) == pytest.approx(sol["objective"])


def test_empty_in_galveston_on_day_7():
    assert solve(exercise(start_day=7))["objective"] == pytest.approx(2_900_000)


def test_two_ships_share_the_ports():
    ships = ("Ship 1", "Ship 2")

    # With room for both, each ship follows the one-ship plan: 2 x 8.3.
    assert solve(exercise(ships, ships_per_day=2))["objective"] == pytest.approx(16_600_000)

    # With one ship per port per day they have to take turns, which costs money.
    sol = solve(exercise(ships, ships_per_day=1))
    assert sol["objective"] == pytest.approx(12_500_000)
    for name in ["x", "u"]:
        assert len(days(sol[name])) == len(set(days(sol[name])))


def test_late_trip_gets_the_end_value():
    data = exercise(start_day=9)
    data["end_price"], data["c"] = {R: 75}, 100_000
    sol = solve(data)
    # Load on day 9 at 70, arrive on day 12, two days late: 75 - 70 - 1 - 0.2
    assert days(sol["x"]) == [9]
    assert sol["objective"] == pytest.approx(3_800_000)


def test_ships_never_get_a_canal_that_is_too_small_or_closed():
    routes = {(G, R, "Shortcut"): {"leg": "loaded", "via": "Suez", "days": 1}}
    passages = {("VLCC", "Suez", "loaded"): False, ("Small", "Suez", "loaded"): True}
    AL, _ = allowed_trips({"Big": "VLCC", "Little": "Small"}, routes, passages, {("Suez", 2)}, 3)
    assert AL == [("Little", G, R, "Shortcut", t) for t in (0, 1, 3)]


def test_wrong_starting_port_is_an_error():
    data = exercise()
    data["E0"] = {("Ship 1", "Galvestn", 0): 1}
    with pytest.raises(ValueError):
        solve(data)
