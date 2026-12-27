"""
greedy.py

PURPOSE
    The simple rule the optimizer has to beat. Each ship looks only at its next
    trip, and never plans further ahead or thinks about the other ship.

THE RULE
    Loaded and in port    sell, then sail straight on empty to the loading port whose next
        round trip has the best profit per day, counting the empty trip there.
    Empty at a loading port    work out the profit per day of each round trip at the
        last known prices. Take the best one if it makes money, otherwise wait a day.

    A ship also waits when the port has already used up its ships for the day.

USAGE
    moves = greedy_moves(data)   # the same data dict that desk.optimizer.solve takes

    It returns today's moves in the same form as the optimizer's, so desk/backtest.py
    carries out both in the same way. It reads only day 0 of the data dict.
"""


def greedy_moves(data):
    """Return today's moves as (action, ship, port, to, route)."""
    moves = []
    room = dict(data["K"])   # ships each port can still take today
    empty_at = {s: p for (s, p, t) in data["E0"] if t == 0}
    loaded_at = {s: p for (s, p, t) in data["L0"] if t == 0}

    for s in data["S"]:   # in fleet order, so Ship 1 goes first when a port is short of room
        if s in loaded_at:
            j = loaded_at[s]
            if room[j] == 0:
                moves.append(("wait", s, j, None, None))
                continue
            room[j] -= 1
            moves.append(("sell", s, j, None, None))
            empty_at[s] = j   # it can leave today

        if s in empty_at:
            p = empty_at[s]
            if p in data["J"]:
                i, r = best_next_load(s, p, data)
                moves.append(("sail empty", s, p, i, r))
                continue
            rate, j, r = best_round_trip(s, p, data)
            if rate > 0 and room[p] > 0:
                room[p] -= 1
                moves.append(("load and sail", s, p, j, r))
            else:
                moves.append(("wait", s, p, None, None))
    return moves


def best_round_trip(s, i, data):
    """Return (profit per day, j, route) for the best trip from i to a delivery port and back."""
    trips = []
    for ship, start, j, r, t in data["AL"]:
        if (ship, start, t) == (s, i, 0):
            home, way_back = cheapest_way_back(s, j, data)
            profit = (data["Q"][s] * (data["Sell"][j, 0] - data["Buy"][i, 0])
                      - data["CL"][s, i, j, r] - data["CE"][s, j, home, way_back])
            days = data["n"][i, j, r] + data["n"][j, home, way_back]
            trips.append((profit / days, j, r))
    return max(trips)


def best_next_load(s, j, data):
    """Return (loading port, route) for leaving j empty: the empty trip there, then the best loaded trip on.

    With one loading port and one way back there is nothing to choose.
    """
    options = []
    for ship, start, i, back, t in data["AE"]:
        if (ship, start, t) == (s, j, 0):
            for ship2, start2, end, r, t2 in data["AL"]:
                if (ship2, start2, t2) == (s, i, 0):
                    profit = (data["Q"][s] * (data["Sell"][end, 0] - data["Buy"][i, 0])
                              - data["CE"][s, j, i, back] - data["CL"][s, i, end, r])
                    options.append((profit / (data["n"][j, i, back] + data["n"][i, end, r]), i, back))
    if not options:
        raise ValueError(f"{s} has no way back from {j} that fits in the window")
    return max(options)[1:]


def cheapest_way_back(s, j, data):
    """Return (loading port, route) for the cheapest empty trip that is allowed from j today."""
    options = [(data["CE"][s, j, i, r], i, r) for ship, start, i, r, t in data["AE"] if (ship, start, t) == (s, j, 0)]
    if not options:
        raise ValueError(f"{s} has no way back from {j} that fits in the window")
    return min(options)[1:]
