"""Compact, aggregated scenes for the page: one featured day at 10 s, every held-out pair-day at 1 min."""
import base64
import io
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from numba import njit
from PIL import Image

import config as C
from analysis import book as B
from analysis.backtest import account, simulate
from analysis.calibrate import asof, day_stats, trailing

US = 1_000_000
KS = (0.0, 1.0, 2.0, 4.0, 8.0)
FEATURE = dict(symbol="APE-EUR", day="2026-05-01", t0=8 * 3600, t1=24 * 3600, step=60)
REL_BP, REL_BIN = 120, 4                                    # second view: distance from the mid


@njit(cache=True)
def heat(ts, code, tick, amt, n_ticks, t0, sub, nsub, per, lo, tpr, nrow, mid, base, relbp, relbin):
    """Mean resting quantity per price row and time column, from regular samples of the rebuilt book.

    Second output: the same money binned by distance from the mid, each level split between its two nearest bins.
    """
    lev = np.zeros((2, n_ticks))
    out = np.zeros((nsub // per, nrow))
    nb = 2 * relbp // relbin
    rel = np.zeros((nsub // per, nb))
    i, n = 0, len(ts)
    for s in range(nsub):
        t = t0 + s * sub
        while i < n and ts[i] <= t:
            c = code[i]
            if c == 4:
                lev[:] = 0.0
            elif c < 2:
                lev[c, tick[i]] = amt[i]
            i += 1
        col = s // per
        if col >= len(out):
            break
        for r in range(nrow):
            a = lo + r * tpr
            for p in range(max(a, 0), min(a + tpr, n_ticks)):
                out[col, r] += (lev[0, p] + lev[1, p]) / per
        m = mid[s]
        for p in range(max(0, int(m * (1 - relbp * 1e-4)) - base), min(n_ticks, int(m * (1 + relbp * 1e-4)) - base + 2)):
            q = lev[0, p] + lev[1, p]
            if q > 0:
                z = ((p + base) / m - 1) * 1e4 / relbin + 0.5 * nb - 0.5
                j = int(np.floor(z))
                f = z - j
                if 0 <= j < nb:
                    rel[col, j] += q * (p + base) * (1 - f) / per
                if 0 <= j + 1 < nb:
                    rel[col, j + 1] += q * (p + base) * f / per
    return out, rel


def webp(a):
    b = io.BytesIO()
    Image.fromarray(a).save(b, "WEBP", quality=72, method=6)
    return base64.b64encode(b.getvalue()).decode()


def scene(symbol, day, m, ks, lot, t0=0, t1=86_400, step=60, max_rows=280, pad_bp=120):
    ev, cal, mk = B.load(symbol, day), trailing(symbol, day), day_stats(symbol, day)
    unit, base = 10.0 ** -ev["dec"], ev["base"]
    d0 = int(np.datetime64(day, "us").astype(np.int64))
    n = (t1 - t0) // step
    ends = d0 + (t0 + step * np.arange(1, n + 1)) * US
    mids = 0.5 * (mk["bid"] + mk["ask"])
    mid = asof(mk["t"], mids, ends)
    mid = np.where(np.isnan(mid), mids[0], mid)
    inside = (mk["t"] >= d0 + t0 * US) & (mk["t"] <= d0 + t1 * US)
    lo_t = np.quantile(mids[inside], 0.0005) * (1 - pad_bp * 1e-4)
    hi_t = np.quantile(mids[inside], 0.9995) * (1 + pad_bp * 1e-4)
    tpr = int(max(1, np.ceil((hi_t - lo_t) / max_rows)))
    lo = int(np.floor(lo_t))
    nrow = int(np.ceil((hi_t - lo) / tpr))
    per = max(1, step // 10)
    sub = step // per
    sm = asof(mk["t"], mids, d0 + (t0 + sub * np.arange(1, n * per + 1)) * US)
    h, rel = heat(ev["ts"], ev["code"], ev["tick"], ev["amt"], ev["n_ticks"], d0 + (t0 + sub) * US, sub * US, n * per, per, lo - base, tpr, nrow,
                  np.where(np.isnan(sm), mids[0], sm), base, REL_BP, REL_BIN)
    eur = h * (lo + tpr * (np.arange(nrow) + 0.5)) * unit
    top = np.quantile(eur[eur > 0], 0.997)
    u = np.clip(np.log(np.maximum(eur, 1e-9) / 30) / np.log(top / 30), 0, 1)
    img = np.round(255 * u[:, ::-1].T).astype(np.uint8)       # highest price on the first row
    rel = rel * unit
    v = np.clip(np.log(np.maximum(rel, 1e-9) / 20) / np.log(np.quantile(rel[rel > 0], 0.997) / 20), 0, 1)
    img2 = np.round(255 * v[:, ::-1].T).astype(np.uint8)
    r0 = lambda x: [int(v) for v in np.round(x)]
    # market prints, aggregated per column and side
    col = ((mk["o_t"] - d0) / US - t0) // step
    o_px = np.array(asof(mk["t"], mids, mk["o_t"] - 1)) * (1 + 1e-4 * mk["o_sgn"] * mk["o_eff"])
    prints = []
    for sd in (1, -1):
        w = (mk["o_sgn"] == sd) & (col >= 0) & (col < n)
        for c in np.unique(col[w]):
            q = w & (col == c)
            e = mk["o_eur"][q].sum()
            prints.append([int(c), sd, round(float((o_px[q] * mk["o_eur"][q]).sum() / e), 1), int(round(e))])
    out = dict(symbol=symbol, day=day, t0=t0, step=step, n=int(n), lo=lo, tpr=tpr, rows=nrow, unit=unit, dec=ev["dec"], top_eur=float(top), img=webp(img), img2=webp(img2), rel=REL_BP,
               mid=[round(float(x) * 2) for x in mid], prints=prints, runs={})
    for k in ks:
        sim = simulate(ev, cal, dict(name="", fair="mid", m=m, k=k, c=None), day, lot, record=True, cross=False)
        f, q = sim["fills"], sim["q"]
        a = account(f, sim["mt"], sim["mv"], sim["s"], base, unit, 0.0, 0.0)
        stop = d0 + C.STOP_S * US
        sgn, qty, px = f[:, 1], f[:, 3], f[:, 2] + base
        inv = np.nan_to_num(asof(f[:, 0], np.cumsum(sgn * qty), ends)) if len(f) else np.zeros(n)
        cash = np.nan_to_num(asof(f[:, 0], np.cumsum(-sgn * qty * px * unit), ends)) if len(f) else np.zeros(n)
        pnl = np.where(ends < stop, cash + inv * mid * unit, a["pnl"])
        inv_eur = np.where(ends < stop, inv / sim["lot"] * lot, 0.0)
        qs = []
        for sd in (0, 1):
            w = q[:, 1] == sd
            v = asof(q[w, 0], q[w, 2], ends) if w.any() else np.full(n, np.nan)
            v = np.where(ends < stop, v, np.nan)
            qs.append([None if np.isnan(x) else int(x + base) for x in v])
        out["runs"][str(k)] = dict(
            bid=qs[0], ask=qs[1], inv=r0(inv_eur), pnl=[round(float(x), 1) for x in pnl],
            fills=[[round((t - d0) / US - t0), int(s), int(p), int(round(e))] for t, s, p, e in zip(f[:, 0], sgn, px, qty / sim["lot"] * lot)
                   if t0 <= (t - d0) / US < t1],
            parts={c: round(a[c], 1) for c in ("edge", "stale", "adverse", "inventory", "liquidation", "pnl", "traded")})
    return out


def _job(a):
    return scene(*a[0], **a[1])


if __name__ == "__main__":
    u, ch = json.loads((C.OUT / "universe.json").read_text()), json.loads((C.OUT / "choice.json").read_text())["prints"]
    lot = u["lot_eur"]
    f = dict(FEATURE)
    s, d = f.pop("symbol"), f.pop("day")
    jobs = [((s, d, ch["m"], (0.0, ch["k"]), lot), f | dict(max_rows=400, pad_bp=160))]
    jobs += [((p, day, ch["m"], KS, lot), {}) for p in u["pairs"] for day in C.TEST_DAYS]
    with ProcessPoolExecutor(3) as p:
        r = list(p.map(_job, jobs))
    (C.DB / "scenes.json").write_text(json.dumps(dict(feature=r[0], days=r[1:], ks=KS, m=ch["m"], k=ch["k"], lot=lot, limit=lot * C.MAX_LOTS), separators=(",", ":")))
    print("feature", len(r[0]["img"]), "cols", r[0]["n"], "rows", r[0]["rows"], "total MB", (C.DB / "scenes.json").stat().st_size / 1e6)
    print("img kB", np.mean([len(x["img"]) for x in r[1:]]) / 1e3, "rows", sorted({x["rows"] for x in r[1:]})[:3])
