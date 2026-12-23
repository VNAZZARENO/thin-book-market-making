"""Independent checks of the replay on real days: causality, fills against real prints, markouts through pandas."""
import json
import sys

import numpy as np
import pandas as pd

import config as C
from analysis import book as B
from analysis.backtest import account, simulate
from analysis.calibrate import trailing


def main(cases):
    lot = json.loads((C.OUT / "universe.json").read_text())["lot_eur"]
    v = dict(name="", fair="mid", m=2.0, k=2.0, c=None)
    for s, d in cases:
        ev, cal = B.load(s, d), trailing(s, d)
        sim = simulate(ev, cal, v, d, lot, cross=False)
        f = sim["fills"]
        # 1. causality: hide everything after 14:00, fills before 14:00 must be identical
        cut = sim["day0"] + 14 * 3600 * 1_000_000
        w = ev["ts"] < cut
        part = dict(ev, ts=ev["ts"][w], code=ev["code"][w], tick=ev["tick"][w], amt=ev["amt"][w])
        g = simulate(part, cal, v, d, lot, cross=False)["fills"]
        same = np.array_equal(f[f[:, 0] < cut], g)
        # 2. every fill sits on a real print of the right side, at our price or worse, and never exceeds the printed volume
        pr = pd.DataFrame(dict(t=ev["ts"], c=ev["code"], p=ev["tick"], a=ev["amt"]))
        pr = pr[pr.c.isin([2, 3])]
        vol_ok = True
        for (t, side), q in pd.DataFrame(f[:, :4], columns=["t", "s", "p", "q"]).groupby(["t", "s"]):
            z = pr[(pr.t == t) & (pr.c == (3 if side > 0 else 2))]
            z = z[z.p <= q.p.max()] if side > 0 else z[z.p >= q.p.min()]
            vol_ok &= q.q.sum() <= z.a.sum() + 1e-6
        # 3. markouts recomputed with merge_asof
        a = account(f, sim["mt"], sim["mv"], sim["s"], ev["base"], sim["unit"], 0, 0)
        mids = pd.DataFrame(dict(ts=sim["mt"], mid=sim["mv"]))
        err = 0.0
        for h in C.MARKOUTS_S:
            k = pd.DataFrame(dict(ts=f[:, 0].astype(np.int64) + h * 1_000_000))
            fut = pd.merge_asof(k, mids, on="ts")["mid"].to_numpy()
            e = abs((f[:, 1] * (fut - f[:, 2]) * f[:, 3]).sum() * sim["unit"] - a[f"mo_{h}"])
            assert np.isfinite(e), "nan markout"
            err = max(err, e)
        idn = a["spread"] + a["adverse"] + a["inventory"] - a["liquidation"] - a["pnl"]
        print(f"{s} {d}: {len(f)} fills, causal {same}, within printed volume {vol_ok}, markout error {err:.1e}, identity error {idn:.1e}")
        if not (same and vol_ok and err < 1e-6 and abs(idn) < 1e-6):
            sys.exit(1)


if __name__ == "__main__":
    main([("APE-EUR", "2026-05-01"), ("INJ-EUR", "2026-06-01"), ("KSM-EUR", "2025-08-01"), ("AKT-EUR", "2025-05-01")])
