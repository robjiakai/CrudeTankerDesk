"""Run from the project folder: python -m pytest

How published prices become port prices. Every number here is made up, so the
tests run without the real files.
"""
import pandas as pd
import pytest

from desk.config import REAL_FLEET, REAL_PORTS
from desk.forecast import hold_flat
from desk.load_data import ROOT, build_data, load_tables, prices_before
from desk.real_prices import make_prices

PORTS = pd.DataFrame([("Galveston", "WTI", "wti_cushing", 1.0, "estimated"), ("Ningbo", "sour", "sc_shanghai", 0.0, "real")],
                     columns=["port", "grade", "series", "add_usd", "kind"])
FRIDAY, MONDAY, TUESDAY = "2020-01-31", "2020-02-03", "2020-02-04"


def rows(name, prices, contract=None, volume=None):
    return [{"date": day, "series": name, "contract": contract, "price": price, "volume": volume}
            for day, price in prices.items()]


def published():
    return pd.DataFrame(
        rows("wti_cushing", {FRIDAY: 50.0, MONDAY: -37.0, TUESDAY: 10.0})
        + rows("brent_futures", {FRIDAY: 60.0, MONDAY: 55.0, TUESDAY: 56.0})
        + rows("yuan_per_usd", {FRIDAY: 7.0, TUESDAY: 8.0})
        + rows("sc_shanghai", {FRIDAY: 420.0, TUESDAY: 400.0}, "2003", 9)
        + rows("sc_shanghai", {FRIDAY: 350.0, MONDAY: 490.0}, "2004", 5)
        + rows("sc_shanghai", {TUESDAY: 480.0}, "2004", 2))


def port_price(prices, port, day):
    return prices.set_index(["port", "date"]).loc[(port, pd.Timestamp(day))]


def make(series):
    return make_prices(series, PORTS, first=FRIDAY, last=TUESDAY)


def test_closed_days_keep_the_last_price_and_say_so():
    prices, futures = make(published())
    assert len(prices) == 5 * 2 and len(futures) == 5
    sunday = port_price(prices, "Galveston", "2020-02-02")
    assert (sunday["price_usd_per_bbl"], sunday["filled"]) == (51.0, "yes")
    assert port_price(prices, "Galveston", MONDAY)["filled"] == "no"


def test_a_negative_price_is_kept():
    prices, _ = make(published())
    assert port_price(prices, "Galveston", MONDAY)["price_usd_per_bbl"] == -36.0


def test_shanghai_uses_the_most_traded_month_and_never_goes_back():
    prices, _ = make(published())
    assert port_price(prices, "Ningbo", FRIDAY)["price_usd_per_bbl"] == 420 / 7
    assert port_price(prices, "Ningbo", MONDAY)["price_usd_per_bbl"] == 490 / 7   # no rate that day, so Friday's
    assert port_price(prices, "Ningbo", TUESDAY)["price_usd_per_bbl"] == 480 / 8  # 2003 trades more again


def test_later_prices_change_nothing_earlier():
    before, oil_before = make(published())
    series = published()
    series.loc[series["date"] == TUESDAY, ["price", "volume"]] = [999, 1]
    after, oil_after = make(series)
    for old, new in [(before, after), (oil_before, oil_after)]:
        pd.testing.assert_frame_equal(old[old["date"] < TUESDAY], new[new["date"] < TUESDAY])


def test_the_new_contract_is_flagged():
    _, futures = make(published())
    assert list(futures.loc[futures["roll"] == "yes", "date"]) == [pd.Timestamp(FRIDAY), pd.Timestamp(MONDAY)]


def test_a_price_is_needed_from_the_first_day():
    with pytest.raises(ValueError, match="No price yet on 2020-01-30"):
        make_prices(published(), PORTS, first="2020-01-30")
    with pytest.raises(ValueError, match="no series called"):
        make_prices(published(), PORTS.assign(series="dubai"), first=FRIDAY)


# ---------------- A series with holes and typos ----------------
DAYS = pd.bdate_range("2020-01-01", "2020-03-31")
BONNY = pd.DataFrame([("Bonny", "Bonny Light", "bonny_light", "brent_spot", 0.0, "real")],
                     columns=["port", "grade", "series", "fill_from", "add_usd", "kind"])


def bonny_case(change=None):
    """Brent spot starts at 60 and gains 1 a day. Bonny is 2 above it, apart from the days in change."""
    brent = {f"{day:%Y-%m-%d}": 60.0 + i for i, day in enumerate(DAYS)}
    bonny = {day: price + 2 for day, price in brent.items()} | (change or {})
    return pd.DataFrame(rows("brent_spot", brent) + rows("brent_futures", brent)
                        + rows("bonny_light", {day: price for day, price in bonny.items() if price is not None})), brent


def bonny_prices(change=None):
    series, brent = bonny_case(change)
    return make_prices(series, BONNY, first="2020-01-01")[0], brent


