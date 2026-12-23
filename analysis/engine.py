"""Event-driven replay of a passive two-sided quote in a real L2 book.

Clock: exchange timestamps. Trades and the book updates they cause share the same timestamp on Kraken, so prints are
placed just before the updates of their group and the removed quantity is split between trades and cancellations.
Event codes: 0 bid level, 1 ask level, 2 buy print, 3 sell print, 4 snapshot start (book reset).
"""
import numpy as np
from numba import njit

BID, ASK, BUY, SELL, RESET = 0, 1, 2, 3, 4
F_T, F_SIDE, F_PX, F_QTY, F_MID, F_INV, F_KIND, F_MIDQ = range(8)   # fill columns; F_MIDQ: mid when the quote was decided


@njit(cache=True)
def replay(ts, code, tick, amt, n_ticks, tick_bp_ref, t_start, t_stop, lot, max_lots,
           mode, m, kappa, use_micro, micro_table, micro_edges, glft, queue, latency, throttle, half_life_us, requote,
           record, cross_fills):
    """mode 0: linear (m, kappa). mode 1: GLFT with glft = (c1_bp, c2_bp) half-spread and slope per lot.

    Prices are integer ticks relative to the file's base tick. tick_bp_ref is the absolute tick index of tick 0.
    Returns fills, mid path, quote path, summary.
    """
    lev = np.zeros((2, n_ticks))
    best = np.array([-1, n_ticks])
    live = np.zeros(2, np.bool_)
    qpx = np.zeros(2, np.int64)
    rem = np.zeros(2)
    ahead = np.zeros(2)
    pend_on = np.zeros(2, np.bool_)
    pend_t = np.zeros(2, np.int64)
    pend_px = np.zeros(2, np.int64)
    pend_sz = np.zeros(2)
    pend_mid = np.zeros(2)
    dec_mid = np.zeros(2)
    last_act = np.full(2, -10**18, np.int64)
    traded = np.zeros(2)                      # printed at our own price in the current group, per resting side
    fills = np.zeros((16384, 8))
    nf = 0
    mids_t = np.zeros(len(ts) // 2 + 16, np.int64)
    mids = np.zeros(len(ts) // 2 + 16)
    nm = 0
    qrec = np.zeros((65536 if record else 1, 4))   # t, side, price (nan = no quote), inventory
    nq = 0
    inv = 0.0
    mid = np.nan
    hs = np.nan
    prev_t = ts[0]
    t_both = t_any = t_obs = t_best = 0.0
    n_orders = 0
    n_cross = n_reset = n_gap = 0
    liq_cash = 0.0
    liq_qty = 0.0
    liquidated = False
    crossed = False
    i, n = 0, len(ts)
    while i < n:
        t = ts[i]
        if t - prev_t > 60_000_000:
            n_gap += 1
        # ---- time-weighted accounting on the state that held since prev_t
        if not np.isnan(mid) and prev_t >= t_start and prev_t < t_stop:
            dt = float(t - prev_t)
            t_obs += dt
            if live[0] and live[1]:
                t_both += dt
            if live[0] or live[1]:
                t_any += dt
            if live[0] and live[1] and qpx[0] >= best[0] and qpx[1] <= best[1]:
                t_best += dt
        if not np.isnan(mid) and not crossed and best[0] >= 0 and best[1] < n_ticks:
            s = 0.5 * (best[1] - best[0])
            w = 1.0 - np.exp(-(t - prev_t) * 0.6931471805599453 / half_life_us)
            hs = s if np.isnan(hs) else hs + w * (s - hs)
        # ---- our pending actions that reached the exchange before this group
        for sd in range(2):
            if pend_on[sd] and pend_t[sd] <= t:
                pend_on[sd] = False
                live[sd] = False
                size = min(pend_sz[sd], max_lots * lot - (inv if sd == 0 else -inv))
                if size > 0.05 * lot and not crossed:
                    p = pend_px[sd]
                    if sd == 0:
                        p = min(p, best[1] - 1)
                    else:
                        p = max(p, best[0] + 1)
                    if 0 <= p < n_ticks:
                        live[sd] = True
                        qpx[sd] = p
                        dec_mid[sd] = pend_mid[sd]
                        rem[sd] = size
                        ahead[sd] = lev[sd, p]
                        n_orders += 1
                if record and nq < len(qrec):
                    qrec[nq, 0] = pend_t[sd]; qrec[nq, 1] = sd
                    qrec[nq, 2] = qpx[sd] if live[sd] else np.nan; qrec[nq, 3] = inv
                    nq += 1
        # ---- closing: cancel everything, walk the real book
        if t >= t_stop and not liquidated and not np.isnan(mid) and not crossed:
            liquidated = True
            live[:] = False
            pend_on[:] = False
            left = abs(inv)
            sgn = 1.0 if inv > 0 else -1.0
            sd = 0 if inv > 0 else 1
            p = best[sd]
            while left > 1e-12 and 0 <= p < n_ticks:
                q = min(left, lev[sd, p])
                if q > 0:
                    liq_cash += sgn * q * p
                    liq_qty += sgn * q
                    left -= q
                p += -1 if sd == 0 else 1
            break
        traded[0] = traded[1] = 0.0
        # ---- one group = one exchange timestamp
        while i < n and ts[i] == t:
            c, p, a = code[i], tick[i], amt[i]
            i += 1
            if c == RESET:
                lev[:] = 0.0
                best[0], best[1] = -1, n_ticks
                n_reset += 1
                continue
            if c >= BUY:
                sd = 1 if c == BUY else 0      # resting side being hit
                if live[sd]:
                    through = p > qpx[sd] if sd == 1 else p < qpx[sd]
                    got = 0.0
                    if through:
                        got = min(rem[sd], a)
                        ahead[sd] = 0.0
                    elif p == qpx[sd]:
                        traded[sd] += a
                        use = min(ahead[sd], a)
                        ahead[sd] -= use
                        got = min(rem[sd], a - use)
                    if got > 0:
                        if nf < len(fills):
                            fills[nf, 0] = t; fills[nf, 1] = 1 - 2 * sd; fills[nf, 2] = qpx[sd]
                            fills[nf, 3] = got; fills[nf, 4] = mid; fills[nf, 5] = inv; fills[nf, 6] = 0; fills[nf, 7] = dec_mid[sd]
                            nf += 1
                        inv += (1 - 2 * sd) * got
                        rem[sd] -= got
                        if rem[sd] <= 1e-9 * lot:
                            live[sd] = False
                            if record and nq < len(qrec):
                                qrec[nq, 0] = t; qrec[nq, 1] = sd; qrec[nq, 2] = np.nan; qrec[nq, 3] = inv
                                nq += 1
                continue
            sd = c
            if p < 0 or p >= n_ticks:
                continue
            old = lev[sd, p]
            lev[sd, p] = a
            if live[sd] and p == qpx[sd] and a < old:
                drop = old - a
                explained = min(drop, traded[sd])
                traded[sd] -= explained
                cancel = drop - explained
                if cancel > 0:
                    if queue == 1:
                        base = old - explained
                        ahead[sd] -= cancel * min(1.0, ahead[sd] / base) if base > 0 else 0.0
                    elif queue == 2:
                        ahead[sd] -= cancel
                ahead[sd] = max(0.0, min(ahead[sd], a))
            if sd == 0:
                if a > 0 and p > best[0]:
                    best[0] = p
                elif a == 0 and p == best[0]:
                    while best[0] >= 0 and lev[0, best[0]] <= 0:
                        best[0] -= 1
            else:
                if a > 0 and p < best[1]:
                    best[1] = p
                elif a == 0 and p == best[1]:
                    while best[1] < n_ticks and lev[1, best[1]] <= 0:
                        best[1] += 1
        # ---- end of message: the book is readable
        prev_t = t
        if best[0] < 0 or best[1] >= n_ticks:
            continue
        crossed = best[0] >= best[1]
        if crossed:
            n_cross += 1
            continue
        new_mid = 0.5 * (best[0] + best[1])
        # an incoming limit order that reaches our price trades with us (standard replay convention, switchable)
        for sd in range(2):
            if cross_fills and live[sd] and ((sd == 0 and best[1] <= qpx[0]) or (sd == 1 and best[0] >= qpx[1])):
                got = min(rem[sd], lev[1 - sd, best[1 - sd]])
                if nf < len(fills):
                    fills[nf, 0] = t; fills[nf, 1] = 1 - 2 * sd; fills[nf, 2] = qpx[sd]
                    fills[nf, 3] = got; fills[nf, 4] = mid; fills[nf, 5] = inv; fills[nf, 6] = 1; fills[nf, 7] = dec_mid[sd]
                    nf += 1
                inv += (1 - 2 * sd) * got
                live[sd] = False
                if record and nq < len(qrec):
                    qrec[nq, 0] = t; qrec[nq, 1] = sd; qrec[nq, 2] = np.nan; qrec[nq, 3] = inv
                    nq += 1
        if new_mid != mid:
            mid = new_mid
            if nm < len(mids):
                mids_t[nm] = t; mids[nm] = mid
                nm += 1
        # ---- decision
        if t < t_start or t >= t_stop or np.isnan(hs):
            continue
        abs_mid = mid + tick_bp_ref
        fair = mid
        if use_micro:
            sp = (best[1] - best[0]) / abs_mid * 1e4
            b0, a0 = lev[0, best[0]], lev[1, best[1]]
            r = 0 if sp < micro_edges[0] else (1 if sp < micro_edges[1] else 2)
            z = min(9, int(10 * b0 / (b0 + a0)))
            fair = mid + micro_table[r, z] * 1e-4 * abs_mid
        q = inv / lot
        if mode == 0:
            centre = fair - kappa * hs * q / max_lots
            half = m * hs
        else:
            centre = fair - glft[1] * q * 1e-4 * abs_mid
            half = glft[0] * 1e-4 * abs_mid
        tgt0 = int(np.floor(centre - half + 1e-9))
        tgt1 = int(np.ceil(centre + half - 1e-9))
        thr = max(0.5, requote * hs)
        for sd in range(2):
            if pend_on[sd] or t - last_act[sd] < throttle:
                continue
            tgt = min(tgt0, best[1] - 1) if sd == 0 else max(tgt1, best[0] + 1)
            room = max_lots * lot - (inv if sd == 0 else -inv)
            want = min(lot, room)
            if want <= 0.05 * lot:
                if live[sd]:
                    want = 0.0
                else:
                    continue
            elif live[sd] and abs(tgt - qpx[sd]) <= thr:
                continue
            pend_on[sd] = True
            pend_t[sd] = t + latency
            pend_px[sd] = tgt
            pend_mid[sd] = mid
            pend_sz[sd] = want
            last_act[sd] = t
    summary = np.array([inv, liq_cash, liq_qty, t_both, t_any, t_obs, t_best, n_orders, n_cross, n_reset, n_gap, mid, hs])
    return fills[:nf], mids_t[:nm], mids[:nm], qrec[:nq], summary
