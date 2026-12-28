"""Build the dashboard page from saved results.

Run it from the project folder, then open the page it names in a browser:
    python interactive/build_dashboard.py                 # data/dummy_5y and results/dummy_5y -> dashboard.html
    python interactive/build_dashboard.py dummy           # another made-up set, by folder name
    python interactive/build_dashboard.py real            # real prices, 2021 to 2023 -> dashboard_real.html, NEVER PUBLISH IT
    python interactive/build_dashboard.py real_test       # real prices, 2024 and 2025 -> dashboard_real_test.html, NEVER PUBLISH IT

It never runs the optimizer or a forecast. On made-up prices it only reads files. On real
prices, saved_runs.py also scores the saved trips under each hedge. The page it writes
works on its own, with no server and no internet.

HOW THE PAGE WORKS
    Every day of every strategy is already in the page. When the day or the strategy
    changes, replay.js picks which rows to show. page.html says where things go.
"""
import json
import sys
from pathlib import Path

import pandas as pd
from bokeh.embed import file_html
from bokeh.io import curdoc
from bokeh.models import (BoxAnnotation, CDSView, ColumnDataSource, CustomJS, DataRange1d, HoverTool, IndexFilter,
                          NumeralTickFormatter, RadioButtonGroup, Slider, Span, Toggle)
from bokeh.plotting import figure
from bokeh.resources import INLINE

from positions import MAP_DATA, load_paths, place_ship

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PLAY_MS = 90   # milliseconds per day while playing

# strategy column: (name on the page, colour). The colours match the notebooks.
STRATEGIES = {
    "greedy": ("Greedy rule", "#f47230"),
    "optimizer": ("Optimizer, flat", "#257de0"),
    "optimizer_ar1": ("Optimizer, AR(1)", "#8e44ad"),
    "optimizer_kalman": ("Optimizer, Kalman", "#00927a"),
    "hindsight": ("Perfect hindsight", "#00b894"),
}
HINDSIGHT_NEXT_TO_KALMAN = "#7b8a91"   # the two greens are too close to tell apart on one chart
PORT_COLORS = {"Galveston": "#b98500", "Bonny": "#3f51d0", "Ras Tanura": "#e377c2",
               "Rotterdam": "#0a7f8c", "Ningbo": "#c0392b"}
PASSAGES = {"Suez": (32.5, 30.0)}      # canals to name on the map, if a route goes through them

INK, QUIET, GRID, PAPER = "#17303b", "#5a6f78", "#e3e8e8", "#ffffff"
SEA, LAND, COAST = "#dfeaee", "#f0e4c3", "#c8b98c"


# ---------------- Read ----------------
def read_tables(name):
    """Return (tables, scores). scores is {name: words on its button}, one for each way to count
    profit, and the profit table has a <name>_usd column for each."""
    if name.startswith("real"):
        from saved_runs import HEDGES, read_real   # only here, so the made-up page needs nothing from desk/
        tables, scores = read_real(name), HEDGES
    else:
        tables, scores = read_made_up(name), {"hedged": "Hedged", "unhedged": "Unhedged"}

    unknown = set(tables["profit"]["strategy"]) - set(STRATEGIES)
    if unknown:
        raise ValueError(f"Add {unknown} to STRATEGIES at the top of build_dashboard.py")
    unknown = set(tables["ports"]["port"]) - set(PORT_COLORS)
    if unknown:
        raise ValueError(f"Add {unknown} to PORT_COLORS at the top of build_dashboard.py")
    return tables, scores


def read_made_up(name):
    """The files of one made-up set, with dates as dates."""
    data, results = ROOT / "data" / name, ROOT / "results" / name
    tables = {
        "ports": pd.read_csv(data / "ports.csv"),
        "routes": pd.read_csv(data / "routes.csv"),
        "prices": pd.read_csv(data / "prices.csv", parse_dates=["date"]),
        "futures": pd.read_csv(data / "futures.csv", parse_dates=["date"]),
        "profit": pd.read_csv(results / "profit.csv", parse_dates=["date"]),
        "trades": pd.read_csv(results / "trades.csv", parse_dates=["date"]),
        "ships": pd.read_csv(results / "ships.csv", parse_dates=["date", "departed", "actual_arrival"]),
    }
    tables["profit"] = tables["profit"].rename(columns={"hedged_profit_usd": "hedged_usd", "profit_usd": "unhedged_usd"})
    return tables


