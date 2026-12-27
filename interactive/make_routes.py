"""Work out a sea path for every row of routes.csv and save them for the map.

Run it again only when a port or a route is added, from the project folder:
    python interactive/make_routes.py data/real

It replaces the whole file, so use a folder with every route the pages need. data/real has
the made-up routes too.

The paths are for drawing only. The desk plans with the nautical miles and days in
routes.csv, and this script prints both lengths so a big difference is easy to spot.
"""
import json
import sys
from pathlib import Path

import pandas as pd
import searoute

ROOT = Path(__file__).resolve().parent.parent
SAVED = ROOT / "interactive/map_data/sea_routes.json"

CANALS = ["suez", "panama"]
ALWAYS_AVOID = ["northwest", "sunda"]   # the Arctic, and a strait that is shallow for a loaded VLCC


def sea_path(start, end, via):
    """[(lon, lat), ...] from start to end, avoiding every canal except the route's own."""
    avoid = ALWAYS_AVOID + [canal for canal in CANALS if canal != via.lower()]
    path = searoute.searoute(start, end, units="naut", restrictions=avoid, append_orig_dest=True)
    points = [[round(lon, 2), round(lat, 2)] for lon, lat in path["geometry"]["coordinates"]]
    return points, path["properties"]["length"]


if __name__ == "__main__":
    folder = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "data/real")
    ports = pd.read_csv(folder / "ports.csv").set_index("port")
    routes = []
    for row in pd.read_csv(folder / "routes.csv").itertuples():
        start, end = [tuple(ports.loc[port, ["lon", "lat"]]) for port in (row.from_port, row.to_port)]
        points, miles = sea_path(start, end, row.via)
        routes.append({"from_port": row.from_port, "to_port": row.to_port, "route": row.route, "points": points})
        print(f"{row.from_port} to {row.to_port} by {row.route}: {miles:,.0f} nautical miles drawn, "
              f"{row.nautical_miles:,} in routes.csv")
    SAVED.write_text(json.dumps(routes))
    print(f"Saved {len(routes)} paths to {SAVED.relative_to(ROOT)}")
