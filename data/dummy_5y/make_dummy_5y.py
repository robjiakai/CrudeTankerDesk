"""Make the 5-year dummy data set. EVERY NUMBER HERE IS MADE UP OR A ROUGH ASSUMPTION.

Run from the project folder:  python data/dummy_5y/make_dummy_5y.py
It rewrites the six CSV files beside this script. Same seed, same files.

The rules and every other number come from data/dummy/make_dummy.py. Only the
dates and the seed change, so the prices are a new history, not a longer data/dummy.
"""
import sys
from pathlib import Path

OUT = Path(__file__).parent
sys.path.insert(0, str(OUT.parent / "dummy"))
import make_dummy

make_dummy.START = "2021-01-01"
make_dummy.DAYS = 1826     # to 2025-12-31
make_dummy.SEED = 2021     # chosen before looking at the prices it gives

if __name__ == "__main__":
    for name in ["ports", "routes", "ship_classes", "passages", "prices", "futures"]:
        table = getattr(make_dummy, f"make_{name}")()
        table.to_csv(OUT / f"{name}.csv", index=False)
        print(f"{name}.csv: {len(table)} rows")
