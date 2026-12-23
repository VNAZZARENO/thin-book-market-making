# Thin Book Market Making

<p align="center"><a href="output/clip.mp4"><img src="output/clip.gif" width="640" alt="A day of quoting APE-EUR on Kraken: order book, inventory and result with fixed and skewed quotes"></a></p>

What does a market maker keep of the spread in a market with a few hundred orders a day, once adverse selection and inventory are paid?
And what is inventory skew worth? The answer comes from replaying real order books event by event.

**Verdict: KILL as a stand-alone business.** Skew earns its place as a risk control.

| Held-out 2026, 5 thin pairs, 60 pair-days, no fee | Fixed quotes | Skewed quotes | GLFT |
|---|---|---|---|
| Mean P&L per pair and day | −€14.8 (−50.3 to 6.3) | −€10.4 (−30.7 to 3.7) | −€4.1 (−10.4 to 0.7) |
| Standard deviation of daily P&L | €66.9 | €36.4 | €14.3 |
| Standard deviation vs fixed | | −46% (−65% to −1%) | −79% (−87% to −36%) |
| Mean P&L, level-1 fees | −€41.7 | −€34.7 | −€18.7 |

Brackets are 95% bootstrap intervals over days and pairs. €500 per quote, €5,000 stock limit.

- A quote is set 15.6 bp from the mid. It is worth 8.5 bp at the fill and −9.5 bp one second later (`output/test_results.json`).
- Over 30,605 real orders, informed share times move is 7.6 bp (3.6 to 13.5); the half-spread paid is 8.2 bp (`output/market.json`).
- One pair-day carries 61% of the variance of fixed quotes. Without it, the chosen skew cuts dispersion by 16% and GLFT by 71% (`output/ladder.json`).

## Run

```
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
source .venv/bin/activate
python3 main.py init      # universe rule on late 2024 data
python3 main.py fetch     # order books, about 2.8 GB kept locally
python3 main.py analyze   # tests, 2025 selection, 2026 evaluation, checks
python3 main.py viz       # page, clip, poster
```

## How it works

- `analysis/book.py` rebuilds the L2 book: resets on snapshots, reads the book only at the end of a message. No crossed state in 248 million messages.
- `analysis/engine.py` replays our quotes: back of the queue on arrival, trades then pro-rata cancellations move us forward, 200 ms latency,
  one change a second per side, post-only, real tick size, stock limit, close at 23:55 UTC by walking the book.
- `analysis/calibrate.py` estimates volatility, order-flow intensity and the micro-price table on the three previous available days.
- `analysis/train.py` runs the 35 declared variants on 2025 and picks parameters. `analysis/evaluate.py` judges them on 2026.
- `analysis/extend.py` is exploratory and was added after the test was opened: longer skew ladder, leave-one-day-out.
- `analysis/checks.py` verifies on real days that no future event changes a past fill, that fills never exceed printed volume, and recomputes markouts.

Two fill rules are reported. The rule frozen in the plan also counts a fill when a competing quote reaches our price. Close to the touch it
makes the replay trade 0.8 to 1.6 times the volume the market really printed, so charts use fills on real trades. Both give KILL.

## Limits

Twelve held-out days, first of each month only. Five correlated pairs, chosen among those still listed in December 2026. Our orders have no
impact. Today's fee table is applied to all days. Crypto has no session, no quoting obligation and no stock lending: figures for thinly
traded equities would need their own measurement.

## Sources

Order books and trades: [Tardis.dev](https://tardis.dev), Kraken, free first day of each month. Its terms allow charts and statistics and
forbid redistribution of raw records: `data/` and `db/` stay local. Fees: Kraken Pro schedule, level 1 (0.40% maker, 0.80% taker), read on 22 December 2026.

## Published files

Code, tests, results, clip and poster. Order records and the interactive page drawn from them stay local, as the data provider's terms require; `main.py` rebuilds them.

---

One of fifteen projects on public data. The others: [vincent.nazzareno.fr](https://vincent.nazzareno.fr/en/#numbers).
