"""Raw Tardis CSV -> compact event arrays for the replay engine, with integrity counts."""
import json
import sys

import numpy as np
import pandas as pd

import config as C
from analysis.engine import RESET
from analysis.fetch import load_trades, raw_file


def to_events(book, trades):
    """book: timestamp, local_timestamp, is_snapshot, side, price, amount. trades: timestamp, side, price, amount."""
    snap = book.is_snapshot.to_numpy()
    lts = book.local_timestamp.to_numpy()
    first = np.flatnonzero(snap)[0]                      # updates before the first snapshot are unusable
    book, snap, lts = book.iloc[first:], snap[first:], lts[first:]
    start = snap & ~np.r_[False, snap[:-1] & (lts[1:] == lts[:-1])]
    px = book.price.to_numpy()
    sample = np.r_[px[:200_000], trades.price.to_numpy()]
    dec = next(d for d in range(12) if np.allclose(sample * 10**d, np.round(sample * 10**d), rtol=0, atol=1e-4))
    bts = np.maximum.accumulate(book.timestamp.to_numpy().astype(np.int64))
    tts = trades.timestamp.to_numpy().astype(np.int64)
    j = np.clip(np.searchsorted(bts, tts - 1), 0, len(bts) - 1)     # prints within 1 us join the group of their update
    tts = np.where(np.abs(bts[j] - tts) <= 1, bts[j], tts)
    keep = tts >= bts[0]
    tr = trades[keep]
    ts = np.concatenate([bts[start], tts[keep], bts])
    order_in = np.concatenate([np.full(start.sum(), 1), np.zeros(keep.sum()), np.full(len(bts), 2)])
    code = np.concatenate([np.full(start.sum(), RESET), np.where(tr.side == "buy", 2, 3),
                           np.where(book.side == "bid", 0, 1)]).astype(np.int8)
    seq = np.concatenate([np.flatnonzero(start) - 0.5, np.zeros(keep.sum()), np.arange(len(bts))])
    tick = np.concatenate([np.zeros(start.sum()), np.round(tr.price.to_numpy() * 10**dec), np.round(px * 10**dec)])
    amt = np.concatenate([np.zeros(start.sum()), tr.amount.to_numpy(), book.amount.to_numpy()])
    # inside a timestamp: prints first, then resets and updates in file order
    o = np.lexsort((seq, order_in > 0, ts))
    ts, code, tick, amt = ts[o], code[o], tick[o], amt[o]
    ref = np.median(tick[code < 2])
    lo, hi = np.floor(ref * 0.4), np.ceil(ref * 1.6)
    in_band = (code == RESET) | ((tick >= lo) & (tick <= hi))
    base = int(lo)
    tick = np.where(code == RESET, 0, tick - base)
    return dict(ts=ts[in_band], code=code[in_band], tick=tick[in_band].astype(np.int64), amt=amt[in_band].astype(np.float64),
                n_ticks=int(hi - lo) + 1, base=base, dec=dec)


def build(symbol, day):
    dest = C.BOOK / f"{symbol}_{day}.npz"
    if dest.exists():
        return dest
    book = pd.read_csv(raw_file("incremental_book_L2", symbol, day),
                       usecols=["timestamp", "local_timestamp", "is_snapshot", "side", "price", "amount"],
                       dtype={"side": "category"})
    tr = load_trades(symbol, day)
    ev = to_events(book, tr)
    tmp = dest.with_suffix(".tmp.npz")
    np.savez_compressed(tmp, **ev)
    tmp.rename(dest)
    raw_file("incremental_book_L2", symbol, day).unlink()
    print(symbol, day, len(ev["ts"]), "events", len(tr), "prints", "dec", ev["dec"], flush=True)
    return dest


def load(symbol, day):
    z = np.load(C.BOOK / f"{symbol}_{day}.npz")
    return {k: (z[k] if z[k].ndim else z[k].item()) for k in z.files}


if __name__ == "__main__":
    k, n = int(sys.argv[1]), int(sys.argv[2])
    u = json.loads((C.OUT / "universe.json").read_text())
    jobs = [(s, d) for d in C.ALL_DAYS for s in u["pairs"] + [u["witness"]]]
    for s, d in jobs[k::n]:
        try:
            build(s, d)
        except Exception as e:                            # reported, then visible as a missing pair-day
            print("FAILED", s, d, repr(e), flush=True)
