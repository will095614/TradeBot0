"""Runs the Windows version of TradeBot0 on made-up markets and writes down what it does. The tests of this app ask that it
comes to the same trades, balances and decisions.

Run it with the Python of the Windows project after its trading rules have changed:

    python tools/make_golden.py <folder of the Windows project>

It writes app/src/test/resources/golden.json.gz, uses no network, and keeps away from the real data of TradeBot0.
"""
from decimal import Decimal
from pathlib import Path
import atexit
import gzip
import json
import os
import random
import shutil
import sys
import tempfile

WINDOWS, OUT = Path(sys.argv[1]).resolve(), Path(__file__).resolve().parents[1] / "app/src/test/resources/golden.json.gz"
os.environ["TRADEBOT0_DATA_DIR"], os.environ["TRADEBOT0_OFFLINE"] = tempfile.mkdtemp(prefix="tradebot0-golden-"), "1"
atexit.register(shutil.rmtree, os.environ["TRADEBOT0_DATA_DIR"], ignore_errors=True)
sys.path[:0] = [str(WINDOWS), str(WINDOWS / "tests")]
import numpy as np
from trading_helpers import DAY, made_up_market
from src.arena import evolution
from src.arena.broker_sim import BrokerSim
from src.arena.leaderboard import Leaderboard
from src.arena.manual_seat import ManualSeat, OrderRefused
from src.competitors.bots import ALL_BOTS
from src.competitors.signals import RULES, Candles, Setup, backtest, genes_of, setups, trend_filters, opening_range, session_mean, trend_stop
from src.data.candles import CandleBook
from src.arena.order import OrderSide
from src.intelligence import macro_commander as mc
from src.intelligence.stories import Story, read_by_rules
from src.intelligence.ingestion import clean_text, parse_time, parse_feed, parse_polymarket, parse_stocktwits

out = {}
market = made_up_market(days=70)
out["closes"] = [round(r["c"] * 100) for r in market]
base = Candles.of(market)

# --- Rules ---
out["rules"] = {}
for pid in RULES:
    genes = genes_of(pid)
    other = {k: g.high if i % 2 else g.low for i, (k, g) in enumerate(RULES[pid].genes.items())}
    out["rules"][pid] = [{"genes": g, "setups": [[t, s.side, s.stop, s.target, s.trail] for t, s in setups(pid, base, g).items()], "trades": backtest(pid, base, g).tolist()} for g in (genes, other)]
f = trend_filters(base, base.every(3600))
out["filters"] = ["".join("1" if v else "0" for v in f[side]) for side in (1, -1)]
b = base.every(3600)
out["trend_stop"] = trend_stop(b, genes_of("comp_trail"), 1)[-50:].tolist()
hi, lo = opening_range(base, 60)
out["range"] = [None if v != v else v for v in (hi - lo).tolist()][-300:]
out["session_mean"] = session_mean(base.every(1800))[0][-200:].tolist()

# --- Evolution ---
class G: pass
out["evolution"] = []
for k, days in enumerate((45, 55, 62, 70)):
    window = Candles.of(market[: days * 96])
    for pid in RULES:
        g = G()
        for i, (name, gene) in enumerate(RULES[pid].genes.items()): setattr(g, name, [0, gene.low, gene.high, 0][k] if i % 2 == 0 else 0)
        p = evolution.propose(pid, g, window)
        out["evolution"].append({"days": days, "pid": pid, "own": {n: float(getattr(g, n)) for n in RULES[pid].genes}, "genes": p.genes, "changed": list(p.changed), "tested": p.tested, "note": p.note})

# Markets on which a bot does change its settings
found = 0
for seed in range(5, 60):
    other_market = made_up_market(days=60, seed=seed); window = Candles.of(other_market); hits = []
    for pid in RULES:
        g = G()
        for i, (name, gene) in enumerate(RULES[pid].genes.items()): setattr(g, name, gene.high if (i + seed) % 2 else gene.low)
        p = evolution.propose(pid, g, window)
        if p.changed: hits.append({"pid": pid, "own": {n: float(getattr(g, n)) for n in RULES[pid].genes}, "genes": p.genes, "changed": list(p.changed), "tested": p.tested, "note": p.note, "closes": [round(r["c"] * 100) for r in other_market]})
    out["evolution"] += hits[:2]; found += len(hits[:2])
    if found >= 4: break

