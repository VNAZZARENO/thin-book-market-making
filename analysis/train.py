"""Training half (2025): every declared variant on the five thin pairs, then the choices of initial_plan.md."""
import json

import numpy as np
import pandas as pd

import config as C
from analysis.backtest import run, variants

SCENARIOS = [("base", C.LATENCY_US, True), ("base", C.LATENCY_US, False)]


def within_std(d, col="pnl"):
    x = d[col] - d.groupby("symbol")[col].transform("mean")
    return np.sqrt((x**2).sum() / (len(x) - d.symbol.nunique()))


def table(res):
    g = res.groupby("variant")
    t = g[["pnl", "edge", "stale", "spread", "adverse", "inventory", "liquidation", "traded", "n_fills", "both", "at_best",
           "peak_eur", "half_life_min", "fee_maker"]].mean()
    t["std"] = pd.Series({n: within_std(d) for n, d in g})
    return t


def choose(t):
    sym = {m: t.pnl[f"mid_m{m}_k0.0"] for m in C.M_GRID + C.M_WIDE}
    m = max(sym, key=sym.get)
    ref = t.loc[f"mid_m{m}_k0.0"]
    cap = C.K1_COST_CAP * ref.edge

    def pick(names):
        ok = [n for n in names if ref.pnl - t.pnl[n] <= cap]
        return min(ok or names, key=lambda n: t["std"][n]), bool(ok)
    k, k_ok = pick([f"mid_m{m}_k{k}" for k in C.K_GRID if k > 0])
    c, c_ok = pick([f"glft_c{c}" for c in C.C_GRID])
    kval = float(k.split("_k")[1])
    micro = f"micro_m{m}_k{kval}" if m in C.M_GRID else None
    return dict(symmetric=f"mid_m{m}_k0.0", skew=k, glft=c, micro=micro, m=m, k=kval, k_within_cost_cap=k_ok, c_within_cost_cap=c_ok)


if __name__ == "__main__":
    u = json.loads((C.OUT / "universe.json").read_text())
    res, cal = run(u["pairs"], C.TRAIN_DAYS, [v["name"] for v in variants()], SCENARIOS, u["lot_eur"])
    res.to_csv(C.OUT / "train_runs.csv", index=False)
    cal.to_csv(C.OUT / "train_calibration.csv", index=False)
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
    ch = {}
    for rule, cross in (("book", True), ("prints", False)):
        t = table(res[res.cross == cross])
        t.to_csv(C.OUT / f"train_table_{rule}.csv")
        ch[rule] = choose(t)
        print(rule); print(t.round(2).to_string()); print(ch[rule])
    (C.OUT / "choice.json").write_text(json.dumps(ch, indent=1))