def test_a_typo_and_a_hole_follow_brent():
    typo, hole = "2020-02-12", ["2020-02-20", "2020-02-21"]
    prices, brent = bonny_prices({typo: 20.0, **{day: None for day in hole}})
    for day in [typo, *hole]:
        row = port_price(prices, "Bonny", day)
        assert (row["price_usd_per_bbl"], row["filled"]) == (brent[day] + 2, "yes")
    assert port_price(prices, "Bonny", "2020-02-13")["filled"] == "no"


def test_a_lasting_move_is_believed_after_a_week():
    late = [f"{day:%Y-%m-%d}" for day in DAYS if day >= pd.Timestamp("2020-02-10")]
    _, brent = bonny_case()
    prices, _ = bonny_prices({day: brent[day] + 22 for day in late})
    assert port_price(prices, "Bonny", late[0])["price_usd_per_bbl"] == brent[late[0]] + 2
    assert port_price(prices, "Bonny", late[6])["price_usd_per_bbl"] == brent[late[6]] + 22


def test_later_bonny_prices_change_nothing_earlier():
    before, _ = bonny_prices({"2020-02-20": None})
    after, _ = bonny_prices({"2020-02-20": None, "2020-02-21": 5.0, "2020-02-24": 300.0})
    pd.testing.assert_frame_equal(before[before["date"] < "2020-02-21"], after[after["date"] < "2020-02-21"])


# ---------------- A series that is only good once a month ----------------
RAS_TANURA = pd.DataFrame([("Ras Tanura", "Arab Light", "brent_futures", "dubai_futures", 0.0, "estimated")],
                          columns=["port", "grade", "series", "add_monthly", "add_usd", "kind"])


def dubai_case(change=None):
    """Brent futures gain 1 a day. Dubai is 1 below them in January, 3 below in February, 5 below in March."""
    brent = {f"{day:%Y-%m-%d}": 60.0 + i for i, day in enumerate(DAYS)}
    dubai = {day: price + 1 - 2 * int(day[5:7]) for day, price in brent.items()} | (change or {})
    return pd.DataFrame(rows("brent_futures", brent) + rows("dubai_futures", dubai)), brent


def test_dubai_is_read_on_the_second_trading_day_only():
    frozen = {"2020-02-03": 0.0, "2020-02-20": 0.0}   # the first trading day, and one late in the month
    series, brent = dubai_case(frozen)
    prices, _ = make_prices(series, RAS_TANURA, first="2020-01-02")
    for day, below in [("2020-01-31", 1), ("2020-02-03", 1), ("2020-02-04", 3), ("2020-02-20", 3), ("2020-03-02", 3), ("2020-03-03", 5)]:
        assert port_price(prices, "Ras Tanura", day)["price_usd_per_bbl"] == brent[day] - below


def test_a_later_dubai_price_changes_nothing_earlier():
    before, _ = make_prices(dubai_case()[0], RAS_TANURA, first="2020-01-02")
    after, _ = make_prices(dubai_case({"2020-03-03": 0.0})[0], RAS_TANURA, first="2020-01-02")
    early = before["date"] < "2020-03-03"
    pd.testing.assert_frame_equal(before[early], after[early])
    assert not before.equals(after)


def test_a_missing_month_is_an_error():
    series, _ = dubai_case()
    february = (series["series"] == "dubai_futures") & series["date"].str.startswith("2020-02")
    with pytest.raises(ValueError, match="month missing"):
        make_prices(series[~february], RAS_TANURA, first="2020-01-02")


# ---------------- The real folder ----------------
HAS_PRICES = (ROOT / "data/real/series_prices.csv").exists()


@pytest.fixture(scope="module")
def real():
    if not HAS_PRICES:
        pytest.skip("the real prices are not downloaded")
    return load_tables("data/real")


def test_only_the_suezmaxes_may_use_suez(real):
    data = build_data(real, hold_flat(prices_before(real["prices"], "2022-01-01"), 60), window=60)
    classes = {ship["ship"]: ship["class"] for ship in REAL_FLEET}
    through_suez = {trip[0] for trip in data["AL"] + data["AE"] if trip[3] == "Suez"}
    assert through_suez == {ship for ship, ship_class in classes.items() if ship_class == "Suezmax"}
    assert data["Q"]["Ship 1"] == 2_000_000 and data["Q"]["Ship 3"] == 1_000_000
    # A Suezmax pays its own fuel, toll and dues.
    assert data["CL"]["Ship 3", "Ras Tanura", "Rotterdam", "Suez"] == 22 * 34_800 + 406_000 + 73_000 + 219_000


def test_the_real_folder_loads(real):
    tables = real
    assert set(tables["prices"]["port"]) == set(REAL_PORTS)
    assert tables["prices"]["date"].min() == pd.Timestamp("2018-03-26")