# ---------------- Rows for the page ----------------
def ship_rows(ships, load_ports, paths, sizes):
    """One row per strategy, day and ship: its outline on the map and its status in words.

    sizes is {ship: how big to draw it}, where 1 is a VLCC.
    """
    names, first = sorted(ships["ship"].unique()), ships["date"].min()
    pairs = [(start, end) for start, end, _ in paths]
    choices = {pair for pair in pairs if pairs.count(pair) > 1}   # trips with more than one way to go
    rows = []
    for ship in ships.itertuples():
        hull, label = place_ship(ship, names.index(ship.ship), len(names), paths, load_ports, sizes.get(ship.ship, 1))
        rows.append({
            "strategy": ship.strategy, "day": (ship.date - first).days, "ship": ship.ship,
            "xs": hull[:, 0].round(2).tolist(), "ys": hull[:, 1].round(2).tolist(),
            "label_x": round(label[0], 2), "label_y": round(label[1], 2), "number": ship.ship.split()[-1],
            "fill": INK if ship.loaded else PAPER, "words": describe(ship, choices),
        })
    return pd.DataFrame(rows)


def describe(ship, choices):
    if ship.status == "in port":
        return f"Holding its cargo at {ship.port}" if ship.loaded else f"Waiting empty at {ship.port}"
    load = "Loaded" if ship.loaded else "Empty"
    left = (ship.actual_arrival - ship.date).days
    way = f" by {ship.route}" if (ship.from_port, ship.port) in choices else ""
    return (f"{load}, {ship.from_port} to {ship.port}{way}. Free there on {ship.actual_arrival:%b} "
            f"{ship.actual_arrival.day}, in {left} day{'s' if left > 1 else ''}")


def trade_rows(trades, futures, first):
    """The days when oil was bought or sold, with the price and the gap over the oil price.

    The oil price comes from the futures table, as in price_rows, so each mark sits on its port's line.
    The trades have one too, but hindsight's is without the monthly jumps in the real futures.
    """
    oil = trades[trades["barrels"] > 0]
    oil_price = oil["date"].map(futures.set_index("date")["price_usd_per_bbl"])
    return pd.DataFrame({
        "strategy": oil["strategy"], "day": (oil["date"] - first).dt.days, "date": oil["date"],
        "ship": oil["ship"], "port": oil["port"], "bought": oil["action"] == "load and sail",
        "barrels": oil["barrels"], "price": oil["price_usd_per_bbl"],
        "gap": oil["price_usd_per_bbl"] - oil_price,
    }).reset_index(drop=True)


def profit_rows(profit, trades, scores):
    """One row per day, with <strategy>_<score> in $M for each score, and cargoes sold so far."""
    wide = {}
    for strategy, rows in profit.groupby("strategy"):
        rows = rows.set_index("date")
        sales = trades[(trades["strategy"] == strategy) & (trades["action"] == "sell")]
        for score in scores:
            wide[f"{strategy}_{score}"] = rows[f"{score}_usd"] / 1e6
        wide[f"{strategy}_sold"] = sales.groupby("date").size().reindex(rows.index, fill_value=0).cumsum()
    return pd.DataFrame(wide).reset_index()


def price_rows(prices, futures, days):
    """One row per day, with <port>_price and <port>_gap."""
    price = prices.pivot(index="date", columns="port", values="price_usd_per_bbl").loc[days]
    oil = futures.set_index("date")["price_usd_per_bbl"].loc[days]
    return pd.concat([price.add_suffix("_price"), price.sub(oil, axis=0).add_suffix("_gap")], axis=1).reset_index()


# ---------------- Figures ----------------
def map_figure(ships, shown_ships, ports, port_colors, routes, paths):
    fig = figure(name="map", sizing_mode="scale_width", x_range=(-112, 146), y_range=(-50, 74),
                 aspect_ratio=258 / 124, tools="pan,wheel_zoom,reset", toolbar_location="right", background_fill_color=SEA)
    fig.grid.visible = fig.axis.visible = False
    fig.outline_line_color = None

    land = [feature["geometry"]["coordinates"][0]   # [0] is the outer coastline
            for feature in json.loads((MAP_DATA / "ne_110m_land.geojson").read_text())["features"]]
    fig.patches([[point[0] for point in coast] for coast in land], [[point[1] for point in coast] for coast in land],
                fill_color=LAND, line_color=COAST, line_width=0.8)
    lines = [points for points, _ in paths.values()]
    fig.multi_line([line[:, 0].tolist() for line in lines], [line[:, 1].tolist() for line in lines],
                   line_color=QUIET, line_width=1, line_dash=[4, 4])
    for passage, (lon, lat) in PASSAGES.items():
        if passage in set(routes["via"]):
            fig.scatter([lon], [lat], size=8, marker="diamond", color=INK)
            fig.text([lon], [lat], [passage], x_offset=-8, y_offset=6, text_align="right", text_color=INK,
                     text_font_size="12px", text_font_style="italic")

    fig.scatter(ports["lon"], ports["lat"], size=10, color=[port_colors[port] for port in ports["port"]],
                line_color=PAPER, line_width=2)
    fig.text(ports["lon"], ports["lat"], ports["port"], x_offset=0, y_offset=-30, text_align="center",
             text_color=INK, text_font_size="13px", text_font_style="bold")

    hulls = fig.patches("xs", "ys", source=ships, view=shown_ships, fill_color="fill", line_color=INK, line_width=1.8)
    fig.text("label_x", "label_y", "number", source=ships, view=shown_ships, text_align="center",
             text_baseline="middle", text_color=INK, text_font_size="13px", text_font_style="bold")
    fig.add_tools(HoverTool(renderers=[hulls], tooltips=[("", "@ship: @words")]))
    fig.toolbar.logo = None
    return fig


