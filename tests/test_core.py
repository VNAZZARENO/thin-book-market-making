"""Hand-made books with known answers: reconstruction, queue, fills, latency, accounting, GLFT, micro-price."""
import numpy as np
import pandas as pd
import pytest

from analysis.backtest import account
from analysis.book import to_events
from analysis.calibrate import bbo_path, glft_coef, intensity
from analysis.engine import replay

S = 1_000_000
N = 200
SNAP = [(0, 4, 0, 0.0), (0, 0, 98, 10.0), (0, 0, 97, 20.0), (0, 1, 102, 10.0), (0, 1, 103, 20.0)]


def run(events, queue=1, m=1.0, kappa=0.0, lot=5.0, stop=1000, latency=200_000, max_lots=10, throttle=S, cross=True):
    e = np.array(SNAP + events, dtype=float)
    return replay(e[:, 0].astype(np.int64), e[:, 1].astype(np.int8), e[:, 2].astype(np.int64), e[:, 3], N, 10_000,
                  0, stop * S, lot, max_lots, 0, m, kappa, False, np.zeros((3, 10)), np.zeros(2), np.zeros(2), queue, latency,
                  throttle, 600.0 * S, 0.25, True, cross)


def beat(t, s=0):
    """A harmless far update that only moves the clock."""
    return (t * S + s, 0, 50, 1.0 + (t % 7))


def test_reconstruction_never_crossed_and_reset():
    e = np.array(SNAP + [(1 * S, 0, 98, 0.0), (2 * S, 1, 100, 3.0), (3 * S, 4, 0, 0.0), (3 * S, 0, 90, 1.0), (3 * S, 1, 95, 2.0)])
    p, crossed = bbo_path(e[:, 0].astype(np.int64), e[:, 1].astype(np.int8), e[:, 2].astype(np.int64), e[:, 3], N)
    assert crossed == 0
    assert p[:, 1:].tolist() == [[98, 102, 10, 10], [97, 102, 20, 10], [97, 100, 20, 3], [90, 95, 1, 2]]


def test_csv_to_events_order_and_snapshots():
    b = pd.DataFrame(dict(timestamp=[5, 10, 10, 20, 30], local_timestamp=[6, 11, 11, 21, 31],
                          is_snapshot=[False, True, True, False, True], side=["bid", "bid", "ask", "bid", "ask"],
                          price=[1.00, 1.01, 1.03, 1.01, 1.04], amount=[1.0, 2, 3, 0, 4]))
    t = pd.DataFrame(dict(timestamp=[19], side=["sell"], price=[1.01], amount=[2.0]))
    ev = to_events(b, t)
    assert ev["code"].tolist() == [4, 0, 1, 3, 0, 4, 1]          # pre-snapshot row dropped, print before its update
    assert ev["ts"].tolist() == [10, 10, 10, 20, 20, 30, 30]     # 1 us mismatch absorbed
    assert (ev["tick"][1] + ev["base"], ev["dec"]) == (101, 2)


def test_last_in_queue_then_filled_by_prints():
    # joined at 98 behind 10. A first sell of 8 leaves 2 ahead, the next of 5 clears 2 and fills 3.
    ev = [beat(1), (2 * S, 3, 98, 8.0), (2 * S, 0, 98, 2.0), (3 * S, 0, 98, 9.0), (4 * S, 3, 98, 5.0), (4 * S, 0, 98, 4.0)]
    f, *_ = run(ev)
    assert f[:, [1, 2, 3, 4]].tolist() == [[1, 98, 3, 100]]


@pytest.mark.parametrize("queue,filled", [(0, 0.0), (1, 2.0), (2, 4.0)])
def test_cancellation_bounds(queue, filled):
    # 10 ahead, 10 more join behind, 10 of the 20 cancel: ahead = 10 / 5 / 0. Then 7 (base), i.e. 0 / 2 / 5 filled.
    ev = [beat(1), (2 * S, 0, 98, 20.0), (3 * S, 0, 98, 10.0), (4 * S, 3, 98, 7.0), (4 * S, 0, 98, 3.0)]
    f, *_ = run(ev, queue=queue, lot=4.0)
    assert f[:, 3].sum() == filled


