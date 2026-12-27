"""
load_data.py

PURPOSE
    Read the tables in a data folder, check them, and turn them into the data
    dict that desk.optimizer.solve takes. No forecasting happens here.

USAGE
    tables = load_tables()                                  # the DATA folder in config.py
    history = prices_before(tables["prices"], "2024-07-01") # all a forecast may see
    data = build_data(tables, hold_flat(history, WINDOW))
    sol = solve(data)

    Day 0 of the plan is the start day. Its own price is not known yet.

    train = training_tables("data/dummy_5y")                # prices from before the split date only
"""
from pathlib import Path

import pandas as pd

from desk.config import DATA, DESKS, FLEET, LATE_CHARGE, PORTS, TEST_START, WINDOW
from desk.real_prices import make_prices
from desk.trips import allowed_trips

ROOT = Path(__file__).resolve().parent.parent   # the project folder

COLUMNS = {   # table: (columns that identify a row, other text columns, number columns)
    "ports": (["port"], ["role"], ["dues_usd", "ships_per_day"]),
    "dues": (["port", "class"], [], ["dues_usd"]),   # optional, see load_tables
    "routes": (["from_port", "to_port", "route"], ["via"], ["sea_days", "port_days", "toll_usd"]),
    "ship_classes": (["class"], [], ["loaded_usd_per_day", "empty_usd_per_day", "idle_usd_per_day"]),
    "passages": (["class", "passage"], ["loaded", "empty"], []),
    "prices": (["date", "port"], ["kind"], ["price_usd_per_bbl"]),
    "futures": (["date"], ["kind"], ["price_usd_per_bbl"]),   # the oil price: for hedged profit, and past days for a forecast
}


# ---------------- Read and check ----------------
def load_tables(folder=DATA):
    """Return {table name: DataFrame}, checked. A relative folder starts at the project folder.

    A folder with a port_prices.csv, such as data/real, has its prices and futures
    worked out from the published series, see desk/real_prices.py.
    A folder with a dues.csv has dues for each ship class. Otherwise every class pays
    the dues_usd in ports.csv.
    Two more tables come from config.py: fleet, and desk_ports, the ports in use.
    """
    tables = {}
    if (ROOT / folder / "port_prices.csv").exists():
        tables["prices"], tables["futures"] = make_prices(read_table(folder, "series_prices"),
                                                          read_table(folder, "port_prices"))
    names = [name for name in COLUMNS if name != "dues" or (ROOT / folder / "dues.csv").exists()]
    for name in names:
        if name not in tables:
            tables[name] = read_table(folder, name)
        check_table(name, tables[name])

    check_values("ports.csv: role", tables["ports"]["role"], ["load", "deliver"])
    for leg in ["loaded", "empty"]:
        check_values(f"passages.csv: {leg}", tables["passages"][leg], ["yes", "no"])
    known_ports = list(tables["ports"]["port"])
    port_columns = [("routes", "from_port"), ("routes", "to_port"), ("prices", "port")]
    if "dues" in tables:
        port_columns.append(("dues", "port"))
    for name, column in port_columns:
        check_values(f"{name}.csv: {column}", tables[name][column], known_ports)

    tables["prices"]["date"] = pd.to_datetime(tables["prices"]["date"], format="%Y-%m-%d")
    check_days(tables["prices"])
    tables["futures"]["date"] = pd.to_datetime(tables["futures"]["date"], format="%Y-%m-%d")
    missing = set(tables["prices"]["date"]) - set(tables["futures"]["date"])
    if missing:
        raise ValueError(f"futures.csv has no price on {len(missing)} days, first {min(missing):%Y-%m-%d}")

    ports, fleet = DESKS.get(str(folder), (PORTS, FLEET))
    tables["fleet"], tables["desk_ports"] = pd.DataFrame(fleet), pd.DataFrame({"port": ports})
    return tables


def read_table(folder, name):
    path = ROOT / folder / f"{name}.csv"
    if not path.exists():
        hint = ". Run data/real/download_prices.py first" if name == "series_prices" else ""
        raise FileNotFoundError(f"Missing table: {path}{hint}")
    return pd.read_csv(path)


def check_table(name, table):
    """Right columns, no blanks, numbers where numbers belong, no row listed twice."""
    keys, text, numbers = COLUMNS[name]
    missing = [c for c in keys + text + numbers if c not in table.columns]
    if missing:
        raise ValueError(f"{name}.csv has no column {missing}")
    if table.empty:
        raise ValueError(f"{name}.csv has no rows")
    for column in keys + text + numbers:
        if table[column].isna().any():
            raise ValueError(f"{name}.csv: {column} is blank on line {table[column].isna().idxmax() + 2}")
    for column in numbers:
        if not pd.api.types.is_numeric_dtype(table[column]):
            raise ValueError(f"{name}.csv: {column} has something that is not a number")
        # Oil itself can trade below zero, as WTI did in April 2020. Nothing else should.
        if name not in ["prices", "futures"] and (table[column] < 0).any():
            raise ValueError(f"{name}.csv: {column} has a negative number")
    if table.duplicated(keys).any():
        row = table.loc[table.duplicated(keys).idxmax(), keys]
        raise ValueError(f"{name}.csv lists {tuple(row)} twice")


def check_values(where, column, allowed):
    unknown = sorted(set(column) - set(allowed))
    if unknown:
        raise ValueError(f"{where} has unknown values {unknown}. Expected one of {list(allowed)}")


def check_days(prices):
    """Every port needs a price on every calendar day the table covers."""
    all_days = pd.date_range(prices["date"].min(), prices["date"].max())
    for port, rows in prices.groupby("port"):
        missing = all_days.difference(rows["date"])
        if len(missing):
            raise ValueError(f"prices.csv: {port} has no price on {len(missing)} days, "
                             f"first {missing[0]:%Y-%m-%d}")


