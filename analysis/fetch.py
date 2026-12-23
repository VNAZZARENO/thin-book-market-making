"""Downloads: Tardis.dev free first-of-month files for Kraken. Raw files stay local."""
import time

import pandas as pd
import requests

import config as C


def download(url, dest):
    if dest.exists() and dest.stat().st_size:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(5):
        try:
            with requests.get(url, stream=True, timeout=90, headers={"User-Agent": "research-client"}) as r:
                r.raise_for_status()
                tmp = dest.with_suffix(dest.suffix + ".part")
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
                want = r.headers.get("content-length")
                if want and tmp.stat().st_size != int(want):
                    raise IOError("truncated download")
                tmp.rename(dest)
                return dest
        except (requests.RequestException, IOError):
            if attempt == 4:
                raise
            time.sleep(3 * (attempt + 1))


def raw_file(kind, symbol, day):
    url = f"{C.BASE}/{kind}/{day.replace('-', '/')}/{symbol}.csv.gz"
    return download(url, C.RAW / f"{kind}_{symbol}_{day}.csv.gz")


def load_trades(symbol, day):
    return pd.read_csv(raw_file("trades", symbol, day), usecols=["symbol", "timestamp", "side", "price", "amount"])
