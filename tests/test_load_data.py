"""Run from the project folder: python -m pytest"""
import pandas as pd
import pytest

from desk.config import DESKS, FLEET, REAL_FLEET, REAL_PORTS, TEST_START
from desk.forecast import hold_flat
from desk.load_data import build_data, load_tables, prices_before, training_tables
from desk.optimizer import solve

FOLDER, START, SHORT = "data/dummy", "2024-07-01", 60   # 60 days fits the small Gurobi licence
G, R, N = "Galveston", "Rotterdam", "Ningbo"


@pytest.fixture
def tables():
    return load_tables(FOLDER)


def make(tables, start=START, window=SHORT, **settings):
    expected = hold_flat(prices_before(tables["prices"], start), window)
    return build_data(tables, expected, window=window, **settings)


def test_costs_and_days_match_the_tables(tables):
    data = make(tables)
    assert data["n"][G, R, "Atlantic"] == 16 + 4
    assert data["CL"]["Ship 1", G, R, "Atlantic"] == 16 * 33_000 + 200_000 + 400_000
    assert data["CE"]["Ship 1", N, G, "Cape"] == 50 * 27_500
    assert (data["I"], data["J"]) == ([G], [R, N])


def test_model_runs_on_the_dummy_data(tables):
    sol = solve(make(tables))
    assert sol["status"] == "OPTIMAL"
    assert sum(sol["pieces"].values()) == pytest.approx(sol["objective"])


def test_future_prices_change_nothing(tables):
    before = make(tables)
    prices = tables["prices"]
    prices.loc[prices["date"] >= START, "price_usd_per_bbl"] = 999
    assert make(tables) == before

    yesterday = prices[(prices["date"] == "2024-06-30") & (prices["port"] == G)]
    assert before["Buy"][G, 0] == before["Buy"][G, SHORT] == yesterday["price_usd_per_bbl"].item()


def test_a_canal_route_is_never_offered(tables):
    canal = {"from_port": G, "to_port": N, "route": "Canal", "via": "Suez",
             "sea_days": 1, "port_days": 1, "toll_usd": 0}
    tables["routes"] = pd.concat([tables["routes"], pd.DataFrame([canal])], ignore_index=True)
    data = make(tables)
    assert (G, N, "Canal") in data["n"]
    assert all(trip[3] != "Canal" for trip in data["AL"])


def test_dropping_a_port_needs_only_the_config(tables):
    assert make(tables, ports=[G, R])["J"] == [R]


@pytest.mark.parametrize("table, change, message", [
    ("prices", lambda t: t.drop(index=30), "no price on 1 days, first 2024-01-11"),
    ("prices", lambda t: pd.concat([t, t.tail(1)]), "twice"),
    ("prices", lambda t: t.replace({"port": {N: "Ningo"}}), "Ningo"),
    ("prices", lambda t: t.assign(price_usd_per_bbl=t["price_usd_per_bbl"].where(t.index != 5)), "blank on line 7"),
    ("futures", lambda t: t.drop(index=30), "no price on 1 days, first 2024-01-31"),
    ("ports", lambda t: t.drop(columns="dues_usd"), "no column"),
    ("passages", lambda t: t.assign(empty="maybe"), "maybe"),
])
def test_bad_tables_are_errors(tables, tmp_path, table, change, message):
    for name, good in tables.items():
        (change(good) if name == table else good).to_csv(tmp_path / f"{name}.csv", index=False)
    with pytest.raises(ValueError, match=message):
        load_tables(tmp_path)


def test_each_folder_gets_its_own_desk(tables):
    """Adding ports and ships for real prices must not reach the made-up sets."""
    for folder in ["data/dummy", "data/dummy_5y"]:
        made_up = load_tables(folder)
        assert list(made_up["desk_ports"]["port"]) == [G, R, N]
        assert made_up["fleet"].to_dict("records") == FLEET
    assert DESKS["data/real"] == (REAL_PORTS, REAL_FLEET)


def test_dues_can_differ_by_ship_class(tables):
    dues = pd.DataFrame([(port, "VLCC", usd) for port, usd in [(G, 5), (R, 7), (N, 9)]], columns=["port", "class", "dues_usd"])
    assert make({**tables, "dues": dues})["CL"]["Ship 1", G, R, "Atlantic"] == 16 * 33_000 + 5 + 7
    with pytest.raises(ValueError, match="dues.csv has no row"):
        make({**tables, "dues": dues[dues["port"] != R]})


def test_start_day_needs_a_price_the_day_before(tables):
    for day in ["2024-01-01", "2026-01-15"]:
        with pytest.raises(ValueError, match="No price for the day before"):
            prices_before(tables["prices"], day)


def test_training_tables_stop_before_the_split():
    folder = "data/dummy_5y"
    split, everything, train = pd.Timestamp(TEST_START[folder]), load_tables(folder), training_tables(folder)
    for name in ["prices", "futures"]:
        assert train[name]["date"].max() == split - pd.Timedelta(days=1)
        assert (everything[name]["date"] >= split).any()
    assert train["prices"]["date"].nunique() == 3 * 365
    with pytest.raises(ValueError, match="no split date"):
        training_tables(FOLDER)
