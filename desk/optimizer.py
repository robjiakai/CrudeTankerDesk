"""
optimizer.py

PURPOSE
    Gurobi formulation of the tanker desk: which ship loads, sails, sells or
    waits on each day of the window. Takes a data dict, builds and solves the
    model, and returns a solution dict. No file reading, and no port, canal or
    ship is named here.

NOTATION (matches the plan)
    Sets        S ships, I loading ports, J delivery ports, T days 0..H,
                AL allowed loaded trips (s,i,j,r,t), AE allowed empty trips (s,j,i,r,t)
    Variables   all 0 or 1
                x[s,i,j,r,t] load at i on day t and sail to j by route r
                y[s,j,i,r,t] leave j empty on day t for i by route r
                u[s,j,t] sell the cargo; h[s,j,t] hold it a day; w[s,p,t] wait empty a day
    Constraints EB empty ship balance, LB loaded ship balance,
                PI limit at loading ports, PJ limit at delivery ports

DATA DICT (barrels, dollars and days)
    S, I, J, T, AL, AE    lists, as above
    Q[s]                  cargo size
    n[from,to,r]          days until the ship is free again, both directions
    Buy[i,t], Sell[j,t]   expected prices per barrel
    CL[s,i,j,r]           cost of a loaded trip
    CE[s,j,i,r]           cost of an empty trip
    idle[s]               cost of one day waiting
    K[p]                  ships that can load or sell at p per day
    E0 {(s,p,t): 1}       ship s is next free on day t, empty at p
    L0 {(s,j,t): 1}       ship s is next free on day t, loaded off j
                          One entry per ship, in E0 or L0. Leave out a ship
                          that is not free until after the window.
    end_price[j]          value per barrel of cargo unsold after the last day,
                          normally Sell[j,H]. Zero means unsold cargo is worthless.
    c                     daily charge for a loaded trip that runs past H

USAGE
    from desk.optimizer import solve
    sol = solve(data)
    sol["objective"], sol["pieces"]["sales"], sol["x"]["Ship 1", "Galveston", "Rotterdam", "Atlantic", 0]
"""
import gurobipy as gp
from gurobipy import GRB

TIE_BONUS = 1   # pretend dollars for each sale or departure on day 0, see moves_today


# ---------------- Objective pieces, one function each ----------------
def sales(u, data):
    return gp.quicksum(data["Q"][s] * data["Sell"][j, t] * u[s, j, t] for s, j, t in u)


def crude(x, data):
    return gp.quicksum(data["Q"][s] * data["Buy"][i, t] * x[s, i, j, r, t] for s, i, j, r, t in x)


def trips(x, y, data):
    loaded = gp.quicksum(data["CL"][s, i, j, r] * x[s, i, j, r, t] for s, i, j, r, t in x)
    empty = gp.quicksum(data["CE"][s, j, i, r] * y[s, j, i, r, t] for s, j, i, r, t in y)
    return loaded + empty


def waiting(h, w, data):
    return (gp.quicksum(data["idle"][s] * h[s, j, t] for s, j, t in h)
            + gp.quicksum(data["idle"][s] * w[s, p, t] for s, p, t in w))


def end_value(x, h, data):
    """Value of cargo still unsold after day H: held off a port, or at sea."""
    Q, n, end_price, H = data["Q"], data["n"], data["end_price"], data["T"][-1]
    held = gp.quicksum(Q[s] * end_price[j] * h[s, j, t] for s, j, t in h if t == H)
    at_sea = gp.quicksum(
        (Q[s] * end_price[j] - data["c"] * (t + n[i, j, r] - H)) * x[s, i, j, r, t]
        for s, i, j, r, t in x if t + n[i, j, r] > H)
    return held + at_sea


def moves_today(x, y, u):
    """Sales and departures on day 0. Each earns TIE_BONUS in the objective, so when
    acting today and acting later are worth the same, today wins. A ship can make at
    most 2 such moves, so plans that differ by more than $2 per ship keep their order."""
    return (gp.quicksum(x[key] for key in x if key[-1] == 0)
            + gp.quicksum(y[key] for key in y if key[-1] == 0)
            + gp.quicksum(u[key] for key in u if key[-1] == 0))


