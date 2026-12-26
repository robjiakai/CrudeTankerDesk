"""Checks the Python packages and which Gurobi licence is in use."""
import sys

import gurobipy as gp
import matplotlib
import numpy
import pandas

print("python    ", sys.version.split()[0], sys.executable)
print("numpy     ", numpy.__version__)
print("pandas    ", pandas.__version__)
print("matplotlib", matplotlib.__version__)
print("gurobipy  ", ".".join(str(n) for n in gp.gurobi.version()))

SIZE = 2500  # the licence bundled with pip stops at 2,000 variables

try:
    model = gp.Model("licence_check")
    model.Params.OutputFlag = 0
    x = model.addVars(SIZE, vtype=gp.GRB.BINARY)
    model.addConstr(x.sum() <= 10)
    model.setObjective(x.sum(), gp.GRB.MAXIMIZE)
    model.optimize()
    print("RESULT: FULL LICENCE. Solved", SIZE, "variables, answer", model.ObjVal)
except gp.GurobiError as err:
    if err.errno == gp.GRB.Error.SIZE_LIMIT_EXCEEDED:
        print("RESULT: SMALL LICENCE ONLY. Gurobi did not find your gurobi.lic.")
    else:
        print("RESULT: LICENCE PROBLEM.", err)
