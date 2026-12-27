"""Turn published prices into one price per port per day.

data/real holds two price tables instead of prices.csv and futures.csv:
    series_prices.csv   every published price, untouched (made by download_prices.py)
    port_prices.csv     which port uses which series, and what is added to it
load_tables calls make_prices on them, so changing a line of port_prices.csv is
enough to change a port's price. Nothing has to be rebuilt.

NO LOOKING AHEAD
    Markets close on different days. A closed day keeps the last published price,
    never a later one, and says so in the filled column. On weekends every price
    is a filled one.
    A day's prices are not from the same hour: Shanghai settles at 15:00 in China,
    about half a day before New York. Decisions use yesterday's prices, so by then
    all of them are out.

A SERIES WITH HOLES AND TYPOS, such as Bonny Light: the fill_from column names a cleaner series
    The usual difference between the two is the median over the last RECENT published days.
    A price more than TYPO away from it is dropped. The typo itself is in the next days'
    median, so a lasting move is believed after about a week, and one bad day changes little.
    On days without a price, use the cleaner series plus the usual difference, marked as filled.

A SERIES THAT IS ONLY GOOD ONCE A MONTH, such as Dubai futures: the add_monthly column
    Dubai futures seem to pay out on the month's average, so within a month their price moves less
    and less, and it nearly stops at the end. Their difference from the port's daily series is taken
    on the second trading day of each month and kept until the next one.
"""
import pandas as pd

HEDGE = "brent_futures"     # the oil price: for hedged profit, and for the gaps in a forecast
FIRST_DAY = "2018-03-26"    # the first day with a Shanghai price
RECENT = 10                 # published days that make up a "usual" difference
TYPO = 12                   # ASSUMED, USD: a price this far from its usual difference is taken as a typo


def make_prices(series, ports, first=FIRST_DAY, last=None):
    """Return (prices, futures) with a row for every calendar day.

    series   the rows of series_prices.csv
    ports    the rows of port_prices.csv
    first, last   the days to cover. last defaults to the last published price

    prices has date, port, price_usd_per_bbl, kind, grade, filled ("yes" or "no")
    futures has date, price_usd_per_bbl, kind, filled, roll ("yes" on the first day of a new contract)
    """
    series = series.assign(date=pd.to_datetime(series["date"], format="%Y-%m-%d"))
    days = pd.date_range(first, last or series["date"].max(), name="date")

    tables = []
    for port in ports.to_dict("records"):
        price = one_series(series, port["series"])
        published = price.index
        if isinstance(port.get("fill_from"), str):     # blank for most ports
            price, published = clean_and_fill(price, one_series(series, port["fill_from"]))
        if isinstance(port.get("add_monthly"), str):
            price = (price + start_of_month_difference(one_series(series, port["add_monthly"]), price)).dropna()
        tables.append(fill_forward(price + port["add_usd"], days, published)
                      .assign(port=port["port"], kind=port["kind"], grade=port["grade"]))
    prices = pd.concat(tables).sort_values(["date", "port"], ignore_index=True)

    published = one_series(series, HEDGE)
    futures = fill_forward(published, days, published.index).assign(kind="real")
    futures["roll"] = futures["date"].isin(roll_days(published.index)).map({True: "yes", False: "no"})
    return prices, futures


def one_series(series, name):
    """One series in USD per barrel, a value for each day it was published."""
    rows = series[series["series"] == name]
    if rows.empty:
        raise ValueError(f"series_prices.csv has no series called {name}")
    if name == "sc_shanghai":
        yuan = most_traded(rows)
        rate = one_series(series, "yuan_per_usd")
        return yuan / rate.reindex(rate.index.union(yuan.index)).ffill()[yuan.index]
    return rows.set_index("date")["price"].sort_index()


def clean_and_fill(price, guide):
    """Return (prices, days really published). See "holes and typos" at the top. Looks only backwards."""
    difference = price - guide.reindex(guide.index.union(price.index)).ffill()[price.index]
    usual = difference.rolling(RECENT, min_periods=3).median().shift(1)
    good = ~((difference - usual).abs() > TYPO)   # the first days have nothing to compare with, so they are kept
    price, usual_now = price[good], difference[good].rolling(RECENT, min_periods=1).median()

    gaps = guide.index.difference(price.index)
    filled = guide[gaps] + usual_now.reindex(usual_now.index.union(gaps)).ffill()[gaps]
    return pd.concat([price, filled.dropna()]).sort_index(), price.index


def start_of_month_difference(price, daily):
    """price minus daily on the second trading day of each month, kept until the next month's.

    Second, because on the first one of the two contracts may not have changed month yet.
    """
    difference = (price - daily).dropna()
    second = difference[difference.groupby(difference.index.to_period("M")).cumcount() == 1]
    if second.empty or (second.index.to_series().diff().dt.days > 40).any():
        raise ValueError("A monthly difference has a month missing")
    return second.reindex(second.index.union(daily.index)).ffill()[daily.index]


def most_traded(rows):
    """The settlement of the most traded contract each day, never going back to an earlier month.

    Volume moves from one contract to the next in a few days. Without the second rule
    the price would jump back and forth between two months while it does.
    """
    busiest = rows.loc[rows.groupby("date")["volume"].idxmax()].set_index("date")["contract"].astype(int).cummax()
    price = rows.assign(contract=rows["contract"].astype(int)).set_index(["date", "contract"])["price"]
    return pd.Series([price[key] for key in busiest.items()], index=busiest.index)


def fill_forward(prices, days, published):
    """Every calendar day, with the last price on days without one. Days not in published count as filled."""
    known = prices.reindex(prices.index.union(days)).ffill().reindex(days)
    if known.isna().any():
        raise ValueError(f"No price yet on {known.isna().idxmax():%Y-%m-%d}")
    return pd.DataFrame({"date": days, "price_usd_per_bbl": known.round(2).to_numpy(),
                         "filled": ["no" if day in published else "yes" for day in days]})


def roll_days(trading_days):
    """The first trading day of each month, when the front month Brent future becomes the next contract.

    The price can jump that day without oil moving. The jump is flagged, not removed:
    that would take the prices of both contracts, and the free series has only one.
    """
    days = pd.Series(trading_days, index=trading_days)
    return days.groupby(trading_days.to_period("M")).min()
