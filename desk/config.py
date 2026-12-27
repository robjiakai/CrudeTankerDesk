"""What this desk uses. Facts about ports, routes and prices live in the DATA folder."""

DATA = "data/dummy"  # or "data/dummy_5y", or "data/real"

# The first test day of each data folder that is split. Days before it are for fitting
# the forecast, and strategies are scored from it on. A folder not listed has no split.
TEST_START = {
    "data/dummy_5y": "2024-01-01",   # 3 years to train, 2 to test
    "data/real": "2024-01-01",       # almost 6 years to train, 2 to test
}

# ---------------- The desk on made-up prices ----------------
PORTS = ["Galveston", "Rotterdam", "Ningbo"]

# "class" points to a row in ship_classes.csv and passages.csv.
# Each ship starts empty, free at start_port on start_day (0 is the first day). Until then
# it is at sea.
FLEET = [
    {"ship": "Ship 1", "class": "VLCC", "barrels": 2_000_000, "start_port": "Galveston", "start_day": 0},
    {"ship": "Ship 2", "class": "VLCC", "barrels": 2_000_000, "start_port": "Galveston", "start_day": 0},
]

# ---------------- The desk on real prices: one full setup ----------------
REAL_PORTS = ["Galveston", "Bonny", "Ras Tanura",   # load
              "Rotterdam", "Ningbo"]                # deliver

REAL_FLEET = FLEET + [
    {"ship": "Ship 3", "class": "Suezmax", "barrels": 1_000_000, "start_port": "Galveston", "start_day": 0},
    {"ship": "Ship 4", "class": "Suezmax", "barrels": 1_000_000, "start_port": "Galveston", "start_day": 0},
]

# Which desk goes with which data folder. A folder not listed gets PORTS and FLEET.
DESKS = {"data/real": (REAL_PORTS, REAL_FLEET)}

WINDOW = 120          # days to plan ahead
LATE_CHARGE = 30_000  # ASSUMED, not decided: USD per day a loaded trip runs past the window
