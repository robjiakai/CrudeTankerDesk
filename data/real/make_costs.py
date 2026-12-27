"""Make the cost and distance tables for the real data set.

Run from the project folder:  python data/real/make_costs.py
It rewrites ports.csv, dues.csv, routes.csv, ship_classes.csv and passages.csv beside this script.
No prices are involved, so these five files can be shared.

Every number is marked SOURCED, ESTIMATED or ASSUMED. The links are in README.md, by the number in [brackets].
"""
from pathlib import Path

import pandas as pd

OUT = Path(__file__).parent

# ---- Ships: a VLCC carries 2 million barrels, a Suezmax 1 million ----
SPEED_KNOTS = {"loaded": 13.0, "empty": 12.5}                 # SOURCED [1], the same for both classes
FUEL_TONNES_PER_DAY = {
    "VLCC": {"loaded": 70, "empty": 53, "idle": 10},          # SOURCED [1]
    "Suezmax": {"loaded": 58, "empty": 44, "idle": 7},        # ESTIMATED: 54/65 of a VLCC at sea, from Baltic's CO2 figures [3]. Idle is ASSUMED
}
WEATHER_MARGIN = 1.05                                         # SOURCED [1], 5% more time at sea
FUEL_PRICE = 600           # ASSUMED, USD per tonne, one number for all years. Averages were 626 in 2024 and 535 in 2025 [2]

# ---- Suez toll, USD per passage, for a Suezmax ----
SUEZ_TONS = 78_000         # SOURCED range [12]: 74,000 to 83,000 canal tons for a Suezmax. ASSUMED middle
SUEZ_BRACKETS = [          # SOURCED [13], crude tankers from January 2024. Used for every year, though earlier tolls were lower
    # tons in the bracket, SDR per ton loaded, SDR per ton empty
    (5_000, 11.04, 9.40), (5_000, 7.82, 6.64), (10_000, 5.91, 5.04), (20_000, 2.93, 2.50),
    (30_000, 2.53, 2.14), (50_000, 2.17, 1.85),
]
DOLLARS_PER_SDR = 1.33     # ASSUMED, one number for all years


def suez_toll(leg):
    left, sdr = SUEZ_TONS, 0
    for tons, loaded, empty in SUEZ_BRACKETS:
        used = min(left, tons)
        sdr += used * (loaded if leg == "loaded" else empty)
        left -= used
    return int(round(sdr * DOLLARS_PER_SDR, -3))


# ---- Distances, nautical miles: (load, deliver, route): (miles, canal on the way) ----
# "searoute" means worked out with that package, which read 1% to 2% short where it could be checked.
ROUTES = {
    ("Galveston", "Rotterdam", "Atlantic"): (4_997, "none"),    # searoute
    ("Galveston", "Ningbo", "Cape"): (15_265, "none"),          # SOURCED [3], around the Cape of Good Hope
    ("Galveston", "Ningbo", "Suez"): (13_784, "Suez"),          # searoute
    ("Bonny", "Rotterdam", "Atlantic"): (4_474, "none"),        # SOURCED [3]
    ("Bonny", "Ningbo", "Cape"): (10_061, "none"),              # searoute
    ("Ras Tanura", "Rotterdam", "Cape"): (11_277, "none"),      # searoute
    ("Ras Tanura", "Rotterdam", "Suez"): (6_494, "Suez"),       # searoute
    ("Ras Tanura", "Ningbo", "Direct"): (5_897, "none"),        # SOURCED [3]
}

# ---- Days in port, all counted on the loaded trip, the same for both classes ----
LOADING_DAYS = {
    "Galveston": 10,       # SOURCED [4], 2018, for a VLCC: filled offshore from smaller ships, because a full one can't enter.
                           # A Suezmax should be quicker, but no figure was found, so its Galveston trips look a little slow
    "Ras Tanura": 2,       # SOURCED [1]
    "Bonny": 2,            # ASSUMED, as Ras Tanura
}
WAITING_DAYS = 1           # SOURCED [1], for Ras Tanura to Ningbo
UNLOADING_DAYS = 3         # SOURCED [1]

