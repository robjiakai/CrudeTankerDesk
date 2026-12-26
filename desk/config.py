"""What this desk uses. Facts about ports, routes and prices live in the DATA folder."""

DATA = "data/dummy"  # later "data/real": same file names, same columns

# The first test day of each data folder that is split. Days before it are for fitting
# the forecast, and strategies are scored from it on. A folder not listed has no split.
TEST_START = {"data/dummy_5y": "2024-01-01"}   # 3 years to train, 2 to test

PORTS = ["Galveston", "Rotterdam", "Ningbo"]

# "class" points to a row in ship_classes.csv and passages.csv.
# Each ship starts empty, free at start_port on start_day (0 is the first day). Until then
# it is at sea.
FLEET = [
    {"ship": "Ship 1", "class": "VLCC", "barrels": 2_000_000, "start_port": "Galveston", "start_day": 0},
    {"ship": "Ship 2", "class": "VLCC", "barrels": 2_000_000, "start_port": "Galveston", "start_day": 0},
]

WINDOW = 120          # days to plan ahead
LATE_CHARGE = 30_000  # ASSUMED, not decided: USD per day a loaded trip runs past the window
