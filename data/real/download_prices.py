"""Download the free prices. Nothing here needs an account or a key.

Run from the project folder:  python data/real/download_prices.py
It writes data/real/series_prices.csv, which Git ignores: free to download does not
mean free to republish. Running it again fetches only the Shanghai days it doesn't have yet.

ONE ROW PER PUBLISHED PRICE, exactly as published: no filling, no changes of unit
    date, series, contract, price, volume      contract and volume are for Shanghai only

    wti_cushing     USD per barrel   spot at Cushing, Oklahoma     EIA, through FRED
    brent_spot      USD per barrel   spot, loaded in the North Sea EIA, through FRED
    yuan_per_usd    yuan per dollar  Federal Reserve, through FRED
    brent_futures   USD per barrel   first contract month          Yahoo Finance, BZ=F
    dubai_futures   USD per barrel   first contract month          Yahoo Finance, DCB=F
    bonny_light     USD per barrel   Nigeria's crude, spot         Central Bank of Nigeria, typos and all
    sc_shanghai     yuan per barrel  settlement of every contract  Shanghai exchange (INE)

Which port uses which series is decided in port_prices.csv, and desk/real_prices.py
turns the two into prices per port.
"""
import io
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

OUT = Path(__file__).parent / "series_prices.csv"
START, END = "2018-01-01", "2025-12-31"
SHANGHAI_START = "2018-03-26"   # the first day the contract traded

FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv"
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{}"
SHANGHAI = "https://www.ine.cn/data/tradedata/future/dailydata/kx{:%Y%m%d}.dat"
BONNY = "https://www.cbn.gov.ng/api/GetAllDailyCrude"   # the numbers behind www.cbn.gov.ng/rates/DailyCrude.html


def get(url, **options):
    """One request, tried up to four times. A 404 comes back as it is, because it can mean a holiday."""
    for wait in [2, 5, 15, None]:
        try:
            reply = requests.get(url, timeout=60, **options)
            if reply.ok or reply.status_code == 404:
                return reply
            problem = f"HTTP {reply.status_code}"
        except requests.RequestException as error:
            problem = error
        if wait is None:
            raise RuntimeError(f"Could not download {url}: {problem}")
        time.sleep(wait)


def fred(code, name):
    reply = get(FRED, params={"id": code, "cosd": START, "coed": END})
    table = pd.read_csv(io.StringIO(reply.text))
    table.columns = ["date", "price"]
    return table.dropna().assign(series=name)   # FRED lists holidays with a blank


def yahoo(code, name):
    # The end date is not included, so ask for one day more. Yahoo refuses requests without a browser name.
    first, last = [int(pd.Timestamp(day, tz="America/New_York").timestamp())
                   for day in (START, pd.Timestamp(END) + pd.Timedelta(days=1))]
    reply = get(YAHOO.format(code), params={"period1": first, "period2": last, "interval": "1d"},
                headers={"User-Agent": "Mozilla/5.0"})
    result = reply.json()["chart"]["result"][0]
    dates = pd.to_datetime(result["timestamp"], unit="s", utc=True).tz_convert("America/New_York")
    table = pd.DataFrame({"date": dates.strftime("%Y-%m-%d"),
                          "price": result["indicators"]["quote"][0]["close"]})
    return table.dropna().round(2).assign(series=name)


def shanghai_day(day):
    """Every crude contract's settlement on one day, or nothing if the exchange was closed."""
    reply = get(SHANGHAI.format(day))
    if reply.status_code == 404:
        return []
    rows = []
    for row in reply.json()["o_curinstrument"]:
        contract = str(row["DELIVERYMONTH"]).strip()
        # sc_f is crude. Its subtotal line has no month, and sc_tas is another way of trading the same contracts.
        if row["PRODUCTID"].strip() == "sc_f" and contract.isdigit() and row["SETTLEMENTPRICE"] != "":
            rows.append({"date": f"{day:%Y-%m-%d}", "series": "sc_shanghai", "contract": contract,
                         "price": float(row["SETTLEMENTPRICE"]), "volume": int(row["VOLUME"] or 0)})
    return rows


def shanghai():
    saved = pd.read_csv(OUT, dtype={"contract": str}) if OUT.exists() else pd.DataFrame(columns=["date", "series"])
    saved = saved[saved["series"] == "sc_shanghai"]
    days = [day for day in pd.bdate_range(SHANGHAI_START, END) if f"{day:%Y-%m-%d}" not in set(saved["date"])]
    print(f"Shanghai: {len(days)} days to ask for")
    with ThreadPoolExecutor(4) as pool:   # four at a time, to go easy on the exchange's site
        rows = [row for found in pool.map(shanghai_day, days) for row in found]
    return pd.concat([saved, pd.DataFrame(rows)], ignore_index=True)


def bonny_light():
    table = pd.DataFrame(get(BONNY).json()).sort_values("id")
    table["date"] = pd.to_datetime(table["postDate"], format="%d/%m/%Y").dt.strftime("%Y-%m-%d")
    table["price"] = table["crudeOilPrice"].astype(float)
    table = table.drop_duplicates("date", keep="last")   # two days are listed twice: keep the later entry
    return table.query("@START <= date <= @END")[["date", "price"]].assign(series="bonny_light")


if __name__ == "__main__":
    tables = [fred("DCOILWTICO", "wti_cushing"), fred("DCOILBRENTEU", "brent_spot"),
              fred("DEXCHUS", "yuan_per_usd"), yahoo("BZ=F", "brent_futures"),
              yahoo("DCB=F", "dubai_futures"), bonny_light(), shanghai()]
    prices = pd.concat(tables, ignore_index=True)[["date", "series", "contract", "price", "volume"]]
    prices["volume"] = prices["volume"].astype("Int64")   # whole numbers, blank where there is none
    prices = prices.sort_values(["series", "date", "contract"])
    prices.to_csv(OUT, index=False)
    print(prices.groupby("series")["date"].agg(["nunique", "min", "max"]))
