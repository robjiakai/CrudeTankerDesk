"""Where to draw each ship on each day.

ships.csv says when a ship left and when it will be free. The map needs a longitude
and latitude, so a ship is moved evenly along its sea path between those two days.
"""
import json
from pathlib import Path

import numpy as np

MAP_DATA = Path(__file__).resolve().parent / "map_data"
LANE = 4.0           # degrees between two ships side by side, so both can be seen
HULL = np.array([(-3.2, -1.2), (1.4, -1.2), (3.2, 0), (1.4, 1.2), (-3.2, 1.2)])   # a ship pointing east, in degrees


def load_paths(routes):
    """Return {(from, to, route): (points, share of the distance covered at each point)} for the rows of routes."""
    wanted, paths = set(zip(routes["from_port"], routes["to_port"], routes["route"])), {}
    for row in json.loads((MAP_DATA / "sea_routes.json").read_text()):
        if (row["from_port"], row["to_port"], row["route"]) not in wanted:
            continue
        points = np.array(row["points"])
        lon, lat = np.radians(points).T
        steps = np.hypot(np.diff(lon) * np.cos((lat[:-1] + lat[1:]) / 2), np.diff(lat))
        covered = np.concatenate([[0], np.cumsum(steps)])
        paths[row["from_port"], row["to_port"], row["route"]] = points, covered / covered[-1]
    if len(paths) < len(wanted):
        raise ValueError(f"No sea path for {wanted - set(paths)}. Run make_routes.py first")
    return paths


def along(path, share):
    """The point reached after this share of the trip (0 to 1), and the direction there."""
    points, covered = path

    def at(share):
        return np.array([np.interp(share, covered, points[:, axis]) for axis in (0, 1)])

    ahead = at(min(share + 0.02, 1)) - at(max(share - 0.02, 0))
    return at(share), ahead / np.linalg.norm(ahead)


def place_ship(ship, number, fleet_size, paths, load_ports, size=1):
    """Return the ship's hull outline and label position. ship is one row of ships.csv, and size 1 is a VLCC.

    Ships often sail a day apart, so each one keeps its own lane beside the path. A lane
    stays on the same side of the map in both directions, so ships going opposite ways
    pass each other instead of overlapping.
    """
    if isinstance(ship.from_port, str):
        path = paths[ship.from_port, ship.port, ship.route]
        share = min((ship.date - ship.departed) / (ship.actual_arrival - ship.departed), 1)
    else:   # it has not sailed yet: point it along the first path out of its port
        path = next(path for (start, _, _), path in paths.items() if start == ship.port)
        share = 0
    point, ahead = along(path, share)

    outward = ahead if (ship.from_port in load_ports or share == 0) else -ahead
    side = np.array([-outward[1], outward[0]])
    lane = number - (fleet_size - 1) / 2   # -0.5 and 0.5 for two ships
    centre = point + side * lane * LANE
    turn = np.array([[ahead[0], ahead[1]], [-ahead[1], ahead[0]]])
    if fleet_size > 2:   # the ships on the inside have neighbours on both sides, so the number goes behind
        label = centre - ahead * 5.5
    else:
        label = centre + side * np.sign(lane or 1) * 3.2
    return centre + size * HULL @ turn, label