def chart(name, days, unit):
    """An empty chart over time, in the style both charts share."""
    fig = figure(name=name, height=270, sizing_mode="stretch_width", x_axis_type="datetime",
                 x_range=(days.min(), days.max() + pd.Timedelta(days=8)), tools="", toolbar_location=None)
    fig.yaxis.formatter = NumeralTickFormatter(format="$0", language="en")
    fig.yaxis.axis_label = unit
    fig.yaxis.axis_label_text_font_style = "normal"
    fig.axis.axis_label_text_color = fig.axis.major_label_text_color = QUIET
    fig.axis.major_label_text_font_size = fig.yaxis.axis_label_text_font_size = "12px"
    fig.axis.axis_line_color = fig.axis.major_tick_line_color = fig.axis.minor_tick_line_color = None
    fig.xgrid.visible = False
    fig.ygrid.grid_line_color = GRID
    fig.outline_line_color = None
    return fig


def today_marker(fig):
    """A line at today, with everything after it faded."""
    future = BoxAnnotation(left=0, fill_color=PAPER, fill_alpha=0.78, line_color=None, level="annotation")
    line = Span(location=0, dimension="height", line_color=INK, line_width=1.2)
    fig.add_layout(future)
    fig.add_layout(line)
    return future, line


def profit_figure(source, strategies, colors, score, days):
    fig = chart("profit", days, "$ million")
    fig.y_range = DataRange1d(only_visible=True)   # so the scale fits the lines when hindsight is hidden
    fig.add_layout(Span(location=0, dimension="width", line_color=QUIET, line_width=1))
    lines = {strategy: fig.line("date", f"{strategy}_{score}", source=source, line_width=2,
                                line_color=colors[strategy], line_join="round")
             for strategy in strategies}
    rows = [(STRATEGIES[strategy][0], f"@{strategy}_{score}{{$0.0}}M") for strategy in strategies]
    hover = HoverTool(renderers=[lines[strategies[0]]], mode="vline", tooltips=[("", "@date{%b %d, %Y}"), *rows],
                      formatters={"@date": "datetime"})
    fig.add_tools(hover)
    return fig, lines, hover


def price_figure(source, trades, shown_trades, port_colors, days):
    fig = chart("prices", days, "$ per barrel")
    lines = {port: fig.line("date", f"{port}_price", source=source, line_width=1.5, line_color=color, legend_label=port)
             for port, color in port_colors.items()}
    trades["color"] = trades["port"].map(port_colors)
    trades["marker"] = trades["bought"].map({True: "triangle", False: "inverted_triangle"})
    trades["words"] = trades["bought"].map({True: "bought", False: "sold"})
    trade_source = ColumnDataSource(trades)
    marks = fig.scatter("date", "price", source=trade_source, view=shown_trades, size=12, marker="marker",
                        fill_color="color", line_color=PAPER, line_width=1.5, level="overlay")
    price_hover = HoverTool(renderers=[marks], formatters={"@date": "datetime"}, tooltips=[
        ("", "@date{%b %d, %Y}: @ship @words @barrels{0.0a} barrels at @port"),
        ("Price", "@price{$0.00}"), ("Gap over oil", "@gap{$0.00}")])
    fig.add_tools(price_hover)
    fig.legend.click_policy = "hide"
    fig.legend.orientation = "horizontal"
    fig.legend.border_line_color = fig.legend.background_fill_color = None
    fig.legend.label_text_color = QUIET
    fig.legend.label_text_font_size = "12px"
    fig.legend.padding = fig.legend.margin = 0
    fig.add_layout(fig.legend[0], "above")
    return fig, lines, marks