# ---- Dues, USD per call, by ship class ----
LIGHTERING_PER_BARREL = 0.50                             # SOURCED range, ASSUMED point: 0.35 to 0.50 [4] or 0.50 to 0.75 [5]
DOLLARS_PER_EURO = 1.10                                  # ASSUMED
YUAN_PER_DOLLAR = 7.0                                    # ASSUMED
NINGBO_TAX = 3.8                                         # SOURCED [7], yuan per net ton
BONNY_DUES = 1.28                                        # SOURCED [14], USD per gross ton, 2019. Other harbour charges are not included
SHIPS = {
    # UNLOADING is fuel for the pumps, tonnes: VLCC SOURCED [1], Suezmax ASSUMED half.
    # ROTTERDAM is SOURCED rates [6], euros. Gross and net tons are ASSUMED.
    # NINGBO_OTHER is pilots, tugs and berth, RAS_TANURA is all port charges: both ASSUMED, no figure found.
    "VLCC": dict(barrels=2_000_000, gross=160_000, net=100_000, unloading=330, rotterdam=216_000,
                 ningbo_other=150_000, ras_tanura=100_000),
    "Suezmax": dict(barrels=1_000_000, gross=81_000, net=50_000, unloading=165, rotterdam=109_000,
                    ningbo_other=100_000, ras_tanura=60_000),
}
LOCATIONS = [   # port, role, lat, lon
    ("Galveston", "load", 29.3, -94.7), ("Bonny", "load", 4.2, 7.1), ("Ras Tanura", "load", 26.7, 50.2),
    ("Rotterdam", "deliver", 52.0, 4.0), ("Ningbo", "deliver", 29.9, 122.0),
]


def make_dues():
    """Dues plus the fuel burned in port, for each port and class."""
    rows = []
    for ship_class, ship in SHIPS.items():
        idle = FUEL_TONNES_PER_DAY[ship_class]["idle"] * FUEL_PRICE
        pumps = ship["unloading"] * FUEL_PRICE
        charges = {
            "Galveston": LIGHTERING_PER_BARREL * ship["barrels"],
            "Bonny": BONNY_DUES * ship["gross"],
            "Ras Tanura": ship["ras_tanura"],
            "Rotterdam": ship["rotterdam"] * DOLLARS_PER_EURO + pumps,
            "Ningbo": NINGBO_TAX * ship["net"] / YUAN_PER_DOLLAR + ship["ningbo_other"] + pumps,
        }
        for port, usd in charges.items():
            if port in LOADING_DAYS:
                usd += (LOADING_DAYS[port] + WAITING_DAYS) * idle
            rows.append((port, ship_class, usd))
    return pd.DataFrame(rows, columns=["port", "class", "dues_usd"]).round({"dues_usd": -3})


def make_ports():
    # One ship a day at each port is ASSUMED. dues_usd is the VLCC's; dues.csv is what the desk uses.
    vlcc = make_dues().query("`class` == 'VLCC'").set_index("port")["dues_usd"]
    return pd.DataFrame([(port, role, lat, lon, vlcc[port], 1) for port, role, lat, lon in LOCATIONS],
                        columns=["port", "role", "lat", "lon", "dues_usd", "ships_per_day"])


def make_routes():
    rows = []
    for (load, deliver, route), (miles, via) in ROUTES.items():
        port_days = LOADING_DAYS[load] + WAITING_DAYS + UNLOADING_DAYS
        for start, end, leg, days in [(load, deliver, "loaded", port_days), (deliver, load, "empty", 0)]:
            sea_days = round(miles * WEATHER_MARGIN / (SPEED_KNOTS[leg] * 24))
            rows.append((start, end, route, via, miles, sea_days, days, suez_toll(leg) if via == "Suez" else 0))
    return pd.DataFrame(rows, columns=["from_port", "to_port", "route", "via", "nautical_miles",
                                       "sea_days", "port_days", "toll_usd"])


def make_ship_classes():
    return pd.DataFrame([{"class": name, **{f"{k}_usd_per_day": v * FUEL_PRICE for k, v in tonnes.items()}}
                         for name, tonnes in FUEL_TONNES_PER_DAY.items()])


def make_passages():
    # VLCC: a choice for this desk. An empty one can use Suez for a toll [8].
    # Suezmax in Panama: sources disagree on a loaded one, and the toll is not confirmed, so it stays closed both ways.
    return pd.DataFrame([("VLCC", "Suez", "no", "no"), ("VLCC", "Panama", "no", "no"),
                         ("Suezmax", "Suez", "yes", "yes"), ("Suezmax", "Panama", "no", "no")],
                        columns=["class", "passage", "loaded", "empty"])


if __name__ == "__main__":
    tables = {"ports": make_ports(), "dues": make_dues(), "routes": make_routes(),
              "ship_classes": make_ship_classes(), "passages": make_passages()}
    for name, table in tables.items():
        table.to_csv(OUT / f"{name}.csv", index=False)
        print(f"\n{name}.csv\n{table.to_string(index=False)}")
