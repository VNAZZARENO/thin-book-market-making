"""Held-out half (2026): chosen configurations, kill criteria, two-way bootstrap, sensitivities."""
import json

import numpy as np
import pandas as pd

import config as C
from analysis.backtest import run
from analysis.train import within_std

RULES = {"book": True, "prints": False}        # frozen rule (lower bound) and real prints only, see CHANGELOG
SENS = [("base", C.LATENCY_US), ("pessimistic", C.LATENCY_US), ("optimistic", C.LATENCY_US), ("base", 50_000), ("base", 1_000_000)]


def cube(res, name, col):
    return res[res.variant == name].pivot(index="day", columns="symbol", values=col).to_numpy()


def boot_index(n_days, n_pairs, n=C.N_BOOT, seed=11):
    rng = np.random.default_rng(seed)
    return rng.integers(0, n_days, (n, n_days)), rng.integers(0, n_pairs, (n, n_pairs))


def boot(x, idx, stat):
    """x: day x pair matrices, resampled together. stat works on the last two axes."""
    d, p = idx
    return stat(*[a[d[:, :, None], p[:, None, :]] for a in x])


def ci(v):
    return [float(q) for q in np.nanpercentile(v, [2.5, 97.5])]


def tot(a):
    return a.sum((-2, -1))


def avg(a):
    return a.mean((-2, -1))


def wstd(a):
    """Standard deviation of daily P&L after removing each pair's own mean."""
    n, k = a.shape[-2:]
    return np.sqrt(tot((a - a.mean(-2, keepdims=True)) ** 2) / (n * k - k))


def summarise(res, name, idx):
    d = res[res.variant == name]
    out = {c: float(d[c].mean()) for c in ["pnl", "edge", "stale", "spread", "adverse", "inventory", "liquidation", "traded", "n_fills",
                                           "both", "any", "at_best", "peak_eur", "fee_maker", "fee_taker", "n_orders", "cross_fills"]}
    out["half_life_min"] = float(d.half_life_min.median())
    out["std"] = float(within_std(d))
    pnl, tr = cube(res, name, "pnl"), cube(res, name, "traded")
    net = pnl - cube(res, name, "fee_maker") - cube(res, name, "fee_taker")
    out["pnl_ci"] = ci(boot([pnl], idx, avg))
    out["net_tier1"], out["net_tier1_ci"] = float(net.mean()), ci(boot([net], idx, avg))
    be = lambda a, b: 1e4 * tot(a) / tot(b)
    out["breakeven_fee_bp"], out["breakeven_fee_ci"] = float(be(pnl, tr)), ci(boot([pnl, tr], idx, be))
    out["share_pos_days"] = float((pnl > 0).mean())
    for h in C.MARKOUTS_S:
        mo = cube(res, name, f"mo_{h}")
        out[f"mo_{h}_bp"], out[f"mo_{h}_ci"] = float(be(mo, tr)), ci(boot([mo, tr], idx, be))
    sp = cube(res, name, "spread")
    out["mo_0_bp"], out["mo_0_ci"] = float(be(sp, tr)), ci(boot([sp, tr], idx, be))
    ed = cube(res, name, "edge")
    out["edge_bp"] = float(be(ed, tr))
    return out


def compare(res, a, b, idx):
    """b against the symmetric reference a."""
    x, y, e = cube(res, a, "pnl"), cube(res, b, "pnl"), cube(res, a, "edge")
    ratio = lambda x, y: wstd(y) / wstd(x)
    r = boot([x, y], idx, ratio)
    dm = boot([x, y], idx, lambda x, y: avg(y - x))
    cost = boot([x, y, e], idx, lambda x, y, e: tot(x - y) / tot(e))
    return dict(std_ratio=float(ratio(x, y)), std_ratio_ci=ci(r), dmean=float((y - x).mean()), dmean_ci=ci(dm),
                cost_share=float((x - y).sum() / e.sum()), cost_share_ci=ci(cost))