def test_print_through_our_price_fills_in_full():
    f, *_ = run([beat(1), (2 * S, 3, 97, 6.0), (2 * S, 0, 98, 0.0), (2 * S, 0, 97, 14.0)])
    assert f[0, [1, 2, 3]].tolist() == [1, 98, 5]


def test_incoming_limit_that_reaches_us_is_a_fill():
    f, *_ = run([beat(1), (2 * S, 0, 98, 0.0), (2 * S, 0, 97, 0.0), (2 * S, 1, 98, 3.0)])
    assert f[0, [1, 2, 3, 6]].tolist() == [1, 98, 3, 1]
    assert len(run([beat(1), (2 * S, 0, 98, 0.0), (2 * S, 0, 97, 0.0), (2 * S, 1, 98, 3.0)], cross=False)[0]) == 0


def test_latency_keeps_the_order_out_until_it_arrives():
    late = [(10_000, 0, 50, 1.0), (100_000, 3, 98, 50.0), beat(1)]
    assert len(run(late)[0]) == 0
    assert len(run(late, latency=50_000)[0]) == 1


def test_stock_limit_removes_the_side():
    ev = [beat(1)]
    for k in range(2, 40, 2):
        ev += [(k * S, 3, 97, 5.0), beat(k + 1)]
    f, *_, s = run(ev, max_lots=2)
    assert s[0] == pytest.approx(10.0) and f[:, 3].sum() == pytest.approx(10.0)


def test_skew_moves_both_quotes_down_when_long():
    ev = [beat(1), (2 * S, 3, 97, 5.0)] + [beat(k) for k in range(3, 9)]
    q = run(ev, kappa=2.0, max_lots=1)[3]
    last = {s: q[q[:, 1] == s][-1, 2] for s in (0, 1)}
    assert np.isnan(last[0])                                       # at the limit the bid is gone
    assert last[1] == 99                                           # capped post-only: centre 96, ask 98 -> best bid + 1


def test_accounting_identity_and_liquidation_walk():
    ev = [beat(1), (2 * S, 3, 97, 5.0), beat(3), (4 * S, 0, 96, 9.0), (4 * S, 0, 98, 2.0), (4 * S, 0, 97, 1.0),
          (5 * S, 1, 101, 4.0), beat(20)]
    f, mt, mv, _, s = run(ev, stop=15, latency=10 * S)             # quotes arrive too late to be filled before the close
    f, mt, mv, _, s = run(ev, stop=15)
    a = account(f, mt, mv, s, base=10_000, unit=1.0, maker_bp=0, taker_bp=0)
    cash = -(f[:, 1] * f[:, 3] * (f[:, 2] + 10_000)).sum() + s[1] + s[2] * 10_000
    assert a["pnl"] == pytest.approx(cash)
    assert a["spread"] + a["adverse"] + a["inventory"] - a["liquidation"] == pytest.approx(a["pnl"])
    assert a["edge"] + a["stale"] == pytest.approx(a["spread"])
    assert s[2] == pytest.approx(s[0])                             # everything is unwound
    assert s[1] == pytest.approx(2 * 98 + 1 * 97 + 2 * 96)         # 5 lots sold through three levels


def test_glft_matches_closed_form_and_limits():
    half, slope = glft_coef(sigma=0.5, A=0.01, k=0.1, c=1.0)
    assert slope == pytest.approx(np.sqrt(0.25 * 0.1 / (2 * 0.1 * 0.01) * 4))
    assert half == pytest.approx(np.log(2) / 0.1 + slope / 2)
    small, _ = glft_coef(sigma=1e-9, A=0.01, k=0.1, c=1e-6)
    assert small == pytest.approx(10.0, rel=1e-3)                  # risk-neutral quote is 1/k


def test_intensity_recovers_known_parameters():
    rng = np.random.default_rng(0)
    A, k = intensity([dict(o_reach=rng.exponential(1 / 0.2, 40_000))])
    assert k == pytest.approx(0.2, rel=0.03)
    assert A == pytest.approx(40_000 / 2 / 86_400, rel=0.05)
