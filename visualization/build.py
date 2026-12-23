"""Assembles visualization/index.html from the output files. Every number on the page is read from them."""
import base64
import gzip
import json

import pandas as pd

import config as C

M = "\u2212"


def n(v, d=1):
    return (M if round(v, d) < 0 else "") + f"{abs(v):,.{d}f}"


def e(v, d=0):
    return (M if round(v, d) < 0 else "") + f"€{abs(v):,.{d}f}"


def rng(ci, f=n, d=1):
    return f"{f(ci[0], d)} to {f(ci[1], d)}"


def main():
    J = lambda f: json.loads((C.OUT / f).read_text())
    u, ch, res, mk, lad = J("universe.json"), J("choice.json")["prints"], J("test_results.json"), J("market.json"), J("ladder.json")
    chb = J("choice.json")["book"]
    sc = json.loads((C.DB / "scenes.json").read_text())
    B, Bb = res["thin|prints|base|200ms"], res["thin|book|base|200ms"]
    fx, sk, gl = (B["strategies"][ch[q]] for q in ("symmetric", "skew", "glft"))
    vs, vg = B["versus_symmetric"][ch["skew"]], B["versus_symmetric"][ch["glft"]]
    fb, sb, gb = (Bb["strategies"][chb[q]] for q in ("symmetric", "skew", "glft"))
    vsb, vgb = Bb["versus_symmetric"][chb["skew"]], Bb["versus_symmetric"][chb["glft"]]
    rob, robg = lad["test"]["robustness"][f"k{ch['k']}"], lad["test"]["robustness"][ch["glft"]]
    k16 = lad["test"]["versus_symmetric"]["k16.0"]
    gm, wit, q = mk["thin|all"], mk["witness|all"], mk["quality"]
    m1 = B["strategies"]["mid_m1.0_k0.0"], B["strategies"]["mid_m1.0_k2.0"], B["versus_symmetric"]["mid_m1.0_k2.0"]
    cr = res["criteria"]
    ft = {k: r for k, r in sc["feature"]["runs"].items()}
    A, S = ft["0.0"], ft[str(ch["k"])]
    f0, mid = sc["feature"], sc["feature"]["mid"]
    early = [x for x in A["fills"] if x[0] + f0["t0"] < 14.5 * 3600]
    assert all(x[1] < 0 for x in early)
    sells, jump = len(early), 100 * max(mid[i + 60] / mid[i] - 1 for i in range(len(mid) - 60))
    peak = lambda r: max(r["inv"], key=abs)
    runs = pd.read_csv(C.OUT / "test_runs.csv")
    r0 = runs[(runs.rule == "prints") & (runs.queue == "base") & (runs.latency_ms == 200) & runs.symbol.isin(u["pairs"])]
    worst = r0[r0.variant == ch["symmetric"]].sort_values("pnl").iloc[0]
    assert (worst.symbol, worst.day) == (sc["feature"]["symbol"], sc["feature"]["day"]), "featured day must be the worst held-out day"
    sens = []
    for rule, nm in (("prints", "Fills on real trades only"), ("book", "Stricter rule: a competing quote that reaches our price is a fill too")):
        c = {"prints": ch, "book": chb}[rule]
        sens.append(f'<tr><th colspan="3" style="padding-top:18px">{nm}</th></tr>')
        for key, lab in (("base|200ms", "Base case"), ("pessimistic|200ms", "Cancellations all behind us"), ("optimistic|200ms", "Cancellations all ahead of us"),
                         ("base|50ms", "Latency 50 ms"), ("base|1000ms", "Latency 1 s")):
            d = res[f"thin|{rule}|{key}"]
            s, v = d["strategies"][c["skew"]], d["versus_symmetric"][c["skew"]]
            sens.append(f'<tr><td>{lab}</td><td class="n">{e(s["pnl"], 1)}<i>{rng(s["pnl_ci"], e)}</i></td>'
                        f'<td class="n">{n(100 * (v["std_ratio"] - 1), 0)}%<i>{n(100 * (v["std_ratio_ci"][0] - 1), 0)}% to {n(100 * (v["std_ratio_ci"][1] - 1), 0)}%</i></td></tr>')
    cut = lambda v: f'{n(100 * (v["std_ratio"] - 1), 0)}%<i>{n(100 * (v["std_ratio_ci"][0] - 1), 0)}% to {n(100 * (v["std_ratio_ci"][1] - 1), 0)}%</i>'

    def line(name, s, v):
        return (f'<tr><td>{name}</td><td class="n">{e(s["pnl"], 1)}<i>{rng(s["pnl_ci"], e)}</i></td><td class="n">{e(s["std"], 1)}</td><td class="n">{cut(v) if v else ""}</td>'
                f'<td class="n">{e(s["net_tier1"], 1)}<i>{rng(s["net_tier1_ci"], e)}</i></td><td class="n">{s["n_fills"]:.0f}</td><td class="n">{s["half_life_min"]:.0f} min</td><td class="n">{100 * s["both"]:.1f}%</td></tr>')
    head = ('<thead><tr><th>Strategy</th><th class="n">Mean P&amp;L<br>no fee</th><th class="n">Std dev</th><th class="n">Std dev<br>vs fixed</th><th class="n">Mean P&amp;L<br>level-1 fees</th>'
            '<th class="n">Fills</th><th class="n">Stock<br>half-life</th><th class="n">Two-sided<br>presence</th></tr></thead>')
    ok = lambda b: "pass" if b else "fail"
    k1, k2, k3 = cr["prints"]["K1_skew"], cr["prints"]["K2_no_fee"], cr["prints"]["K3_tier1"]
    kb = cr["book"]
    top = f"""<h1>What is left of the spread in a thin order book</h1>
<p class="lede">Five euro pairs on Kraken with about {q['thin_orders_median']:.0f} orders a day each, real order books replayed event by event. A quote set {sk['edge_bp']:.0f} bp from the mid is worth <b>{n(sk['mo_1_bp'])} bp one second after it fills</b>. Skewing quotes against inventory cut the daily swings by <b>{100 * (1 - vs['std_ratio']):.0f}%</b> on held-out days. Before fees, the book still lost {e(abs(sk['pnl']))} a day per pair, with a 95% interval of {rng(sk['pnl_ci'], e, 0)}.</p>
<div class="stage">
 <div class="panel" id="slot"><div class="ctl"><button class="play" id="play" aria-label="Play"></button><input type="range" id="time" min="0" max="2000" value="0" aria-label="Time"></div></div>
 <div class="side">
  <div><h2>The worst day of the sample</h2><p class="sub">1 May 2026, APE-EUR. From 08:00 to 14:30 every fill of the fixed quotes is a sale ({sells} in a row). The price then gains {jump:.0f}% in an hour and the short position reaches its {e(sc['limit'])} limit. The skewed quotes had bought back on the way.</p>
  <table><thead><tr><th></th><th class="n">Fixed</th><th class="n">Skewed</th></tr></thead><tbody>
  <tr><td>Largest stock</td><td class="n">{e(peak(A))}</td><td class="n">{e(peak(S))}</td></tr><tr class="tot"><td>P&amp;L of the day</td><td class="n">{e(A['parts']['pnl'])}</td><td class="n">{e(S['parts']['pnl'])}</td></tr></tbody></table></div>
  <div><h2>The average of {res['n_pair_days']} pair-days</h2><p class="sub">January to December 2026, parameters chosen on 2025. {e(sc['lot'])} per quote, {e(sc['limit'])} stock limit, no fee.</p>
  <table><thead><tr><th></th><th class="n">Fixed</th><th class="n">Skewed</th></tr></thead><tbody>
  <tr><td>Mean P&amp;L a day</td><td class="n">{e(fx['pnl'], 1)}</td><td class="n">{e(sk['pnl'], 1)}</td></tr><tr class="tot"><td>Standard deviation</td><td class="n">{e(fx['std'], 1)}</td><td class="n">{e(sk['std'], 1)}</td></tr><tr><td>Fills a day</td><td class="n">{fx['n_fills']:.0f}</td><td class="n">{sk['n_fills']:.0f}</td></tr></tbody></table></div>
 </div>
</div>"""
    body = f"""<div class="wide"><h2>Replay any pair and any held-out day</h2><p class="sub">Brightness is the money resting at each price. The skew value is the shift of both quotes at the stock limit, in average half-spreads. Values above {ch['k']:.0f} were added after the test was opened.</p>
<div class="bar"><label>Pair<select id="pair"></select></label><label>Day<select id="day"></select></label><fieldset><legend>Skew</legend><div class="seg" id="skew"></div></fieldset><fieldset><legend>Window</legend><div class="seg" id="win"></div></fieldset></div>
<div class="panel"><canvas id="x" role="img" aria-label="Order book, quotes, fills, stock and P&amp;L for the chosen pair and day"></canvas><div class="ctl"><button class="play" id="xplay" aria-label="Play"></button><input type="range" id="xtime" min="0" max="1440" value="720" aria-label="Time of day"></div></div>
<div class="tablewrap" id="parts" style="max-width:560px;margin-top:20px"></div></div>

<section><h2>The question</h2><div><p>A market maker earns the spread and pays for two things: adverse selection, when the other side knows more, and inventory, when the price moves against the stock. In a market with a few hundred orders a day, each fill matters and the stock stays for hours. How much of the spread survives, and what is it worth to lean quotes against inventory?</p></div></section>

<section><h2>The method</h2><div>
<p>{q['messages'] / 1e6:.0f} million book messages, on the first day of each month from January 2025 to December 2026. The five pairs were picked by a written rule on late 2024 data: closest to 300 orders a day, spread of at least 3 ticks and 5 bp. ETH-EUR serves as a liquid control.</p>
<p>Our order joins the back of the queue. Trades move it forward, cancellations move it pro rata. Quotes take 200 ms to reach the book and change at most once a second. The stock is closed at 23:55 UTC by walking the real book.</p>
<p>Fixed quotes sit {ch['m']:.0f} average half-spreads from the mid. Skewed quotes shift by up to {ch['k']:.0f} half-spreads as the stock reaches its limit. A third strategy uses the Guéant, Lehalle and Fernandez-Tapia (GLFT) formula, with volatility and order flow measured on the three previous days. The study declared 35 variants, chose on 2025 and judged on 2026. Intervals come from 10,000 resamples of days and pairs.</p></div></section>

<section><h2>The result</h2><div>
<figure><figcaption>Adverse selection arrives within a second</figcaption><p class="sub">Average value of a fill against the mid, in bp of traded amount, skewed quotes, held-out days. The band is the 95% interval.</p><div class="plot" id="mk"></div></figure>
<p>The quote is set {sk['edge_bp']:.1f} bp from the mid. The mid has already moved {sk['edge_bp'] - sk['mo_0_bp']:.1f} bp towards it when the fill comes, and moves another {sk['mo_0_bp'] - sk['mo_1_bp']:.1f} bp within one second. Large orders sweep several levels here, so part of that first jump is mechanical and fades later. At five minutes the fill is worth {n(sk['mo_300_bp'])} bp ({rng(sk['mo_300_ci'])}).</p>
<figure><figcaption>More skew, less risk, no visible cost</figcaption><p class="sub">Per pair and per day, in euros, before fees. The yellow point is the skew chosen on 2025. Points above {ch['k']:.0f} are exploratory. The band is the 95% interval for 2026.</p><div class="two"><div><p class="sub" style="margin:0">Standard deviation of daily P&amp;L</p><div class="plot" id="l1"></div></div><div><p class="sub" style="margin:0">Mean daily P&amp;L</p><div class="plot" id="l2"></div></div></div></figure>
<p>The chosen skew cuts the standard deviation by {100 * (1 - vs['std_ratio']):.0f}% (95% interval {100 * (1 - vs['std_ratio_ci'][1]):.0f}% to {100 * (1 - vs['std_ratio_ci'][0]):.0f}%). One day, the one shown above, carries {100 * rob['top_day_variance_share']:.0f}% of the variance; without it the cut falls to {100 * (1 - rob['loo_max']):.0f}%. GLFT leans much harder, about {lad['test']['glft_shift_bp']:.0f} bp per fill of {e(sc['lot'])}, and cuts {100 * (1 - vg['std_ratio']):.0f}% ({100 * (1 - vg['std_ratio_ci'][1]):.0f}% to {100 * (1 - vg['std_ratio_ci'][0]):.0f}%), still {100 * (1 - robg['loo_max']):.0f}% without its most helpful day. The effect on the mean is too noisy to pin down: {e(vs['dmean'], 1)} a day for the chosen skew, interval {rng(vs['dmean_ci'], e)}.</p>
<figure><figcaption>The spread is about the price of information</figcaption><p class="sub">Simplified Glosten-Milgrom check on {gm['orders']:,} real orders, both years. Blue: share of informed orders times the size of the move they precede, with its 95% interval. White bar: half-spread those orders paid.</p><div class="plot" id="gm"></div></figure>
<p>Across the five pairs, {100 * gm['informed_share']:.0f}% of orders are informed and precede a {gm['move_bp']:.0f} bp move. The break-even half-spread is {gm['p_times_J_bp']:.1f} bp ({rng(gm['p_times_J_ci'])}); the half-spread paid is {gm['effective_half_spread_bp']:.1f} bp. A second measure, the average mid move five minutes after every order, gives {gm['mean_impact_bp']:.1f} bp ({rng(gm['mean_impact_ci'])}). A passive quote starts with almost no margin.</p>
<figure><figcaption>Held-out results, per pair and per day</figcaption><p class="sub">{res['n_pair_days']} pair-days, 2026. Small figures are 95% intervals. Level-1 fees: 0.40% maker, 0.80% taker at the close.</p><div class="tablewrap"><table style="min-width:720px">{head}<tbody>{line('Fixed quotes', fx, None)}{line('Skewed quotes', sk, vs)}{line('GLFT', gl, vg)}</tbody></table></div></figure>
<figure><figcaption>The skewed quotes under other assumptions</figcaption><p class="sub">The stricter rule was the one written first. It has its own parameters, chosen on 2025: quotes {chb['m']:.0f} half-spreads from the mid.</p><div class="tablewrap"><table><thead><tr><th>Assumption</th><th class="n">Mean P&amp;L, no fee</th><th class="n">Std dev vs fixed</th></tr></thead><tbody>{''.join(sens)}</tbody></table></div></figure>
</div></section>

<section><h2>The verdict</h2><div>
<p class="verdict"><b>KILL</b> as a stand-alone business: nothing here shows that the spread pays for the information in the flow. Skew earns its place as a risk control.</p>
<div class="tablewrap crit"><table><thead><tr><th>Criterion written before the data</th><th class="n">Fills on trades</th><th class="n">Stricter rule</th></tr></thead><tbody>
<tr><td>Skew cuts the standard deviation by at least 25%, 95% interval excluding no change, cost under 10% of the quoted edge</td><td class="n">{ok(k1['passed'])}<i>{100 * k1['std_cut']:.0f}% cut,</i><i>thin margin</i></td><td class="n">{ok(kb['K1_skew']['passed'])}<i>{100 * kb['K1_skew']['std_cut']:.0f}% cut,</i><i>wide interval</i></td></tr>
<tr><td>Mean P&amp;L above zero without fees, interval included</td><td class="n">{ok(k2['passed'])}<i>{e(k2['mean'], 1)}</i><i>{rng(k2['ci'], e, 0)}</i></td><td class="n">{ok(kb['K2_no_fee']['passed'])}<i>{e(kb['K2_no_fee']['mean'], 1)}</i><i>{rng(kb['K2_no_fee']['ci'], e, 0)}</i></td></tr>
<tr><td>Mean P&amp;L above zero with level-1 fees</td><td class="n">{ok(k3['passed'])}<i>{e(k3['mean'], 1)}</i><i>{rng(k3['ci'], e, 0)}</i></td><td class="n">{ok(kb['K3_tier1']['passed'])}<i>{e(kb['K3_tier1']['mean'], 1)}</i><i>{rng(kb['K3_tier1']['ci'], e, 0)}</i></td></tr></tbody></table></div>
<p style="margin-top:24px">The skew criterion passes narrowly: under the two queue bounds or a 50 ms latency, the interval includes no change.</p>
<p>For someone quoting such a name, two levers remain. The first is a fair value fed from outside this book, since the loss comes within a second of the fill. The second is a fixed fee from an issuer: here the average shortfall is about {e(abs(sk['pnl']))} a day per pair for a {e(sc['limit'])} stock limit, with an interval that runs from a {e(sk['pnl_ci'][1])} gain to a {e(abs(sk['pnl_ci'][0]))} loss.</p></div></section>

<section><h2>Limits and sources</h2><div><ul>
<li>Twelve held-out days and five pairs that move together: only large effects can be detected, and the interval on the mean P&amp;L includes zero.</li>
<li>Our orders have no impact. The replayed market never reacts to our presence, and a real order at the touch would change who trades.</li>
<li>The pairs had to be still listed in December 2026, which favours survivors. Only first days of the month are free, holidays included.</li>
<li>Activity ranged from {q['thin_orders_range'][0]} to {q['thin_orders_range'][1]:,} orders a day. The Kraken feed has gaps, the longest on 1 November 2025 (about {q['max_gap_s'] / 3600:.0f} hours), inside the 2025 selection half.</li>
<li>Today's Kraken fee table is applied to all days.</li>
<li>Crypto trades around the clock, with no market-maker obligation and no stock lending. For thinly traded Gulf equities the method carries over; the numbers would have to be measured again under local trading hours, tick sizes and rules.</li></ul>
<p class="sub" style="margin-top:24px">Order book and trade data: <a href="https://tardis.dev">Tardis.dev</a>, Kraken, first day of each month. Fees: Kraken Pro schedule, read on 22 December 2026. Models: Glosten and Milgrom (1985), Avellaneda and Stoikov (2008), Guéant, Lehalle and Fernandez-Tapia (2013), Stoikov (2018).</p></div></section>"""
    lj = lambda per: [dict(std=lad[per]["strategies"][f"k{k}"]["std"], pnl=lad[per]["strategies"][f"k{k}"]["pnl"], ci=lad[per]["strategies"][f"k{k}"]["pnl_ci"])
                      for k in (0.0, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0)]
    names = [("All five", gm)] + [(p, mk[f"{p}|all"]) for p in u["pairs"]] + [("ETH-EUR", wit)]
    R = dict(k=ch["k"], ks=sc["ks"], pairs=u["pairs"], days=C.TEST_DAYS, limit=sc["limit"],
             markout=[dict(l="quote set", s="set", v=sk["edge_bp"]), dict(l="at the fill", s="fill", v=sk["mo_0_bp"], ci=sk["mo_0_ci"])]
             + [dict(l=l, s=s, v=sk[f"mo_{h}_bp"], ci=sk[f"mo_{h}_ci"]) for h, l, s in ((1, "1 second", "1 s"), (10, "10 seconds", "10 s"), (60, "1 minute", "1 min"), (300, "5 minutes", "5 min"))],
             ladder=dict(k=[0, 0.5, 1, 2, 4, 8, 16], train=lj("train"), test=lj("test"), nudge=dict(std=dict(train=8, test=-4), pnl=dict(train=0, test=4))),
             gm=[dict(name=a, pj=g["p_times_J_bp"], ci=g["p_times_J_ci"], eff=g["effective_half_spread_bp"], p=g["informed_share"], J=g["move_bp"], n=g["orders"]) for a, g in names])
    pack = lambda s: base64.b64encode(gzip.compress(json.dumps({k: v for k, v in s.items() if k not in ("img", "img2")}, separators=(",", ":")).encode(), 9)).decode()
    order = {(s["symbol"], s["day"]): s for s in sc["days"]}
    days = [order[p, d] for p in u["pairs"] for d in C.TEST_DAYS]
    font = base64.b64encode((C.VIZ / "fonts/latin.woff2").read_bytes()).decode()
    js = lambda o: json.dumps(o, separators=(",", ":"), ensure_ascii=False)
    h = (C.VIZ / "template.html").read_text()
    for k, v in {"__FONTS__": f"@font-face{{font-family:Inter;font-weight:100 900;src:url(data:font/woff2;base64,{font}) format('woff2')}}",
                 "__TOP__": top, "__BODY__": body, "__FEATURE__": js([pack(sc["feature"]), [sc["feature"]["img"], sc["feature"]["img2"]]]), "__ARRAYS__": js([pack(s) for s in days]),
                 "__IMAGES__": js([[s["img"], s["img2"]] for s in days]), "__RESULTS__": js(R)}.items():
        h = h.replace(k, v)
    (C.VIZ / "index.html").write_text(h)
    print("index.html", round(len(h.encode()) / 1e6, 2), "MB")


if __name__ == "__main__":
    main()
