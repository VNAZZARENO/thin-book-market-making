"""Runs the declared variants on every pair-day and turns fills into a decomposed P&L."""
import numpy as np
import pandas as pd

import config as C
from analysis import book as B
from analysis.calibrate import asof, trailing
from analysis.engine import replay


def account(fills, mids_t, mids, summary, base, unit, maker_bp, taker_bp):
    """All amounts in quote currency. Identity: pnl = spread + adverse + inventory - liquidation - fees,
    and spread = edge (when quoted) + stale (mid move between the decision and the fill)."""
    inv, liq_cash, liq_qty = summary[:3]
    side, px, qty, pre = fills[:, 1], fills[:, 2] + base, fills[:, 3], fills[:, 4] + base
    t = fills[:, 0].astype(np.int64)
    end_mid = summary[11] + base
    m = mids + base
    traded = (qty * px).sum() * unit
    cash = -(side * qty * px).sum() + liq_cash + liq_qty * base
    spread = (side * qty * (pre - px)).sum()
    edge = (side * qty * (fills[:, 7] + base - px)).sum()                    # intended when the quote was decided
    marks = {}
    for h in C.MARKOUTS_S:
        fut = asof(mids_t, m, t + h * 1_000_000) if len(t) else np.zeros(0)
        marks[h] = side * qty * (fut - px)
    adverse = marks[300].sum() - spread
    revalued = (side * qty * (end_mid - pre)).sum()
    liquidation = liq_qty * end_mid - (liq_cash + liq_qty * base)
    fees = maker_bp * 1e-4 * traded + taker_bp * 1e-4 * abs(liq_cash + liq_qty * base) * unit
    r = dict(pnl=cash * unit - fees, edge=edge * unit, stale=(spread - edge) * unit, spread=spread * unit, adverse=adverse * unit, inventory=(revalued - adverse) * unit,
             liquidation=liquidation * unit, fees=fees, traded=traded, liq_notional=abs(liq_cash + liq_qty * base) * unit,
             n_fills=len(t))
    for h in C.MARKOUTS_S:
        r[f"mo_{h}"] = marks[h].sum() * unit
    return r


def half_life(fills, t0, t1):
    """Half-life in minutes from the one-minute autocorrelation of the stock."""
    if len(fills) < 5:
        return np.nan
    q = np.cumsum(fills[:, 1] * fills[:, 3])
    g = asof(fills[:, 0], q, np.arange(t0, t1, 60_000_000))
    g = np.nan_to_num(g)
    g = g - 0.0
    if (g**2).sum() == 0:
        return np.nan
    rho = (g[1:] * g[:-1]).sum() / (g[:-1] ** 2).sum()
    return -np.log(2) / np.log(rho) if 0 < rho < 1 else np.nan


def variants():
    v = [dict(name=f"{f}_m{m}_k{k}", fair=f, m=m, k=k, c=None) for f in C.FAIR for m in C.M_GRID for k in C.K_GRID]
    v += [dict(name=f"mid_m{m}_k{k}", fair="mid", m=m, k=k, c=None) for m in C.M_WIDE for k in C.K_GRID]
    return v + [dict(name=f"glft_c{c}", fair="mid", m=None, k=None, c=c) for c in C.C_GRID]


def simulate(ev, cal, v, day, lot_eur, queue="base", latency=C.LATENCY_US, record=False, cross=True):
    from analysis.calibrate import glft_coef
    day0 = int(np.datetime64(day, "us").astype(np.int64))
    unit = 10.0 ** -ev["dec"]
    first = np.median(ev["tick"][(ev["code"] < 2)][:4000]) + ev["base"]       # opening price level, for the lot size only
    lot = lot_eur / (first * unit)
    g = np.array(glft_coef(cal["sigma"], cal["A"], cal["k"], v["c"])) if v["c"] else np.zeros(2)
    fills, mt, mv, q, s = replay(
        ev["ts"], ev["code"], ev["tick"], ev["amt"], ev["n_ticks"], float(ev["base"]),
        day0 + C.START_S * 1_000_000, day0 + C.STOP_S * 1_000_000, lot, C.MAX_LOTS, 1 if v["c"] else 0,
        v["m"] or 0.0, v["k"] or 0.0, v["fair"] == "micro", cal["micro"], cal["edges"], g, C.QUEUE[queue], latency,
        C.THROTTLE_US, C.HALF_LIFE_S * 1e6, C.REQUOTE_FRACTION, record, cross)
    return dict(fills=fills, mt=mt, mv=mv, q=q, s=s, lot=lot, unit=unit, base=ev["base"], day0=day0)


def row(sim, symbol, day, v, queue, latency, cross, lot_eur):
    s = sim["s"]
    r = dict(symbol=symbol, day=day, variant=v["name"], queue=queue, latency_ms=latency / 1000, cross=cross)
    r |= account(sim["fills"], sim["mt"], sim["mv"], s, sim["base"], sim["unit"], 0.0, 0.0)
    f = sim["fills"]
    q = np.cumsum(f[:, 1] * f[:, 3]) if len(f) else np.zeros(1)
    r |= dict(fee_maker=r["traded"] * C.MAKER_FEE_BP * 1e-4, fee_taker=r["liq_notional"] * C.TAKER_FEE_BP * 1e-4,
              n_orders=s[7], both=s[3] / s[5], any=s[4] / s[5], at_best=s[6] / s[5], crossed=s[8], resets=s[9], gaps=s[10],
              peak_eur=np.abs(q).max() / sim["lot"] * lot_eur, end_eur=abs(s[0]) / sim["lot"] * lot_eur,
              cross_fills=int(f[:, 6].sum()) if len(f) else 0,
              half_life_min=half_life(f, sim["day0"] + C.START_S * 1_000_000, sim["day0"] + C.STOP_S * 1_000_000))
    return r


def run_day(job):
    symbol, day, names, scenarios, lot_eur = job
    ev, cal = B.load(symbol, day), trailing(symbol, day)
    out = []
    for v in variants():
        if v["name"] in names:
            for queue, lat, cross in scenarios:
                sim = simulate(ev, cal, v, day, lot_eur, queue, lat, cross=cross)
                out.append(row(sim, symbol, day, v, queue, lat, cross, lot_eur))
    cal_row = dict(symbol=symbol, day=day, sigma=cal["sigma"], A=cal["A"], k=cal["k"], micro_max=np.abs(cal["micro"]).max())
    return out, cal_row


def run(symbols, days, names, scenarios, lot_eur, procs=3):
    from concurrent.futures import ProcessPoolExecutor
    jobs = [(s, d, names, scenarios, lot_eur) for d in days for s in symbols]
    with ProcessPoolExecutor(procs) as p:
        res = list(p.map(run_day, jobs))
    return pd.DataFrame([r for o, _ in res for r in o]), pd.DataFrame([c for _, c in res])