# --- The exchange: many random steps, and the books after each ---
def books(broker, seats):
    rows = []
    for s in seats:
        p = s.portfolio
        st, tg = broker.active_stops.get(s.portfolio_id), broker.active_targets.get(s.portfolio_id)
        rows.append([str(p.cash), str(p.position_qty.normalize()), p.position_side.value, str(p.avg_entry_price.normalize()), str(p.margin_locked.normalize()), str(p.realized_pnl), str(p.total_fees_paid), str(p.peak_equity), str(p.max_drawdown_pct), p.win_count, p.loss_count, p.breakeven_count, p.is_circuit_breaker_tripped, str(st.price) if st else None, str(tg.price) if tg else None])
    return rows

out["exchange"] = []
for seed, wild in ((1, 0.002), (2, 0.006), (3, 0.02), (4, 0.05)):
    rng, broker = random.Random(seed), BrokerSim(slippage_pct=Decimal("0.0001"))
    bots, you = [c() for c in ALL_BOTS], ManualSeat(Decimal("100000.00"))
    seats = [*bots, you]
    for s in seats: broker.register_portfolio(s.portfolio, s.max_position_ratio)
    price, ts, steps = 3000.0, 1_767_225_600.0, []
    for n in range(700):
        ts += rng.choice([1, 5, 61, 400])
        broker.current_atr = Decimal(str(round(rng.uniform(1, 30), 2)))
        opened, before = price, price
        price = max(50.0, price * (1 + rng.gauss(0, wild)))
        now, h, l, o = (Decimal(str(round(v, 2))) for v in (price, max(price, before) * (1 + rng.random() * wild), min(price, before) * (1 - rng.random() * wild), opened))
        op = {"tick": [str(now), str(h), str(l), str(o), ts, str(broker.current_atr)]}
        fills = broker.on_tick(price=now, high=h, low=l, timestamp=ts, open_price=o if n % 3 else None)
        if n % 3 == 0: op["tick"][3] = None
        for bot in bots:
            if bot.portfolio.direction: bot.follow_price(broker, now, ts)
        what = rng.random()
        if what < 0.35:
            bot, side = rng.choice(bots), rng.choice([1, -1])
            stop = round(rng.uniform(0.3, 40) * price / 1000, 4)
            setup = Setup(side, stop, None if rng.random() < 0.4 else round(stop * rng.uniform(0.5, 3), 4), round(stop * 1.4, 4) if rng.random() < 0.5 else None)
            news = rng.choice(["1", "0.5", "1.31"])
            op["enter"] = [bot.portfolio_id, setup.side, setup.stop, setup.target, setup.trail, news]
            t = bot.entry_ticket(setup, now, broker, ts, Decimal(news))
            fill = broker.submit_order(t) if t else None
            if fill: bot.start_trail(setup, fill.price)
            op["filled"] = str(fill.price) if fill else None
        elif what < 0.45:
            bot = rng.choice(bots); op["exit"] = bot.portfolio_id
            t = bot.exit_ticket(broker, ts); fill = broker.submit_order(t) if t else None
            op["filled"] = str(fill.price) if fill else None
        elif what < 0.8:
            kind, said = rng.choice(["open", "open", "limit", "levels", "close", "cancel"]), None
            side = rng.choice([1, -1]); near, far = (round(price * (1 + w * side * rng.uniform(-0.001, 0.03)), 2) for w in (-1, 1))
            try:
                if kind in ("open", "limit"):
                    order = {"side": side, "qty": round(rng.uniform(0.01, 26) * 3000 / price, 5), "leverage": rng.choice([1, 2, 3, 4]), "limit": round(price * (1 - side * rng.uniform(-0.002, 0.01)), 2) if kind == "limit" else None, "stop": near if rng.random() < 0.6 else None, "target": far if rng.random() < 0.6 else None}
                    op["hand"] = ["open", order]; you.open(broker, order, ts)
                elif kind == "levels": op["hand"] = ["levels", [near, far]]; you.move_levels(broker, near, far, ts)
                elif kind == "close": part = rng.choice([25, 50, 100]); op["hand"] = ["close", part]; you.close(broker, part, ts)
                else: op["hand"] = ["cancel", None]; you.cancel(broker)
            except OrderRefused as e: said = str(e)
            op["said"] = said
        elif what < 0.82:
            for bot in bots: bot.start_generation(bot.genome)
            op["generation"] = True
        op["fills"] = [[f.portfolio_id, f.action_label, str(f.qty), str(f.price), str(f.fee), str(f.realized_pnl), f.reason.value] for f in fills]
        op["books"] = books(broker, seats); op["seq"] = broker.last_seq; op["waiting"] = len(broker.pending_orders)
        steps.append(op)
    rank = [[s.portfolio_id, str(s.equity), str(s.roi_pct), s.sharpe_ratio, s.sortino_ratio, str(s.win_rate_pct), s.closed_trades, s.fitness_score, s.status == "ACTIVE"] for s in Leaderboard.get_rankings(broker.portfolios)]
    out["exchange"].append({"steps": steps, "ranking": rank, "curve": len(you.portfolio.equity_history)})

