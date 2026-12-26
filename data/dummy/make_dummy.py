"""Make the dummy data set. EVERY NUMBER HERE IS MADE UP OR A ROUGH ASSUMPTION.

Run from the project folder:  python data/dummy/make_dummy.py
It rewrites the six CSV files beside this script. Same seed, same files.

Prices: one shared oil price plus a gap for each port.
    oil[t]       = oil[t-1] * exp(noise)                                random walk
    gap[port, t] = mean + keep * (gap[port, t-1] - mean) + noise        pulled back to its mean
    price        = oil + gap
    futures      = oil, one price used to hedge every cargo
"""
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).parent
SEED = 12  # picked because the best destination changes often in both years

# ---- Prices, USD per barrel ----
START = "2024-01-01"
DAYS = 730                 # calendar days, weekends included
OIL_START = 70.0
OIL_DAILY_VOL = 0.01       # 1% a day, calmer than real crude
GAP_HALF_LIFE = 45         # days for a gap to close halfway back to its mean
GAPS = {                   # port: (mean, usual spread around the mean)
    "Galveston": (0.0, 0.3),
    "Rotterdam": (1.1, 0.8),
    "Ningbo": (3.2, 1.6),
}

# ---- Ships and sea distances ----
SPEED_KNOTS = 13
PORT_DAYS = 4              # loading plus unloading, added to every trip
FUEL_PRICE = 550           # USD per tonne
FUEL_TONNES_PER_DAY = {"loaded": 60, "empty": 50, "idle": 15}
NAUTICAL_MILES = {         # approximate, no canals
    ("Galveston", "Rotterdam", "Atlantic"): 5_000,
    ("Galveston", "Ningbo", "Cape"): 15_500,   # around the Cape of Good Hope
}


def make_ports():
    return pd.DataFrame(
        [   # port, role, lat, lon, dues per call, ships per day
            ("Galveston", "load", 29.3, -94.7, 200_000, 1),
            ("Rotterdam", "deliver", 52.0, 4.0, 400_000, 1),
            ("Ningbo", "deliver", 29.9, 122.0, 300_000, 1),
        ],
        columns=["port", "role", "lat", "lon", "dues_usd", "ships_per_day"],
    )


def make_routes():
    rows = []
    for (a, b, route), miles in NAUTICAL_MILES.items():
        sea_days = round(miles / (SPEED_KNOTS * 24))
        for start, end in [(a, b), (b, a)]:
            rows.append((start, end, route, "none", miles, sea_days, PORT_DAYS, 0))
    return pd.DataFrame(
        rows,
        columns=["from_port", "to_port", "route", "via", "nautical_miles",
                 "sea_days", "port_days", "toll_usd"],
    )


def make_ship_classes():
    fuel = {f"{k}_usd_per_day": v * FUEL_PRICE for k, v in FUEL_TONNES_PER_DAY.items()}
    return pd.DataFrame([{"class": "VLCC", **fuel}])


def make_passages():
    return pd.DataFrame(
        [("VLCC", "Suez", "no", "no"), ("VLCC", "Panama", "no", "no")],
        columns=["class", "passage", "loaded", "empty"],
    )


def make_oil(rng):
    """The shared oil price. It uses the first random numbers, so the same seed gives the same oil."""
    steps = rng.normal(0, OIL_DAILY_VOL, DAYS)
    steps[0] = 0
    return OIL_START * np.exp(np.cumsum(steps))


def make_futures():
    oil = make_oil(np.random.default_rng(SEED))
    return pd.DataFrame({"date": pd.date_range(START, periods=DAYS),
                         "price_usd_per_bbl": oil.round(2), "kind": "simulated"})


def make_prices():
    rng = np.random.default_rng(SEED)
    dates = pd.date_range(START, periods=DAYS)
    oil = make_oil(rng)

    keep = 0.5 ** (1 / GAP_HALF_LIFE)
    tables = []
    for port, (mean, spread) in GAPS.items():
        # This noise size makes the gap's long-run standard deviation equal `spread`.
        noise = rng.normal(0, spread * np.sqrt(1 - keep**2), DAYS)
        gap = np.empty(DAYS)
        gap[0] = mean
        for t in range(1, DAYS):
            gap[t] = mean + keep * (gap[t - 1] - mean) + noise[t]
        tables.append(pd.DataFrame({
            "date": dates, "port": port,
            "price_usd_per_bbl": (oil + gap).round(2), "kind": "simulated",
        }))
    return pd.concat(tables).sort_values(["date", "port"])


if __name__ == "__main__":
    tables = {
        "ports": make_ports(),
        "routes": make_routes(),
        "ship_classes": make_ship_classes(),
        "passages": make_passages(),
        "prices": make_prices(),
        "futures": make_futures(),
    }
    for name, table in tables.items():
        table.to_csv(OUT / f"{name}.csv", index=False)
        print(f"{name}.csv: {len(table)} rows")
