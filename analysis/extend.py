"""Exploratory, after the test was opened: longer skew ladder at m*, and robustness of the dispersion ratio."""
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

import config as C
from analysis import book as B
from analysis.backtest import row, simulate
from analysis.calibrate import glft_coef, trailing
from analysis.evaluate import avg, boot, boot_index, ci, compare, cube, summarise, wstd

LADDER = (0.0, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0)


def job(a):
    s, d, m, c, lot = a
    ev, cal = B.load(s, d), trailing(s, d)
    vs = [dict(name=f"k{k}", fair="mid", m=m, k=k, c=None) for k in LADDER] + [dict(name=f"glft_c{c}", fair="mid", m=None, k=None, c=c)]
    out = []
    for v in vs:
        sim = simulate(ev, cal, v, d, lot, cross=False)
        r = row(sim, s, d, v, "base", C.LATENCY_US, False, lot)
        if v["c"]:
            r["glft_half_bp"], r["glft_shift_bp"] = glft_coef(cal["sigma"], cal["A"], cal["k"], c)
        out.append(r)
    return out


def robustness(x, y):
    """Dispersion ratio with each pair-day left out in turn, by pair, and with mean absolute deviations."""
    r = np.full(x.shape, np.nan)
    for i in range(x.shape[0]):
        for j in range(x.shape[1]):
            mask = np.ones(x.shape, bool)
            mask[i, j] = False

            def sd(a):
                b = np.where(mask, a, np.nan)
                return np.sqrt(np.nansum((b - np.nanmean(b, 0)) ** 2) / (mask.sum() - x.shape[1]))
            r[i, j] = sd(y) / sd(x)
    dx = (x - x.mean(0)) ** 2
    mad = lambda a: np.abs(a - np.median(a, 0)).mean()
    return dict(ratio=float(wstd(y) / wstd(x)), loo_min=float(r.min()), loo_max=float(r.max()), loo_worst=[int(v) for v in np.unravel_index(r.argmax(), r.shape)],
                top_day_variance_share=float(dx.max() / dx.sum()), mad_ratio=float(mad(y) / mad(x)),
                by_pair=[float(v) for v in y.std(0) / x.std(0)], worst=[float(x.min()), float(y.min())])


if __name__ == "__main__":
    u, ch = json.loads((C.OUT / "universe.json").read_text()), json.loads((C.OUT / "choice.json").read_text())["prints"]
    c = float(ch["glft"].split("_c")[1])
    out = {}
    with ProcessPoolExecutor(3) as p:
        for per, days in (("train", C.TRAIN_DAYS), ("test", C.TEST_DAYS)):
            r = pd.DataFrame([x for o in p.map(job, [(s, d, ch["m"], c, u["lot_eur"]) for d in days for s in u["pairs"]]) for x in o])
            r.to_csv(C.OUT / f"ladder_{per}.csv", index=False)
            idx = boot_index(len(days), len(u["pairs"]))
            names = list(dict.fromkeys(r.variant))
            out[per] = dict(strategies={n: summarise(r, n, idx) for n in names},
                            versus_symmetric={n: compare(r, "k0.0", n, idx) for n in names if n != "k0.0"},
                            robustness={n: robustness(cube(r, "k0.0", "pnl"), cube(r, n, "pnl")) for n in names if n != "k0.0"})
            g = r[r.variant == ch["glft"]]
            out[per]["glft_half_bp"], out[per]["glft_shift_bp"] = float(g.glft_half_bp.median()), float(g.glft_shift_bp.median())
    t = pd.read_csv(C.OUT / "test_runs.csv")
    t = t[(t.rule == "prints") & (t.queue == "base") & (t.latency_ms == 200) & t.symbol.isin(u["pairs"])]
    out["m1"] = robustness(cube(t, "mid_m1.0_k0.0", "pnl"), cube(t, "mid_m1.0_k2.0", "pnl"))
    (C.OUT / "ladder.json").write_text(json.dumps(out, indent=1))
    for per in ("train", "test"):
        o = out[per]
        print(per, "glft half, shift bp", o["glft_half_bp"], o["glft_shift_bp"])
        for n, s in o["strategies"].items():
            v, q = o["versus_symmetric"].get(n, {}), o["robustness"].get(n, {})
            print(n, *(round(s[k], 2) for k in ("pnl", "std", "edge", "stale", "adverse", "inventory", "traded", "half_life_min", "both")), "pnl_ci", np.round(s["pnl_ci"], 1),
                  "| ratio", round(v.get("std_ratio", 1), 2), np.round(v.get("std_ratio_ci", [1, 1]), 2), "loo", round(q.get("loo_min", 1), 2), round(q.get("loo_max", 1), 2),
                  "mad", round(q.get("mad_ratio", 1), 2), "top", round(q.get("top_day_variance_share", 0), 2), "pairs", np.round(q.get("by_pair", []), 2))
    print("m1", out["m1"])