# --- Candles ---
rng, book, price = random.Random(9), CandleBook(), 3000.0
start = DAY + 40 * 86400
minutes = []
for i in range(1440):
    o = price; price *= 1 + rng.gauss(0, 0.0008); minutes.append([start + i * 60, round(o, 2), round(max(o, price) + 1, 2), round(min(o, price) - 1, 2), round(price, 2)])
as_dict = lambda rows: [dict(zip("tohlc", r)) for r in rows]
book.load_minutes(as_dict(minutes)); live = start + 1440 * 60
loaded = book.load_quarters(market[: (40 * 96) + 96], live)
ticks, gaps = [], []
for i in range(3000):
    live += rng.choice([1, 1, 2, 30]) if i % 900 else 700
    o = price; price *= 1 + rng.gauss(0, 0.0003); row = [live, round(o, 2), round(max(o, price), 2), round(min(o, price), 2), round(price, 2)]
    ticks.append(row)
    if book.tick(*row): gaps.append(i)
out["candles"] = {"minutes": minutes, "loaded": loaded, "ticks": ticks, "gaps": gaps, "rsi": book.rsi, "swing": book.swing, "straight": book.straightness, "closed": len(book.closed), "last": {k: [list(c.values()) for c in v[-3:]] + [len(v)] for k, v in book.charts().items()}}

# --- News ---
now = 1_790_000_000.0
titles = ["SEC sues exchange over staking, Ether drops", "Ether funds take in record inflow", "Ether funds take in a record inflow this week", "Fed holds rate as banks rally", "Quiet day", "War fears halt shipping: oil surges", "Bitcoin bull rally, adoption deal", "Tariffs on chips; stocks slump and fall", "以太幣上漲", "Hack drains $30 million from bridge"]
stories = []
for i, t in enumerate(titles):
    s = Story("S%d" % i, "crypto", t, now - i * 500, "Snippet %d with gain" % i, i % 4)
    ok = read_by_rules(s); stories.append(s)
out["news"] = {"now": now, "stories": [[s.title, s.ts, s.snippet, s.tier, s.urgency, s.sentiment, s.key, s.id, list(s.words("zh-Hant"))] for s in stories], "weigh": [mc.weigh(stories[:k], now) for k in range(len(stories) + 1)]}
c = mc.MacroCommander.__new__(mc.MacroCommander)
import threading
size = []
c.lock = threading.RLock(); c._since = 0.0
for bias in (mc.BOTH, mc.LONG, mc.SHORT, mc.NOTHING):
    for risk in (0.5, 1.0, 1.4):
        for conf in (0.4, 0.75, 1.0):
            for lean in (-0.4, 0.05, 0.4):
                c.bias, c.risk_multiplier, c.confidence, c.lean = bias, risk, conf, lean
                size.append([bias, risk, conf, lean, [c.news_sizing_multiplier(0.8, side) for side in (OrderSide.BUY, OrderSide.SELL)]])
