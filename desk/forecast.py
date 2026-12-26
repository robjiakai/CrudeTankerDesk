"""Expected prices for the days ahead.

A forecast takes past prices only and returns {(port, t): expected price} for
days t = 0..window, where day 0 is the start day. The last known price is from
the day before. The daily loop calls forecast(history, window, futures), where
futures is the past oil price. A better forecast can replace hold_flat as long
as it takes and returns the same things.

To use the AR(1), fit it on the training years, then fix models with partial:
    train = training_tables("data/dummy_5y")
    models = fit_ar_1(train["prices"], train["futures"])
    run_backtest(tables, forecast=partial(forcast_ar_1, models=models), start=...)
"""

from sklearn.linear_model import LinearRegression

def hold_flat(history, window, futures=None):
    """Every port keeps its last known price for the whole window."""
    last = history.sort_values("date").groupby("port")["price_usd_per_bbl"].last()
    return {(port, t): float(price) for port, price in last.items() for t in range(window + 1)}

def add_gaps(history, futures):
    """Adds a gap column: port price minus the oil price on the same day"""
    oil = futures.set_index("date")["price_usd_per_bbl"]
    return history.assign(gap=history["price_usd_per_bbl"] - history["date"].map(oil))

def fit_ar_1(history, futures):
    """Fits an Ar(1) to each port's gap independently"""
    models = {}
    for port, group in add_gaps(history, futures).groupby("port"):
        gaps = (group.sort_values("date")["gap"].dropna().to_numpy())
        X = gaps[:-1].reshape(-1, 1)
        y = gaps[1:]
        model = LinearRegression()
        model.fit(X, y)
        models[port] = {
            "c": float(model.intercept_),
            "phi": float(model.coef_[0])
        }
    return models

def forcast_ar_1(history, window, futures, models):
    """Forecasts gaps using the fitted AR(1) models, then adds back the last known oil price"""
    last = (add_gaps(history, futures).sort_values("date").groupby("port")["gap"].last())
    oil = float(futures.sort_values("date")["price_usd_per_bbl"].iloc[-1])
    forecasts = {}
    for port, gap in last.items():
        c = models[port]["c"]
        phi = models[port]["phi"]
        gap = float(gap)
        for t in range(window + 1):   # day 0 is already one step after the last known gap
            gap = c + phi * gap
            forecasts[(port, t)] = oil + gap
    return forecasts
