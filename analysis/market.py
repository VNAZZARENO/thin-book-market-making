"""Market side: data quality, activity, spreads and the simplified Glosten-Milgrom check on every real marketable order."""
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

import config as C
from analysis.calibrate import day_stats, tw_median
from analysis.evaluate import boot, boot_index, ci, tot


def one(job):
    s, day = job
    d = day_stats(s, day)
    mid, spr = 0.5 * (d["bid"] + d["ask"]), d["ask"] - d["bid"]
    e = ~d["o_late"]
    imp, eff, eur = d["o_imp"][e][:, 3], d["o_eff"][e], d["o_eur"][e]
    up, dn = imp > eff, imp < -eff
    return dict(symbol=s, day=day, messages=int(d["n_msg"]), resets=int(d["n_reset"]), max_gap_s=float(d["max_gap_s"]),
                crossed=int(d["crossed"]), orders=len(d["o_t"]), market_eur=d["o_eur"].sum(), spread_ticks=tw_median(d["t"], spr),
                half_spread_bp=tw_median(d["t"], 5e3 * spr / mid), touch_eur=tw_median(d["t"], 0.5 * (d["bq"] + d["aq"]) * mid * d["unit"]),
                sigma_day_pct=100 * np.sqrt(np.nansum(np.diff(np.log(d["m1"])) ** 2)),
                n=e.sum(), eff_sum=eff.sum(), imp_sum=imp.sum(), up=up.sum(), dn=dn.sum(), up_sum=imp[up].sum(), dn_sum=-imp[dn].sum(),
                eur=eur.sum(), eff_eur=(eff * eur).sum(), imp_eur=(imp * eur).sum(),
                **{f"imp{h}_sum": d["o_imp"][e][:, i].sum() for i, h in enumerate(C.MARKOUTS_S)})


def gm(d):
    """p = net share of orders followed by a move larger than the half-spread paid, J = mean size of those moves."""
    n = d.n.sum()
    p = (d.up.sum() - d.dn.sum()) / n
    J = (d.up_sum.sum() + d.dn_sum.sum()) / (d.up.sum() + d.dn.sum())
    return dict(orders=int(n), informed_share=p, move_bp=J, p_times_J_bp=p * J, mean_impact_bp=d.imp_sum.sum() / n,
                effective_half_spread_bp=d.eff_sum.sum() / n, quoted_half_spread_bp=d.half_spread_bp.median(),
                impact_eur_weighted_bp=d.imp_eur.sum() / d.eur.sum(), effective_eur_weighted_bp=d.eff_eur.sum() / d.eur.sum())


def gm_ci(d, days, syms):
    piv = {c: d.pivot(index="day", columns="symbol", values=c).loc[days, syms].to_numpy(float)
           for c in ["n", "eff_sum", "imp_sum", "up", "dn", "up_sum", "dn_sum"]}
    idx = boot_index(len(days), len(syms), 4000)
    a = list(piv.values())
    pj = lambda n, e, i, u, w, us, ds: (tot(u) - tot(w)) / tot(n) * (tot(us) + tot(ds)) / (tot(u) + tot(w))
    return dict(p_times_J_ci=ci(boot(a, idx, pj)), mean_impact_ci=ci(boot(a, idx, lambda n, e, i, *_: tot(i) / tot(n))),
                realised_ci=ci(boot(a, idx, lambda n, e, i, *_: tot(e - i) / tot(n))),
                effective_ci=ci(boot(a, idx, lambda n, e, i, *_: tot(e) / tot(n))))


if __name__ == "__main__":
    u = json.loads((C.OUT / "universe.json").read_text())
    syms = u["pairs"] + [u["witness"]]
    with ProcessPoolExecutor(3) as p:
        m = pd.DataFrame(list(p.map(one, [(s, d) for d in C.ALL_DAYS for s in syms])))
    m.to_csv(C.OUT / "market_days.csv", index=False)
    study = m[~m.day.isin(C.SELECTION_DAYS)]
    out = {}
    for per, days in (("train", C.TRAIN_DAYS), ("test", C.TEST_DAYS), ("all", C.TRAIN_DAYS + C.TEST_DAYS)):
        for g, ss in (("thin", u["pairs"]), ("witness", [u["witness"]])) + (tuple((s, [s]) for s in u["pairs"]) if per == "all" else ()):
            d = study[study.day.isin(days) & study.symbol.isin(ss)]
            out[f"{g}|{per}"] = gm(d) | gm_ci(d, days, ss)
    q = study[study.symbol.isin(u["pairs"])]
    out["quality"] = dict(pair_days=int(len(study)), messages=int(study.messages.sum()), crossed=int(study.crossed.sum()),
                          resets_median=float(study.resets.median()), max_gap_s=float(study.max_gap_s.max()),
                          thin_orders_median=float(q.orders.median()), thin_orders_range=[int(q.orders.min()), int(q.orders.max())],
                          thin_market_eur_median=float(q.market_eur.median()))
    (C.OUT / "market.json").write_text(json.dumps(out, indent=1))
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
    print(study.groupby("symbol")[["messages", "resets", "max_gap_s", "crossed", "orders", "market_eur", "spread_ticks", "half_spread_bp", "touch_eur",
                                   "sigma_day_pct"]].median().round(2).to_string())
    print(json.dumps(out, indent=1))