def criteria(s, c):
    k1 = dict(std_cut=1 - c["std_ratio"], ratio_ci=c["std_ratio_ci"], cost_share=c["cost_share"], cost_share_ci=c["cost_share_ci"],
              passed=bool(1 - c["std_ratio"] >= C.K1_STD_CUT and c["std_ratio_ci"][1] < 1 and c["cost_share"] <= C.K1_COST_CAP))
    k2 = dict(mean=s["pnl"], ci=s["pnl_ci"], passed=bool(s["pnl"] > 0 and s["pnl_ci"][0] > 0))
    k3 = dict(mean=s["net_tier1"], ci=s["net_tier1_ci"], passed=bool(s["net_tier1"] > 0))
    v = "GO" if k1["passed"] and k2["passed"] and k3["passed"] else ("CONDITIONAL" if k1["passed"] and k2["passed"] else "KILL")
    return dict(K1_skew=k1, K2_no_fee=k2, K3_tier1=k3, verdict=v)


if __name__ == "__main__":
    u = json.loads((C.OUT / "universe.json").read_text())
    ch = json.loads((C.OUT / "choice.json").read_text())
    names = {}
    for rule, c in ch.items():
        names[rule] = list(dict.fromkeys([f"mid_m{c['m']}_k{k}" for k in C.K_GRID] + [c["glft"]] + ([c["micro"]] if c["micro"] else [])
                                         + [f"mid_m1.0_k{k}" for k in C.K_GRID] + ["micro_m1.0_k2.0"]))
    parts, cals = [], []
    for rule, cross in RULES.items():
        r, cal = run(u["pairs"], C.TEST_DAYS, names[rule], [(q, l, cross) for q, l in SENS], u["lot_eur"])
        w, wcal = run([u["witness"]], C.TEST_DAYS, names[rule], [(*SENS[0], cross)], u["lot_eur"], procs=2)
        parts += [r.assign(rule=rule), w.assign(rule=rule)]
        cal = pd.concat([cal, wcal])
    res = pd.concat(parts)
    mk = pd.read_csv(C.OUT / "market_days.csv")[["symbol", "day", "market_eur", "orders"]]
    res = res.merge(mk, on=["symbol", "day"], how="left")
    res.to_csv(C.OUT / "test_runs.csv", index=False)
    cal.to_csv(C.OUT / "test_calibration.csv", index=False)
    out = {}
    for rule in RULES:
        for q, l in SENS:
            for grp, syms in (("thin", u["pairs"]), ("witness", [u["witness"]])):
                if grp == "witness" and (q, l) != SENS[0]:
                    continue
                d = res[(res.rule == rule) & (res.queue == q) & (res.latency_ms == l / 1000) & res.symbol.isin(syms)]
                idx = boot_index(d.day.nunique(), len(syms))
                o = {n: summarise(d, n, idx) | dict(share_of_market=float(d[d.variant == n].traded.sum() / d[d.variant == n].market_eur.sum()))
                     for n in names[rule]}
                cmp_ = {n: compare(d, ch[rule]["symmetric"] if "m1.0" not in n else "mid_m1.0_k0.0", n, idx) for n in names[rule]
                        if not n.endswith("_k0.0")}
                out[f"{grp}|{rule}|{q}|{l // 1000}ms"] = dict(strategies=o, versus_symmetric=cmp_)
    out["criteria"] = {}
    for rule in RULES:
        b = out[f"thin|{rule}|base|{C.LATENCY_US // 1000}ms"]
        out["criteria"][rule] = criteria(b["strategies"][ch[rule]["skew"]], b["versus_symmetric"][ch[rule]["skew"]])
    out["n_pair_days"] = int(res[res.symbol.isin(u["pairs"])].groupby(["symbol", "day"]).ngroups)
    (C.OUT / "test_results.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out["criteria"], indent=1))
    for k, v in out.items():
        if "|" in k and "|base|200ms" in k:
            print(k)
            print(pd.DataFrame(v["strategies"]).T[["pnl", "pnl_ci", "std", "edge", "stale", "adverse", "inventory", "traded", "n_fills",
                                                    "breakeven_fee_bp", "net_tier1", "half_life_min", "share_of_market", "both", "at_best"]].to_string())
            print(pd.DataFrame(v["versus_symmetric"]).T.to_string())
