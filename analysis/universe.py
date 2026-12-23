"""Universe rule of initial_plan.md, applied to the three selection days only."""
import json

import numpy as np
import pandas as pd

import config as C
from analysis.fetch import download, load_trades


def aggressive_orders(tr):
    """One marketable order = all prints sharing timestamp and aggressor side."""
    tr = tr.assign(notional=tr.price * tr.amount)
    return tr.groupby(["symbol", "timestamp", "side"], as_index=False).agg(notional=("notional", "sum"))


def candidates():
    meta = json.loads(download(C.META, C.RAW / "kraken_meta.json").read_text())
    out = []
    for s in meta["datasets"]["symbols"]:
        base, _, quote = s["id"].partition("-")
        if (quote == "EUR" and base not in C.EXCLUDED_BASES and "incremental_book_L2" in s["dataTypes"]
                and s["availableSince"][:10] <= C.SELECTION_DAYS[0] and s["availableTo"][:10] >= C.TEST_DAYS[-1]):
            out.append(s["id"])
    return out


def select():
    cands = candidates()
    counts, notion = {}, {}
    for d in C.SELECTION_DAYS:
        o = aggressive_orders(load_trades("SPOT", d))
        o["symbol"] = o.symbol.str.replace("/", "-")
        g = o[o.symbol.isin(cands)].groupby("symbol").notional
        counts[d], notion[d] = g.size(), g.mean()
    n = pd.DataFrame(counts).reindex(cands).fillna(0)
    tab = n.copy()
    tab["orders"] = np.exp(np.log(n.clip(lower=0.5)).mean(axis=1))
    tab["mean_order_eur"] = pd.DataFrame(notion).mean(axis=1)
    pool = tab[tab.orders.between(C.ORDERS_MIN, C.ORDERS_MAX)].copy()
    pool["dist"] = np.abs(np.log(pool.orders / C.ORDERS_TARGET))
    pool = pool.sort_values("dist")
    chosen, rows = [], []
    for sym in pool.index:
        q = pd.read_csv(download(f"{C.BASE}/quotes/2024/12/01/{sym}.csv.gz", C.RAW / f"q_{sym}.csv.gz"),
                        usecols=["timestamp", "bid_price", "ask_price"]).dropna()
        dt = q.timestamp.diff().shift(-1).fillna(0).to_numpy()
        px = np.r_[q.bid_price, q.ask_price]
        dec = next(d for d in range(11) if np.allclose(px * 10**d, np.round(px * 10**d), atol=1e-4))
        spr = (q.ask_price - q.bid_price).to_numpy()
        order = np.argsort(spr)
        med = spr[order][np.searchsorted(np.cumsum(dt[order]), dt.sum() / 2)]
        mid = np.median(px)
        ok = med * 10**dec >= C.SPREAD_MIN_TICKS - 1e-6 and 1e4 * med / mid >= C.SPREAD_MIN_BP
        rows.append(dict(symbol=sym, orders=pool.orders[sym], mean_order_eur=pool.mean_order_eur[sym],
                         spread_ticks=med * 10**dec, spread_bp=1e4 * med / mid, kept=bool(ok)))
        (C.RAW / f"q_{sym}.csv.gz").unlink()
        if ok:
            chosen.append(sym)
        if len(chosen) == C.N_PAIRS:
            break
    rows = pd.DataFrame(rows)
    lot = max(100.0, round(rows[rows.kept].mean_order_eur.median() / 100) * 100.0)
    rows.to_csv(C.OUT / "universe.csv", index=False)
    (C.OUT / "universe.json").write_text(json.dumps(dict(
        pairs=chosen, witness=C.WITNESS, lot_eur=lot, n_candidates=len(cands), n_in_band=len(pool)), indent=1))
    return rows, lot


if __name__ == "__main__":
    r, lot = select()
    print(r.round(2).to_string(), "\nlot", lot)
