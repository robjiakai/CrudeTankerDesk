"""Build the dashboard page from saved results.

Run it from the project folder, then open interactive/dashboard.html in a browser:
    python interactive/build_dashboard.py                 # data/dummy_5y and results/dummy_5y
    python interactive/build_dashboard.py dummy           # another set, by folder name

It only reads files. It never runs the optimizer or a forecast. The page it writes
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
from bokeh.models import (BoxAnnotation, CDSView, ColumnDataSource, CustomJS, HoverTool, IndexFilter,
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
    "hindsight": ("Perfect hindsight", "#00b894"),
}
PORT_COLORS = ["#b98500", "#0a7f8c", "#c0392b"]   # in the order of ports.csv, reused after three

INK, QUIET, GRID, PAPER = "#17303b", "#5a6f78", "#e3e8e8", "#ffffff"
SEA, LAND, COAST = "#dfeaee", "#f0e4c3", "#c8b98c"


# ---------------- Read ----------------
def read_tables(name):
    """The files the dashboard needs, with dates as dates."""
    data, results = ROOT / "data" / name, ROOT / "results" / name
    tables = {
        "ports": pd.read_csv(data / "ports.csv"),
        "prices": pd.read_csv(data / "prices.csv", parse_dates=["date"]),
        "futures": pd.read_csv(data / "futures.csv", parse_dates=["date"]),
        "profit": pd.read_csv(results / "profit.csv", parse_dates=["date"]),
        "trades": pd.read_csv(results / "trades.csv", parse_dates=["date"]),
        "ships": pd.read_csv(results / "ships.csv", parse_dates=["date", "departed", "actual_arrival"]),
    }
    unknown = set(tables["profit"]["strategy"]) - set(STRATEGIES)
    if unknown:
        raise ValueError(f"Add {unknown} to STRATEGIES at the top of build_dashboard.py")
    return tables


# ---------------- Rows for the page ----------------
def ship_rows(ships, load_ports):
    """One row per strategy, day and ship: its outline on the map and its status in words."""
    paths, names = load_paths(), sorted(ships["ship"].unique())
    first = ships["date"].min()
    rows = []
    for ship in ships.itertuples():
        hull, label = place_ship(ship, names.index(ship.ship), len(names), paths, load_ports)
        rows.append({
            "strategy": ship.strategy, "day": (ship.date - first).days, "ship": ship.ship,
            "xs": hull[:, 0].round(2).tolist(), "ys": hull[:, 1].round(2).tolist(),
            "label_x": round(label[0], 2), "label_y": round(label[1], 2), "number": ship.ship.split()[-1],
            "fill": INK if ship.loaded else PAPER, "words": describe(ship),
        })
    return pd.DataFrame(rows)


def describe(ship):
    if ship.status == "in port":
        return f"Holding its cargo at {ship.port}" if ship.loaded else f"Waiting empty at {ship.port}"
    load = "Loaded" if ship.loaded else "Empty"
    left = (ship.actual_arrival - ship.date).days
    return (f"{load}, {ship.from_port} to {ship.port}. Free there on {ship.actual_arrival:%b} "
            f"{ship.actual_arrival.day}, in {left} day{'s' if left > 1 else ''}")


def trade_rows(trades, first):
    """The days when oil was bought or sold, with the price and the gap over the oil price."""
    oil = trades[trades["barrels"] > 0]
    return pd.DataFrame({
        "strategy": oil["strategy"], "day": (oil["date"] - first).dt.days, "date": oil["date"],
        "ship": oil["ship"], "port": oil["port"], "bought": oil["action"] == "load and sail",
        "barrels": oil["barrels"], "price": oil["price_usd_per_bbl"],
        "gap": oil["price_usd_per_bbl"] - oil["futures_usd_per_bbl"],
    }).reset_index(drop=True)


def profit_rows(profit, trades):
    """One row per day, with <strategy>_hedged and <strategy>_unhedged in $M, and cargoes sold so far."""
    wide = {}
    for strategy, rows in profit.groupby("strategy"):
        rows = rows.set_index("date")
        sales = trades[(trades["strategy"] == strategy) & (trades["action"] == "sell")]
        wide[f"{strategy}_hedged"] = rows["hedged_profit_usd"] / 1e6
        wide[f"{strategy}_unhedged"] = rows["profit_usd"] / 1e6
        wide[f"{strategy}_sold"] = sales.groupby("date").size().reindex(rows.index, fill_value=0).cumsum()
    return pd.DataFrame(wide).reset_index()


def price_rows(prices, futures, days):
    """One row per day, with <port>_price and <port>_gap."""
    price = prices.pivot(index="date", columns="port", values="price_usd_per_bbl").loc[days]
    oil = futures.set_index("date")["price_usd_per_bbl"].loc[days]
    return pd.concat([price.add_suffix("_price"), price.sub(oil, axis=0).add_suffix("_gap")], axis=1).reset_index()


# ---------------- Figures ----------------
def map_figure(ships, shown_ships, ports, port_colors):
    fig = figure(name="map", sizing_mode="scale_width", x_range=(-112, 146), y_range=(-50, 74),
                 aspect_ratio=258 / 124, tools="pan,wheel_zoom,reset", toolbar_location="right", background_fill_color=SEA)
    fig.grid.visible = fig.axis.visible = False
    fig.outline_line_color = None

    land = [feature["geometry"]["coordinates"][0]   # [0] is the outer coastline
            for feature in json.loads((MAP_DATA / "ne_110m_land.geojson").read_text())["features"]]
    fig.patches([[point[0] for point in coast] for coast in land], [[point[1] for point in coast] for coast in land],
                fill_color=LAND, line_color=COAST, line_width=0.8)
    paths = [points for points, _ in load_paths().values()]
    fig.multi_line([path[:, 0].tolist() for path in paths], [path[:, 1].tolist() for path in paths],
                   line_color=QUIET, line_width=1, line_dash=[4, 4])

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


def profit_figure(source, strategies, days):
    fig = chart("profit", days, "$ million")
    fig.add_layout(Span(location=0, dimension="width", line_color=QUIET, line_width=1))
    lines = {strategy: fig.line("date", f"{strategy}_hedged", source=source, line_width=2,
                                line_color=STRATEGIES[strategy][1], line_join="round")
             for strategy in strategies}
    rows = [(STRATEGIES[strategy][0], f"@{strategy}_hedged{{$0.0}}M") for strategy in strategies]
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
    fig.legend.orientation = "horizontal"
    fig.legend.border_line_color = fig.legend.background_fill_color = None
    fig.legend.label_text_color = QUIET
    fig.legend.label_text_font_size = "12px"
    fig.legend.padding = fig.legend.margin = 0
    fig.add_layout(fig.legend[0], "above")
    return fig, lines, marks


# ---------------- The page ----------------
def build(name):
    tables = read_tables(name)
    strategies = [s for s in STRATEGIES if s in set(tables["profit"]["strategy"])]
    days = pd.DatetimeIndex(tables["profit"]["date"].unique())
    ports = tables["ports"]
    port_colors = {port: PORT_COLORS[i % len(PORT_COLORS)] for i, port in enumerate(ports["port"])}

    ships = ColumnDataSource(ship_rows(tables["ships"], set(ports.loc[ports["role"] == "load", "port"])))
    trades = trade_rows(tables["trades"], days[0])
    profit = ColumnDataSource(profit_rows(tables["profit"], tables["trades"]))
    prices = ColumnDataSource(price_rows(tables["prices"], tables["futures"], days))

    # Both map layers and the trade marks show only the rows that replay.js puts in these filters.
    ship_filter, trade_filter = IndexFilter([]), IndexFilter([])
    map_fig = map_figure(ships, CDSView(filter=ship_filter), ports, port_colors)
    profit_fig, profit_lines, profit_hover = profit_figure(profit, strategies, days)
    price_fig, price_lines, trade_marks = price_figure(prices, trades, CDSView(filter=trade_filter), port_colors, days)
    markers = [today_marker(fig) for fig in (profit_fig, price_fig)]

    strategy = RadioButtonGroup(name="strategy", labels=[STRATEGIES[s][0] for s in strategies], active=0)
    day = Slider(name="day", start=0, end=len(days) - 1, value=len(days) - 1, step=1, show_value=False,
                 sizing_mode="stretch_width")
    play = Toggle(name="play", label="Play", width=80)
    score = RadioButtonGroup(name="score", labels=["Hedged", "Unhedged"], active=0)
    view = RadioButtonGroup(name="view", labels=["Price", "Gap over oil"], active=0)

    args = dict(strategies=strategies, ships=ships, trades=trade_marks.data_source, profit=profit,
                ship_filter=ship_filter, trade_filter=trade_filter, trade_marks=trade_marks,
                profit_lines=list(profit_lines.values()), profit_hover=profit_hover,
                price_lines=list(price_lines.values()), ports=list(port_colors),
                futures_boxes=[box for box, _ in markers], today_lines=[line for _, line in markers],
                strategy=strategy, day=day, play=play, score=score, view=view, play_ms=PLAY_MS)
    replay = CustomJS(args=args, code=(HERE / "replay.js").read_text())
    for widget, attribute in [(strategy, "active"), (day, "value"), (score, "active"), (view, "active"), (play, "active")]:
        widget.js_on_change(attribute, replay)

    document = curdoc()
    for root in [map_fig, profit_fig, price_fig, strategy, day, play, score, view]:
        document.add_root(root)
    document.js_on_event("document_ready", replay)   # draw the first day

    template = (HERE / "page.html").read_text()
    return file_html(document, resources=INLINE, title="Crude tanker desk", template=template, template_variables={
        "kind": tables["profit"]["kind"].iloc[0], "first": days[0], "last": days[-1],
        "scores": [(s, *STRATEGIES[s]) for s in strategies], "ships": sorted(tables["ships"]["ship"].unique()),
    })


if __name__ == "__main__":
    page = HERE / "dashboard.html"
    page.write_text(build(sys.argv[1] if len(sys.argv) > 1 else "dummy_5y"), encoding="utf-8")
    print(f"Saved {page.relative_to(ROOT)} ({page.stat().st_size / 1e6:.1f} MB). Open it in a browser.")
