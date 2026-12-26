"""List the trips the optimizer may choose from.

Canal limits and closures are applied here, before the model is built, so the
optimizer never sees a trip that a ship cannot make.
"""


def allowed_trips(ships, routes, passages, closures, window):
    """Return (AL, AE), the allowed loaded and empty trips.

    ships      {ship: class}
    routes     {(from, to, route): {"leg": "loaded" or "empty", "via": canal or "none", "days": n}}
    passages   {(class, canal, leg): True if that class fits}
    closures   {(canal, day)}: no trip through the canal may leave on that day
    window     H, the last day of the plan

    Each trip is (ship, from, to, route, departure day). An empty trip must
    arrive by day H. A loaded trip may arrive later, and the optimizer's end
    value deals with it.
    """
    AL, AE = [], []
    for s, ship_class in ships.items():
        for (start, end, r), route in routes.items():
            leg, via = route["leg"], route["via"]
            if via != "none" and not passages[ship_class, via, leg]:
                continue
            for t in range(window + 1):
                if (via, t) in closures:
                    continue
                if leg == "loaded":
                    AL.append((s, start, end, r, t))
                elif t + route["days"] <= window:
                    AE.append((s, start, end, r, t))
    return AL, AE
