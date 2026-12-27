"""How many barrels of Brent futures to sell for each barrel of cargo.

Fit on the training years only. Each change looks trip_days ahead, which is
fine for fitting on past years but must never see the test years:
    train = training_tables("data/real")
    ratios = fit_hedge_ratios(train["prices"], train["futures"], {"Rotterdam": 31, "Ningbo": 65})

To score a finished backtest with those ratios instead of one for one, see score_hedge.
"""

import pandas as pd
from sklearn.linear_model import LinearRegression

def fit_hedge_ratios(history, futures, trip_days):
    """Barrels of futures to sell per barrel of cargo, for each delivery port.
    trip_days is {port: days}, such as {"Rotterdam": 31, "Ningbo": 65}"""
    brent = futures.set_index("date")["price_usd_per_bbl"].sort_index()
    ratios = {}
    for port, days in trip_days.items():
        price = (history[history["port"] == port]
                 .set_index("date")["price_usd_per_bbl"].sort_index())

        port_change = price.shift(-days) - price   # port price `days` later, minus today
        oil_change = brent.shift(-days) - brent    # the same for Brent

        X = oil_change.dropna().to_numpy().reshape(-1, 1)
        y = port_change.dropna().to_numpy()
        model = LinearRegression().fit(X, y)
        ratios[port] = float(model.coef_[0])
    return ratios


def without_roll_jumps(futures, guide):
    """Futures prices as one contract after another would have paid, without the jump on roll days.

    futures   the futures table, with its roll column
    guide     Brent spot, a price for every day

    On a roll day the series changes to the next month's contract. That contract
    may cost $2 less, but nobody earned $2: the desk closes the old one and sells the
    new one at the same moment. Only one contract is free, so the real move that day
    is unknown. ESTIMATED: it is taken to be the same as Brent spot's.
    The changes in this series mean something. Its level does not.
    """
    price = futures.set_index("date")["price_usd_per_bbl"].sort_index()
    roll = futures.set_index("date")["roll"].sort_index() == "yes"
    move = price.diff().where(~roll, guide.reindex(price.index).diff())
    return price.iloc[0] + move.fillna(0).cumsum()


def score_hedge(results, price, ratio, cost=0.0):
    """Hedge the trips of a finished backtest again. Returns new results, in the same three tables.

    results   what run_backtest returns
    price     {date: futures price}, or a Series, used for the gains and losses
    ratio     ratio(port, day) gives the barrels of futures sold per barrel of cargo,
              for a cargo loaded that day and bound for that port. 0 is no hedge, 1 is one for one
    cost      USD per barrel of futures, charged on loading for the whole hedge

    No strategy looks at its hedge, so the moves and the cash stay as they are.
    """
    trades, profit = results["trades"].copy(), results["profit"].copy()
    days = pd.DatetimeIndex(profit["date"])
    price = pd.Series(price).reindex(days)
    hedge = pd.Series(0.0, index=days)
    trades["hedge_usd"] = 0.0

    for _, own in trades[trades["action"].isin(["load and sail", "sell"])].groupby("ship"):
        for load, sale in zip(own.index[::2], [*own.index[1::2], None]):   # a ship loads, sells, loads, sells...
            day, port = trades.at[load, "date"], trades.at[load, "to_port"]
            short = trades.at[load, "barrels"] * ratio(port, day)          # barrels of futures sold
            made = -short * (price[day:] - price[day] + cost)              # so far, each day
            if sale is not None:
                sold = trades.at[sale, "date"]
                made[sold:] = made[sold]                                   # bought back, so it stops moving
                trades.at[sale, "hedge_usd"] = made[sold]
            hedge[day:] += made

    profit["hedge_usd"] = hedge.to_numpy()
    profit["hedged_profit_usd"] = profit["profit_usd"] + profit["hedge_usd"]
    return {**results, "trades": trades, "profit": profit}
