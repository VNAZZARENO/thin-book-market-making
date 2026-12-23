"""Market statistics per pair-day and trailing calibration: sigma, A, k (GLFT) and Stoikov micro-price table."""
import numpy as np
from numba import njit

import config as C
from analysis import book as B
from analysis.engine import RESET

H_US = 300 * 1_000_000                                   # impact horizon: 5 minutes


@njit(cache=True)
def bbo_path(ts, code, tick, amt, n_ticks):
    """Best bid and ask with sizes, sampled at the end of each message when anything at the touch changed."""
    lev = np.zeros((2, n_ticks))
    b, a = -1, n_ticks
    out = np.zeros((len(ts) // 2 + 16, 5))
    n = crossed = 0
    pb, pa, qb, qa = -1, -1, 0.0, 0.0
    i, N = 0, len(ts)
    while i < N:
        t = ts[i]
        while i < N and ts[i] == t:
            c, p, x = code[i], tick[i], amt[i]
            i += 1
            if c == 4:
                lev[:] = 0.0
                b, a = -1, n_ticks
            elif c < 2:
                lev[c, p] = x
                if c == 0:
                    if x > 0 and p > b:
                        b = p
                    while b >= 0 and lev[0, b] <= 0:
                        b -= 1
                else:
                    if x > 0 and p < a:
                        a = p
                    while a < n_ticks and lev[1, a] <= 0:
                        a += 1
        if b < 0 or a >= n_ticks:
            continue
        if b >= a:
            crossed += 1
            continue
        if b != pb or a != pa or lev[0, b] != qb or lev[1, a] != qa:
            pb, pa, qb, qa = b, a, lev[0, b], lev[1, a]
            if n < len(out):
                out[n, 0] = t; out[n, 1] = b; out[n, 2] = a; out[n, 3] = qb; out[n, 4] = qa
                n += 1
    return out[:n], crossed


def asof(t, v, q):
    """Last value known at or before q (nan before the first)."""
    i = np.searchsorted(t, q, side="right") - 1
    return np.where(i >= 0, v[np.maximum(i, 0)], np.nan)


def day_stats(symbol, day):
    f = C.DB / f"mkt_{symbol}_{day}.npz"
    if f.exists():
        return dict(np.load(f))
    ev = B.load(symbol, day)
    path, crossed = bbo_path(ev["ts"], ev["code"], ev["tick"], ev["amt"], ev["n_ticks"])
    t = path[:, 0].astype(np.int64)
    bid, ask = path[:, 1] + ev["base"], path[:, 2] + ev["base"]
    mid = 0.5 * (bid + ask)
    day0 = int(np.datetime64(day, "us").astype(np.int64))
    grid = day0 + np.arange(0, 86_401, 60) * 1_000_000
    m1 = asof(t, mid, grid)
    # marketable orders: prints sharing a timestamp and a side
    pr = np.flatnonzero((ev["code"] == 2) | (ev["code"] == 3))
    pt, pc, pp, pa = ev["ts"][pr], ev["code"][pr], ev["tick"][pr] + ev["base"], ev["amt"][pr]
    key = np.r_[True, (np.diff(pt) != 0) | (np.diff(pc) != 0)] if len(pr) else np.zeros(0, bool)
    gid = np.cumsum(key) - 1
    ot, oc = pt[key], pc[key]
    q = np.bincount(gid, pa)
    vwap = np.bincount(gid, pa * pp) / q
    sgn = np.where(oc == 2, 1.0, -1.0)
    worst = np.array([pp[gid == g].max() if sgn[g] > 0 else pp[gid == g].min() for g in range(len(ot))])
    pre = asof(t, mid, ot - 1)
    fut = np.stack([asof(t, mid, ot + h * 1_000_000) for h in C.MARKOUTS_S], axis=1) if len(ot) else np.zeros((0, 4))
    ok = ~np.isnan(pre)
    unit = 10.0 ** -ev["dec"]
    out = dict(
        t=t, bid=bid, ask=ask, bq=path[:, 3], aq=path[:, 4], unit=unit, crossed=crossed,
        n_msg=len(np.unique(ev["ts"])), n_reset=int((ev["code"] == RESET).sum()),
        max_gap_s=np.diff(ev["ts"]).max() / 1e6, m1=m1,
        o_t=ot[ok], o_sgn=sgn[ok], o_eur=(q * vwap * unit)[ok],
        o_reach=(1e4 * sgn * (worst - pre) / pre)[ok], o_eff=(1e4 * sgn * (vwap - pre) / pre)[ok],
        o_imp=(1e4 * (sgn[:, None] * (fut - pre[:, None])) / pre[:, None])[ok],
        o_late=(ot + H_US > day0 + 86_400_000_000)[ok])
    np.savez_compressed(f, **out)
    return out


def tw_median(t, v, end=None):
    dt = np.diff(np.r_[t, end if end is not None else t[-1]]).astype(float)
    o = np.argsort(v)
    return v[o][np.searchsorted(np.cumsum(dt[o]), dt.sum() / 2)]


def micro_table(days):
    """Stoikov (2018): G* = sum_i B^i G1 on 3 spread x 10 imbalance states, symmetrised, in bp of mid."""
    sp = [1e4 * (d["ask"] - d["bid"]) / (0.5 * (d["ask"] + d["bid"])) for d in days]
    edges = np.quantile(np.concatenate(sp), [1 / 3, 2 / 3])
    num, cnt, trans = np.zeros(30), np.zeros(30), np.zeros((30, 30))
    for d, s in zip(days, sp):
        mid = 0.5 * (d["bid"] + d["ask"])
        r = np.digitize(s, edges)
        z = np.minimum(9, (10 * d["bq"] / (d["bq"] + d["aq"])).astype(int))
        nxt = np.r_[np.flatnonzero(np.diff(mid)) + 1, len(mid)]
        j = nxt[np.searchsorted(nxt, np.arange(len(mid)), side="right")[:-1]] if len(mid) > 1 else np.array([], int)
        i = np.arange(len(j))
        good = j < len(mid)
        i, j = i[good], j[good]
        dm = 1e4 * (mid[j] - mid[i]) / mid[i]
        for flip in (False, True):
            x = r[i] * 10 + (9 - z[i] if flip else z[i])
            y = r[j] * 10 + (9 - z[j] if flip else z[j])
            np.add.at(num, x, -dm if flip else dm)
            np.add.at(cnt, x, 1)
            np.add.at(trans, (x, y), 1)
    w = np.maximum(cnt, 1)
    g1, Bm = num / w, trans / w[:, None]
    g, cur = g1.copy(), g1.copy()
    for _ in range(500):
        cur = Bm @ cur
        g += cur
        if np.abs(cur).max() < 1e-6:
            break
    return g.reshape(3, 10), edges


def intensity(days):
    """lambda(delta) = A exp(-k delta): rate per second at which a marketable order reaches delta bp from the mid, one side."""
    reach = np.concatenate([d["o_reach"] for d in days])
    reach = reach[reach > 0]
    grid = np.quantile(reach, np.linspace(0.1, 0.9, 17))
    lam = np.array([(reach >= g).sum() for g in grid]) / (2 * 86_400.0 * len(days))
    slope, icpt = np.polyfit(grid, np.log(lam), 1)
    return np.exp(icpt), max(-slope, 1e-4)


def glft_coef(sigma, A, k, c):
    """Asymptotic quotes of Gueant-Lehalle-Fernandez-Tapia with xi = gamma = c k and Delta = 1 lot.

    Returns (half-spread at zero stock, shift of the centre per lot), in bp.
    """
    gamma = c * k
    c0 = np.log(1 + gamma / k) / gamma
    slope = np.sqrt(sigma**2 * gamma / (2 * k * A) * (1 + gamma / k) ** (k / gamma + 1))
    return c0 + 0.5 * slope, slope


def trailing(symbol, day):
    """Everything estimated on the three previous available days only."""
    i = C.ALL_DAYS.index(day)
    days = [day_stats(symbol, d) for d in C.ALL_DAYS[i - 3:i]]
    r = np.concatenate([1e4 * np.diff(np.log(d["m1"])) for d in days])
    sigma = np.sqrt(np.nanmean(r**2) / 60.0)
    A, k = intensity(days)
    g, edges = micro_table(days)
    return dict(sigma=sigma, A=A, k=k, micro=g, edges=edges)
