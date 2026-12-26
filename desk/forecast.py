"""Expected prices for the days ahead.

A forecast takes past prices only and returns {(port, t): expected price} for
days t = 0..window, where day 0 is the start day. A better forecast can replace
hold_flat as long as it takes and returns the same things.
"""


def hold_flat(history, window):
    """Every port keeps its last known price for the whole window."""
    last = history.sort_values("date").groupby("port")["price_usd_per_bbl"].last()
    return {(port, t): float(price) for port, price in last.items() for t in range(window + 1)}