# ---------------- The page ----------------
def build(name):
    tables, scores = read_tables(name)
    real = name.startswith("real")   # real or real_test
    strategies = [s for s in STRATEGIES if s in set(tables["profit"]["strategy"])]
    days = pd.DatetimeIndex(tables["profit"]["date"].unique(), name="date")
    colors = {s: STRATEGIES[s][1] for s in strategies}
    if "optimizer_kalman" in strategies:
        colors["hindsight"] = HINDSIGHT_NEXT_TO_KALMAN
    ports, routes = tables["ports"], tables["routes"]
    port_colors = {port: PORT_COLORS[port] for port in ports["port"]}
    paths = load_paths(routes)
    fleet = tables["fleet"].set_index("ship") if "fleet" in tables else pd.DataFrame(columns=["class"])
    sizes = fleet["class"].map({"VLCC": 1, "Suezmax": 0.75}).to_dict()

    ships = ColumnDataSource(ship_rows(tables["ships"], set(ports.loc[ports["role"] == "load", "port"]), paths, sizes))
    trades = trade_rows(tables["trades"], tables["futures"], days[0])
    profit = ColumnDataSource(profit_rows(tables["profit"], tables["trades"], scores))
    prices = ColumnDataSource(price_rows(tables["prices"], tables["futures"], days))

    # Both map layers and the trade marks show only the rows that replay.js puts in these filters.
    ship_filter, trade_filter = IndexFilter([]), IndexFilter([])
    map_fig = map_figure(ships, CDSView(filter=ship_filter), ports, port_colors, routes, paths)
    profit_fig, profit_lines, profit_hover = profit_figure(profit, strategies, colors, list(scores)[0], days)
    price_fig, price_lines, trade_marks = price_figure(prices, trades, CDSView(filter=trade_filter), port_colors, days)
    markers = [today_marker(fig) for fig in (profit_fig, price_fig)]

    strategy = RadioButtonGroup(name="strategy", labels=[STRATEGIES[s][0] for s in strategies], active=0)
    day = Slider(name="day", start=0, end=len(days) - 1, value=len(days) - 1, step=1, show_value=False,
                 sizing_mode="stretch_width")
    play = Toggle(name="play", label="Play", width=80)
    score = RadioButtonGroup(name="score", labels=list(scores.values()), active=1 if real else 0)   # real: one for one
    view = RadioButtonGroup(name="view", labels=["Price", "Gap over oil"], active=0)
    show_hindsight = Toggle(name="show_hindsight", label="Show hindsight", active=not real)

    args = dict(strategies=strategies, scores=list(scores), ships=ships, trades=trade_marks.data_source, profit=profit,
                ship_filter=ship_filter, trade_filter=trade_filter, trade_marks=trade_marks,
                profit_lines=list(profit_lines.values()), profit_hover=profit_hover,
                price_lines=list(price_lines.values()), ports=list(port_colors),
                futures_boxes=[box for box, _ in markers], today_lines=[line for _, line in markers],
                strategy=strategy, day=day, play=play, score=score, view=view,
                show_hindsight=show_hindsight, play_ms=PLAY_MS)
    replay = CustomJS(args=args, code=(HERE / "replay.js").read_text())
    for widget, attribute in [(strategy, "active"), (day, "value"), (score, "active"), (view, "active"),
                              (show_hindsight, "active"), (play, "active")]:
        widget.js_on_change(attribute, replay)

    for line in price_lines.values():
        line.js_on_change("visible", replay)   # a port hidden in the legend loses its trade marks too

    document = curdoc()
    for root in [map_fig, profit_fig, price_fig, strategy, day, play, score, view, show_hindsight]:
        document.add_root(root)
    document.js_on_event("document_ready", replay)   # draw the first day

    template = (HERE / "page.html").read_text()
    title = "Crude tanker desk" + {"real": ", real prices", "real_test": ", real prices, test years"}.get(name, "")
    return file_html(document, resources=INLINE, title=title, template=template, template_variables={
        "real": real, "test_years": name == "real_test", "score_names": scores, "kind": tables["profit"]["kind"].iloc[0], "first": days[0], "last": days[-1],
        "rows": [(s, STRATEGIES[s][0], colors[s]) for s in strategies],
        "ships": [(ship, fleet["class"].get(ship, "")) for ship in sorted(tables["ships"]["ship"].unique())],
    })


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "dummy_5y"
    # .gitignore keeps files here with "real" in the name out of the repo, because the page holds the prices
    page = HERE / (f"dashboard_{name}.html" if name.startswith("real") else "dashboard.html")
    page.write_text(build(name), encoding="utf-8")
    print(f"Saved {page.relative_to(ROOT)} ({page.stat().st_size / 1e6:.1f} MB). Open it in a browser.")