out["sizing"] = size
c._rejected = (0, 0.0)
out["supported"] = [[claimed, conf, lean, urg, cov, c._supported(claimed, conf, lean, urg, cov, now)] for claimed in (mc.LONG, mc.SHORT, mc.NOTHING, mc.BOTH, "NONSENSE") for conf in (0.5, 0.6, 0.9) for lean in (-0.7, -0.15, 0.1, 0.2) for urg in (5.0, 9.0) for cov in (1.0, 2.0)]
html_ = ["<p>Fed &amp; ECB &#8217;agree&#x2019; <b>now</b></p><script>x()</script>", "a&nbsp;b &lt;i&gt;c&lt;/i&gt;", " plain  text\n"]
out["clean"] = [[t, clean_text(t)] for t in html_]
dates = ["Mon, 28 Dec 2026 10:15:00 GMT", "Mon, 28 Dec 2026 10:15:00 +0200", "2026-12-28T10:15:00Z", "2026-12-28T10:15:00.123+01:00", "28 Dec 2026 10:15 +0000", "nonsense", "", "2026-12-28T10:15:00"]
out["dates"] = [[d, parse_time(d, 1_798_500_000.0)] for d in dates] + [["2030-01-01T00:00:00Z", parse_time("2030-01-01T00:00:00Z", now)]]
rss = """<?xml version="1.0"?><rss xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>Feed</title><item><title><![CDATA[Ether &amp; friends <b>rise</b>]]></title><description>&lt;p&gt;Up 5%&lt;/p&gt;</description><pubDate>Mon, 21 Sep 2026 10:15:00 GMT</pubDate></item><item><title></title><description>no title</description></item><item><title>Dated by dc</title><dc:date>2026-09-21T08:00:00Z</dc:date></item></channel></rss>"""
atom = """<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom"><title>8-K</title><entry><title>8-K - COINBASE (Filer)</title><summary type="html"> &lt;b&gt;Filed:&lt;/b&gt; 2026-09-21</summary><updated>2026-09-21T06:00:00-04:00</updated></entry></feed>"""
entry = {"id": "x", "name": "Feed", "tier": 2, "domain": "crypto"}
row = lambda s: [s.source, s.title, s.ts, s.snippet]
out["feeds"] = [[x, [row(s) for s in parse_feed(x, entry, now)]] for x in (rss, atom)]
poly = json.dumps([{"title": "Ether above $4,000?", "volume24hr": 12345.6, "markets": [{"outcomes": "[\"Yes\", \"No\"]", "outcomePrices": "[\"0.235\", \"0.765\"]"}]}, {"title": ""}, {"title": "Bare"}])
twits = json.dumps({"messages": [{"body": "ETH to the moon &amp; back", "created_at": "2026-09-21T06:00:00Z", "user": {"username": "a"}, "entities": {"sentiment": {"basic": "Bullish"}}}, {"body": ""}, {"body": "hmm", "user": {"username": "b"}, "entities": {"sentiment": None}}]})
out["polymarket"] = [poly, [row(s) for s in parse_polymarket(poly, entry, now)]]
out["stocktwits"] = [twits, [row(s) for s in parse_stocktwits(twits, entry, now)]]
text = json.dumps(out, separators=(",", ":"), ensure_ascii=False)
OUT.write_bytes(gzip.compress(text.encode("utf-8"), 9, mtime=0))
print(len(text), {k: len(json.dumps(v)) for k, v in out.items()})
print([sum(len(s["fills"]) for s in e["steps"]) for e in out["exchange"]], [e["changed"] for e in out["evolution"]])