# ---------------- Model ----------------
def check_start(data):
    """A misspelled port or a ship listed twice would otherwise go unnoticed."""
    S, I, J, T = data["S"], data["I"], data["J"], data["T"]
    for name, ports in [("E0", I + J), ("L0", J)]:
        for s, p, t in data[name]:
            if s not in S or p not in ports or t not in T:
                raise ValueError(f"{name} has an unknown ship, port or day: {(s, p, t)}")
    for s in S:
        if sum(key[0] == s for key in [*data["E0"], *data["L0"]]) > 1:
            raise ValueError(f"{s} has more than one starting position")


def build_model(data, verbose=False):
    """Build (but do not solve) the model. Returns (model, vars), where vars also
    holds the constraints under 'cons' and the objective pieces under 'pieces'."""
    check_start(data)
    S, I, J, T = data["S"], data["I"], data["J"], data["T"]
    P = I + J
    n, K, E0, L0 = data["n"], data["K"], data["E0"], data["L0"]

    m = gp.Model("tanker_desk")
    m.Params.OutputFlag = 1 if verbose else 0
    m.Params.MIPGap = 0   # prove the best plan, instead of stopping within 0.01% of it

    # ---------------- Decision variables (all 0 or 1) ----------------
    x = m.addVars(data["AL"], vtype=GRB.BINARY, name="x")   # loaded trips
    y = m.addVars(data["AE"], vtype=GRB.BINARY, name="y")   # empty trips
    u = m.addVars(S, J, T, vtype=GRB.BINARY, name="u")      # sell
    h = m.addVars(S, J, T, vtype=GRB.BINARY, name="h")      # hold loaded
    w = m.addVars(S, P, T, vtype=GRB.BINARY, name="w")      # wait empty

    # .sum() skips anything that does not exist, such as day -1 or a sale at a loading port.
    def leaving(trip, s, p, t):
        return trip.sum(s, p, "*", "*", t)

    def arriving(trip, s, p, t):
        """Trips that reach p on day t left on day t - n."""
        return gp.quicksum(trip.sum(s, start, p, r, t - days)
                           for (start, end, r), days in n.items() if end == p)

    # ---------------- Objective ----------------
    pieces = dict(sales=sales(u, data), crude=-crude(x, data), trips=-trips(x, y, data),
                  waiting=-waiting(h, w, data), end_value=end_value(x, h, data))
    m.setObjective(gp.quicksum(pieces.values()) + TIE_BONUS * moves_today(x, y, u), GRB.MAXIMIZE)

    # ---------------- Constraints ----------------
    cons = {}
    # (EB) waited yesterday + starts here + just sold + arrives empty
    #      = waits today + loads and leaves + leaves empty
    cons["EB"] = m.addConstrs(
        (w.sum(s, p, t - 1) + E0.get((s, p, t), 0) + u.sum(s, p, t) + arriving(y, s, p, t)
         == w[s, p, t] + leaving(x, s, p, t) + leaving(y, s, p, t)
         for s in S for p in P for t in T), name="EB")

    # (LB) held yesterday + starts here loaded + arrives loaded = holds today + sells
    cons["LB"] = m.addConstrs(
        (h.sum(s, j, t - 1) + L0.get((s, j, t), 0) + arriving(x, s, j, t)
         == h[s, j, t] + u[s, j, t]
         for s in S for j in J for t in T), name="LB")

    # (PI) ships loading at a port on one day, (PJ) ships selling at a port on one day
    cons["PI"] = m.addConstrs((leaving(x, "*", i, t) <= K[i] for i in I for t in T), name="PI")
    cons["PJ"] = m.addConstrs((u.sum("*", j, t) <= K[j] for j in J for t in T), name="PJ")

    m.update()
    return m, dict(x=x, y=y, u=u, h=h, w=w, cons=cons, pieces=pieces)


def solve(data, verbose=False):
    """Build and solve the model. Returns the solution dict:

        status          str    "OPTIMAL", or Gurobi's status code as text
        objective       float  profit over the window plus the end value, $ (no tie bonus)
        pieces          dict   the objective split into its five signed terms, $
        x, y, u, h, w   dict   0 or 1, keyed like the variables
        model                  the Gurobi model

    There are no duals: Gurobi does not give them for a model with 0/1 variables.
    """
    m, v = build_model(data, verbose)
    m.optimize()
    if m.Status != GRB.OPTIMAL:
        return {"status": str(m.Status), "model": m}

    sol = {"status": "OPTIMAL", "model": m}
    sol["pieces"] = {name: piece.getValue() for name, piece in v["pieces"].items()}
    sol["objective"] = sum(sol["pieces"].values())
    for name in ["x", "y", "u", "h", "w"]:
        sol[name] = {key: round(var.X) for key, var in v[name].items()}
    return sol
