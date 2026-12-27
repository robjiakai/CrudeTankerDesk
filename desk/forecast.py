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

The Kalman filter plugs in the same way, with fit_kalman and forecast_kalman.
To fit again each year instead of once, see by_year.
"""

import numpy as np
import pandas as pd
from scipy.optimize import minimize   # comes with scikit-learn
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


# ---------------- The Kalman filter ----------------
# gap seen today  = average + slow part + wobble
# slow part today = phi * slow part yesterday + a small random move
#
# Only the slow part lasts, so only the slow part is forecast. The average drifts: each day it is the
# mean of the year before. notebooks/7_better_forecast.ipynb explains the filter and picks the year,
# and notebooks/8_hedge_and_forecast_profit.ipynb walks through one port by hand.

AVERAGE_DAYS = 365   # picked by forecast error in notebook 7. None means all past days

def drifting_average(gap, days=AVERAGE_DAYS):
    """Returns the mean of the `days` gaps before each day, never the day itself.

    It is one longer than gap: the last entry is the average to use for tomorrow.
    Early on it uses the days there are, and the first day just gets its own gap.
    """
    gap = pd.Series(gap, dtype=float)
    past = gap.expanding() if days is None else gap.rolling(days, min_periods=1)
    return np.concatenate([gap[:1], past.mean()])

def kalman(gap, seen, average, phi, slow_var, wobble_var):
    """Returns the slow part each day, using that day and earlier, and a score to minimise.

    seen         False on a day with a carried-over price: predict only, there is nothing to learn from
    average      one number, or one for each day, that the slow part drifts back to
    slow_var     variance of the slow part's daily random move
    wobble_var   variance of the wobble
    """
    average = np.broadcast_to(average, len(gap))
    slow, var, score = 0.0, slow_var / (1 - phi ** 2), 0.0   # var is how unsure we are about the slow part
    path = np.empty(len(gap))
    for t in range(len(gap)):
        slow, var = phi * slow, phi ** 2 * var + slow_var      # predict
        if seen[t]:
            surprise = gap[t] - average[t] - slow
            surprise_var = var + wobble_var
            gain = var / surprise_var
            slow, var = slow + gain * surprise, (1 - gain) * var   # correct
            score += np.log(surprise_var) + surprise ** 2 / surprise_var   # -2 log likelihood, without the constant
        path[t] = slow
    return path, score

def gaps_and_seen(history, futures):
    """Returns {port: (gaps by day, True on days when port and futures prices were both published)}"""
    table = add_gaps(history, futures).sort_values("date")
    table["seen"] = True
    if "filled" in history and "filled" in futures:   # the made-up prices have no closed days
        futures_filled = table["date"].map(futures.set_index("date")["filled"])
        table["seen"] = (table["filled"] == "no") & (futures_filled == "no")
    return {port: (rows["gap"].to_numpy(), rows["seen"].to_numpy()) for port, rows in table.groupby("port")}

def fit_filter(gap, seen, average):
    """Fits phi and the two variances for one port: the values that make the past gaps most likely"""
    def unpack(x):   # keeps phi between 0 and just under 1, and the variances above 0
        return 0.9999 / (1 + np.exp(-x[0])), np.exp(x[1]), np.exp(x[2])

    starts = [(4, -2, 0), (3, 0, -2), (2, -1, -1)]   # several, in case a search gets stuck
    fits = [minimize(lambda x: kalman(gap, seen, average, *unpack(x))[1], start, method="Nelder-Mead",
                     options={"maxiter": 2000, "xatol": 1e-4, "fatol": 1e-4}) for start in starts]
    phi, slow_var, wobble_var = unpack(min(fits, key=lambda fit: fit.fun).x)
    return {"phi": float(phi), "slow_var": float(slow_var), "wobble_var": float(wobble_var)}

def fit_kalman(history, futures, average_days=AVERAGE_DAYS):
    """Fits the filter to each port's gap, measured from its drifting average"""
    return {port: {"average_days": average_days, **fit_filter(gap, seen, drifting_average(gap, average_days)[:-1])}
            for port, (gap, seen) in gaps_and_seen(history, futures).items()}

def forecast_kalman(history, window, futures, models):
    """Finds today's slow part, shrinks it by phi for each day ahead, then adds the average and the last known oil price.

    phi and the variances were fitted earlier. The average is worked out from the days before today,
    so it keeps up between fits. It stays the same over the window.
    """
    oil = float(futures.sort_values("date")["price_usd_per_bbl"].iloc[-1])
    forecasts = {}
    for port, (gap, seen) in gaps_and_seen(history, futures).items():
        fitted = dict(models[port])
        average = drifting_average(gap, fitted.pop("average_days"))
        slow = float(kalman(gap, seen, average[:-1], **fitted)[0][-1])
        for t in range(window + 1):   # day 0 is already one step after the last known gap
            slow = fitted["phi"] * slow
            forecasts[(port, t)] = oil + float(average[-1]) + slow
    return forecasts


# ---------------- Fitting again each year ----------------
def by_year(history, window, futures, forecast, models):
    """Uses the models of the year being planned from: models is {year: models fitted on the days before it}

        partial(by_year, forecast=forecast_kalman, models={2021: ..., 2022: ...})
    """
    today = history["date"].max() + pd.Timedelta(days=1)
    return forecast(history, window, futures, models=models[today.year])