# ---------------- No looking ahead ----------------
def prices_before(prices, start_day):
    """Prices from before start_day. This is all that a forecast is given."""
    start_day = pd.Timestamp(start_day)
    first, last = prices["date"].min(), prices["date"].max()
    if not first < start_day <= last + pd.Timedelta(days=1):
        raise ValueError(f"No price for the day before {start_day:%Y-%m-%d}. "
                         f"The table runs from {first:%Y-%m-%d} to {last:%Y-%m-%d}")
    return prices[prices["date"] < start_day]


def training_tables(folder=DATA):
    """The tables with prices and futures cut off before the split date. Fit a forecast on these only."""
    if folder not in TEST_START:
        raise ValueError(f"config.py: TEST_START has no split date for {folder}")
    tables = load_tables(folder)
    return {**tables, **{name: prices_before(tables[name], TEST_START[folder]) for name in ["prices", "futures"]}}


# ---------------- Build the data dict ----------------
def dues_by_class(tables, ports, classes):
    """Return {(port, class): USD per call}."""
    if "dues" not in tables:
        same_for_all = tables["ports"].set_index("port")["dues_usd"]
        return {(p, c): same_for_all[p] for p in ports for c in classes}
    dues = tables["dues"].set_index(["port", "class"])["dues_usd"].to_dict()
    missing = [(p, c) for p in ports for c in sorted(classes) if (p, c) not in dues]
    if missing:
        raise ValueError(f"dues.csv has no row for {missing[0]}")
    return dues


def build_data(tables, expected, ports=None, fleet=None, window=WINDOW, late_charge=LATE_CHARGE):
    """Return the dict that solve() takes, described at the top of optimizer.py.

    expected   {(port, t): expected price} for t = 0..window, from desk/forecast.py
    ports, fleet   default to the desk that config.py gives this data folder

    Every ship starts empty at its start_port, free on its start_day.
    """
    ports = ports or list(tables["desk_ports"]["port"])
    fleet = fleet or tables["fleet"].to_dict("records")
    port_table = tables["ports"].set_index("port")
    fuel = tables["ship_classes"].set_index("class")
    check_values("config.py: PORTS", ports, port_table.index)
    check_values("config.py: ship class", [ship["class"] for ship in fleet], fuel.index)
    check_values("config.py: start_port", [ship["start_port"] for ship in fleet], ports)
    names = [ship["ship"] for ship in fleet]
    for what, listed in [("port", ports), ("ship", names)]:
        if len(set(listed)) < len(listed):
            raise ValueError(f"config.py lists the same {what} twice")

    T = list(range(window + 1))
    missing = [(p, t) for p in ports for t in T if (p, t) not in expected]
    if missing:
        raise ValueError(f"No expected price for {missing[0]} and {len(missing) - 1} others")

    I = [p for p in ports if port_table.role[p] == "load"]
    J = [p for p in ports if port_table.role[p] == "deliver"]
    classes = {ship["ship"]: ship["class"] for ship in fleet}
    dues = dues_by_class(tables, ports, set(classes.values()))
    passages = {(row["class"], row["passage"], leg): row[leg] == "yes"
                for row in tables["passages"].to_dict("records") for leg in ["loaded", "empty"]}

    routes, CL, CE = {}, {}, {}
    for row in tables["routes"].to_dict("records"):
        start, end, r = key = row["from_port"], row["to_port"], row["route"]
        if start in I and end in J:
            leg = "loaded"
        elif start in J and end in I:
            leg = "empty"
        else:
            continue   # a port the desk doesn't use, or two ports of the same kind
        days = row["sea_days"] + row["port_days"]
        if days != int(days) or days < 1:
            raise ValueError(f"routes.csv: {key} takes {days} days. It must be a whole number, 1 or more")
        routes[key] = {"leg": leg, "via": row["via"], "days": int(days)}

        for s, ship_class in classes.items():
            if row["via"] != "none" and (ship_class, row["via"], leg) not in passages:
                raise ValueError(f"passages.csv has no row for {ship_class} and {row['via']}")
            cost = row["sea_days"] * fuel.loc[ship_class, f"{leg}_usd_per_day"] + row["toll_usd"]
            if leg == "loaded":   # carries the dues of both ports for the round trip
                CL[s, start, end, r] = float(cost + dues[start, ship_class] + dues[end, ship_class])
            else:
                CE[s, start, end, r] = float(cost)

    AL, AE = allowed_trips(classes, routes, passages, set(), window)
    for s in names:
        for j in J:
            if not any(trip[0] == s and trip[2] == j for trip in AL):
                raise ValueError(f"{s} has no route it can take to {j}")

    return {
        "S": names, "I": I, "J": J, "T": T, "AL": AL, "AE": AE,
        "Q": {ship["ship"]: ship["barrels"] for ship in fleet},
        "n": {key: route["days"] for key, route in routes.items()},
        "Buy": {(i, t): expected[i, t] for i in I for t in T},
        "Sell": {(j, t): expected[j, t] for j in J for t in T},
        "CL": CL, "CE": CE,
        "idle": {s: float(fuel.idle_usd_per_day[c]) for s, c in classes.items()},
        "K": {p: int(port_table.ships_per_day[p]) for p in ports},
        "E0": {(ship["ship"], ship["start_port"], ship["start_day"]): 1
               for ship in fleet if ship["start_day"] <= window}, "L0": {},
        "end_price": {j: expected[j, window] for j in J},
        "c": late_charge,
    }
