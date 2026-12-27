"""The five bots' rules, and how live trading and backtests carry them out."""
from decimal import Decimal

import numpy as np
import pytest

from src.arena.broker_sim import BrokerSim
from src.arena.order import ExecutionReason, OrderSide, PositionSide
from src.competitors import signals
from src.competitors.base import CompetitorGenome
from src.competitors.bots import ALL_BOTS, AggressiveCompetitor
from src.competitors.signals import RULES, Candles, Setup, backtest, genes_of, latest_setup, setups
from src.data import timemachine
from src.data.live_engine import LiveArenaEngine
from src.data.timemachine import TimeMachineArena
from trading_helpers import DAY, made_up_market, open_all, rows, setup_for

BOTS = {bot.portfolio_id: bot for bot in ALL_BOTS}


@pytest.fixture(scope="module")
def market() -> list[dict]:
    return made_up_market()


# --- Rules -------------------------------------------------------------------

@pytest.mark.parametrize("pid", RULES)
def test_a_rule_never_sees_the_future(market, pid):
    """What a rule says about a candle must not change when later candles arrive."""
    genes = genes_of(pid)
    full = setups(pid, Candles.of(market), genes)
    assert full, "the test market must trigger the rule"
    for close in list(full)[-5:]:
        k = int((close - DAY) // 900)
        assert latest_setup(pid, Candles.of(market[:k]), genes) == full[close]
    wild = [dict(r) for r in market]
    cut = len(wild) * 3 // 4
    for r in wild[cut:]:
        r.update(o=9.0, h=9999.0, l=1.0, c=5000.0)
    border = DAY + cut * 900
    changed = setups(pid, Candles.of(wild), genes)
    assert {t: s for t, s in changed.items() if t <= border} == {t: s for t, s in full.items() if t <= border}


def test_a_bot_waits_until_its_own_candle_has_closed(market):
    genes = genes_of("comp_trail")
    close = next(iter(setups("comp_trail", Candles.of(market), genes)))
    k = int((close - DAY) // 900)
    assert latest_setup("comp_trail", Candles.of(market[: k - 1]), genes) is None  # 45 minutes into the hour


def test_longer_candles_leave_out_incomplete_ones():
    part = rows(range(100, 120), DAY)
    del part[5]  # a hole in the second hour
    hours = Candles.of(part).every(3600)
    assert hours.t.tolist() == [DAY, DAY + 7200, DAY + 10800, DAY + 14400]
    assert hours.c.tolist() == [103.0, 111.0, 115.0, 119.0]
    assert (hours.o[0], hours.h[0], hours.l[0]) == (100.0, 104.0, 99.0)


def test_momentum_needs_a_breakout_and_a_straight_market():
    calm = [3000.0 + (i % 2) for i in range(300)]
    genes = genes_of("comp_agg")
    up = latest_setup("comp_agg", Candles.of(rows(calm + [3000.0 + 8 * i for i in range(1, 37)], DAY)), genes)
    down = latest_setup("comp_agg", Candles.of(rows(calm + [3000.0 - 8 * i for i in range(1, 37)], DAY)), genes)
    assert (up.side, down.side) == (1, -1)
    assert up.target is None and up.trail > up.stop > 0
    assert latest_setup("comp_agg", Candles.of(rows(calm + calm[:36], DAY)), genes) is None


def test_overreaction_is_only_traded_once_it_turns():
    flat = [3000.0 + (i % 3) for i in range(12 * 96)]
    fall = [3000.0 - 2.5 * i for i in range(1, 97)]
    genes = genes_of("comp_cons")
    assert latest_setup("comp_cons", Candles.of(rows(flat + fall, DAY)), genes) is None  # still falling
    turned = latest_setup("comp_cons", Candles.of(rows(flat + fall + [2762.0, 2764.0, 2766.0, 2768.0], DAY)), genes)
    assert turned.side == 1 and turned.target == pytest.approx(2 * turned.stop)


def test_session_mean_targets_the_average_since_midnight():
    calm = [3000.0 + (i % 2) for i in range(96 * 3)]
    today = [3000.0 + (i % 2) for i in range(24)] + [2990.0, 2975.0, 2955.0, 2930.0, 2926.0, 2937.0]
    base = Candles.of(rows(calm + today, DAY))
    s = latest_setup("comp_vwap", base, genes_of("comp_vwap"))
    half_hours = base.every(1800)
    mean = signals.session_mean(half_hours)[0][-1]
    assert s.side == 1
    assert 2937.0 + s.target == pytest.approx(mean)
    typical = ((half_hours.h + half_hours.l + half_hours.c) / 3)[-len(today) // 2:]
    assert mean == pytest.approx(sum(typical) / len(typical))


def test_opening_range_forms_once_and_belongs_to_its_day():
    base = Candles.of(rows([3000.0 + i for i in range(96 * 2)], DAY))
    high, low = signals.opening_range(base, 60)
    minute = (base.t % 86400) / 60
    assert np.isnan(high[minute < 870]).all()  # not before 14:30 UTC, and not yesterday's
    first_day = high[(base.t < DAY + 86400) & (minute >= 870)]
    assert set(first_day) == {base.h[54:58].max()} and set(low[-1:]) == {base.l[96 + 54:96 + 58].min()}


def test_out_of_range_or_missing_genes_are_harmless():
    comp = AggressiveCompetitor()
    assert comp.rule_genes == {k: g.default for k, g in RULES["comp_agg"].genes.items()}
    from dataclasses import replace
    comp.genome = replace(comp.genome, lookback=999.0, stop_atr=0.01)
    assert comp.rule_genes["lookback"] == RULES["comp_agg"].genes["lookback"].high
    assert comp.rule_genes["stop_atr"] == RULES["comp_agg"].genes["stop_atr"].low


# --- Orders ------------------------------------------------------------------

def _bot(pid: str, price: str = "2500.00"):
    broker = BrokerSim(slippage_pct=Decimal("0"))
    comp = BOTS[pid]()
    broker.register_portfolio(comp.portfolio, max_position_ratio=comp.max_position_ratio)
    broker.on_tick(Decimal(price), timestamp=100.0)
    return broker, comp


# Stop 50 away at 2500: risk budget / 50, capped by position ratio x 100,000 / 2500.
@pytest.mark.parametrize("pid, qty", [
    ("comp_agg", "28.0000"),    # 2500 / 50 = 50, capped at 70% = 28
    ("comp_cons", "10.0000"),   # 1000 / 50 = 20, capped at 25% = 10
    ("comp_trail", "16.0000"),  # 1500 / 50 = 30, capped at 40% = 16
    ("comp_orb", "18.0000"),    # 1500 / 50 = 30, capped at 45% = 18
    ("comp_vwap", "20.0000"),   # 1800 / 50 = 36, capped at 50% = 20
])
def test_entry_ticket_is_exact_and_mirrored(pid, qty):
    for side, order_side, stop, target in ((1, OrderSide.BUY, "2450.00", "2600.00"), (-1, OrderSide.SELL, "2550.00", "2400.00")):
        broker, comp = _bot(pid)
        t = comp.entry_ticket(setup_for(pid, side), Decimal("2500.00"), broker, 100.0)
        assert (t.side, t.qty, t.stop_loss, t.reason) == (order_side, Decimal(qty), Decimal(stop), ExecutionReason.SIGNAL_ENTRY)
        assert t.take_profit == (None if pid in ("comp_agg", "comp_trail") else Decimal(target))
        fill = broker.submit_order(t)
        assert fill is not None
        assert comp.portfolio.position_side == (PositionSide.LONG if side > 0 else PositionSide.SHORT)
        assert comp.portfolio.cash < Decimal("100000.00") and fill.fee > Decimal("0")


def test_a_wide_stop_shrinks_the_position_to_the_risk_budget():
    broker, comp = _bot("comp_agg")
    t = comp.entry_ticket(Setup(1, 125.0), Decimal("2500.00"), broker, 100.0)
    assert t.qty == Decimal("20.0000")  # 2.5% of 100,000 = 2,500 at risk over 125
    half = comp.entry_ticket(Setup(1, 125.0), Decimal("2500.00"), broker, 100.0, Decimal("0.5"))
    assert (half.qty, half.stop_loss) == (Decimal("10.0000"), t.stop_loss)  # news changes the size, never the stop


@pytest.mark.parametrize("pid", RULES)
def test_no_ticket_when_it_would_make_no_sense(pid):
    price = Decimal("2500.00")
    broker, comp = _bot(pid)
    assert comp.entry_ticket(Setup(1, 3000.0), price, broker, 100.0) is None  # stop below zero
    assert comp.entry_ticket(setup_for(pid), Decimal("NaN"), broker, 100.0) is None
    comp.portfolio.is_circuit_breaker_tripped = True
    assert comp.entry_ticket(setup_for(pid), price, broker, 100.0) is None
    comp.portfolio.is_circuit_breaker_tripped = False
    comp.portfolio.cash = Decimal("0")
    assert comp.entry_ticket(setup_for(pid), price, broker, 100.0) is None
    broker, comp = _bot(pid)
    broker.submit_order(comp.entry_ticket(setup_for(pid), price, broker, 100.0))
    assert comp.entry_ticket(setup_for(pid), price, broker, 100.0) is None  # already in a position


@pytest.mark.parametrize("side", [1, -1])
def test_trailing_stop_follows_the_best_price_and_never_moves_back(side):
    broker, comp = _bot("comp_agg")
    fill = broker.submit_order(comp.entry_ticket(setup_for("comp_agg", side), Decimal("2500.00"), broker, 100.0))
    comp.start_trail(setup_for("comp_agg", side), fill.price)
    stop = lambda: broker.active_stops["comp_agg"].price  # noqa: E731
    at = lambda move: Decimal("2500.00") + side * Decimal(move)  # noqa: E731
    assert comp.follow_price(broker, at("20"), 101.0) is False  # 80 behind +20 is still worse than the first stop
    assert stop() == at("-50")
    assert comp.follow_price(broker, at("100"), 102.0) is True
    assert stop() == at("20")
    assert comp.follow_price(broker, at("40"), 103.0) is False
    assert stop() == at("20")
    # A sudden crash through the stop: filled at the bar's open, beyond the stop.
    fills = broker.on_tick(price=at("-300"), high=max(at("10"), at("-300")), low=min(at("10"), at("-300")), timestamp=104.0, open_price=at("10"))
    assert [f.reason for f in fills] == [ExecutionReason.TRAILING_STOP]
    assert (fills[0].price <= at("20")) if side > 0 else (fills[0].price >= at("20"))
    assert comp.portfolio.position_qty == Decimal("0")


# --- Settings ---------------------------------------------------------------------

@pytest.mark.parametrize("bad", [
    {"position_ratio": Decimal("1.50")}, {"position_ratio": Decimal("0.10")}, {"position_ratio": 0.5}, {"position_ratio": Decimal("NaN")},
    {"risk_per_trade_pct": Decimal("0.50")}, {"leverage": Decimal("0")}, {"leverage": Decimal("6")}, {"news_sensitivity": 1.5},
    {"news_sensitivity": -0.1}, {"stop_atr": -1.0}, {"lookback": float("nan")}, {"exit_atr": float("inf")}, {"generation": 0},
])
def test_settings_that_make_no_sense_are_refused(bad):
    with pytest.raises(ValueError):
        CompetitorGenome(**bad)


def test_every_bot_starts_with_its_own_size_risk_and_leverage():
    known = {b.portfolio_id: (b.title, str(b.GENOME.position_ratio), str(b.GENOME.risk_per_trade_pct), str(b.GENOME.leverage), b.GENOME.news_sensitivity) for b in ALL_BOTS}
    assert known == {
        "comp_agg": ("Aggressive", "0.70", "0.025", "3.0", 0.8), "comp_cons": ("Conservative", "0.25", "0.010", "1.0", 0.3),
        "comp_trail": ("Trailing Guard", "0.40", "0.015", "2.0", 0.5), "comp_orb": ("ORB Breakout", "0.45", "0.015", "2.5", 1.0),
        "comp_vwap": ("Session Mean", "0.50", "0.018", "1.0", 0.3),
    }
    for cls in ALL_BOTS:
        bot = cls()
        assert bot.portfolio.cash == Decimal("100000.00") and bot.portfolio.leverage == bot.genome.leverage


def test_an_open_position_can_always_be_closed():
    for side in (1, -1):
        broker, bot = _bot("comp_agg")
        assert bot.exit_ticket(broker, 100.0) is None  # nothing to close
        broker.submit_order(bot.entry_ticket(setup_for("comp_agg", side), Decimal("2500.00"), broker, 100.0))
        bot.portfolio.is_circuit_breaker_tripped = True
        assert broker.submit_order(bot.exit_ticket(broker, 110.0)) is not None
        assert not bot.portfolio.direction


# --- Live trading ------------------------------------------------------------

def _live(history: list[dict]) -> LiveArenaEngine:
    engine = LiveArenaEngine()
    engine.book.load_quarters(history, now=float("inf"))
    return engine


def _tick(engine, ts: float, price=None) -> None:
    p = Decimal(f"{price if price is not None else engine.book.closed[-1]['c']:.2f}")
    engine._trade_tick(p, high=p, low=p, open_price=p, ts=ts)


def test_live_trading_takes_the_same_setups_as_the_backtest(market):
    """Every bot opens in the same direction at the same candle as its rule and its filters say, once per candle."""
    for pid in RULES:
        base = Candles.of(market)
        allowed = signals.trend_filters(base, base.every(3600))
        found = [(close, s) for close, s in setups(pid, base, genes_of(pid)).items()
                 if not RULES[pid].filtered or allowed[s.side][int((close - DAY) // 900) - 1]]
        close, setup = found[-1]
        history = market[: int((close - DAY) // 900)]
        engine = _live(history)
        _tick(engine, close + 1.0)
        bot = engine.bot(pid)
        assert bot.portfolio.direction == setup.side, pid
        stop = engine.broker.active_stops[pid].price
        assert abs(float(stop) - (history[-1]["c"] - setup.side * setup.stop)) < 0.02, pid
        fills = bot.portfolio.total_fills
        engine._close_position(bot, close + 2.0)
        engine.rest_until.clear()
        _tick(engine, close + 3.0)
        assert bot.portfolio.total_fills == fills + 1, f"{pid} must not re-enter on the same candle"


def test_an_old_setup_is_not_taken(market):
    """After a start in the middle of a candle the price has already moved on."""
    close = list(setups("comp_agg", Candles.of(market), genes_of("comp_agg")))[-1]
    engine = _live(market[: int((close - DAY) // 900)])
    _tick(engine, close + 121.0)
    assert not engine.bot("comp_agg").portfolio.direction
    assert engine.intents["comp_agg"] == "Looks for a breakout every 30 min"


def test_a_bot_rests_after_a_close(market):
    close = list(setups("comp_agg", Candles.of(market), genes_of("comp_agg")))[-1]
    engine = _live(market[: int((close - DAY) // 900)])
    engine.rest_until["comp_agg"] = close + 60.0
    _tick(engine, close + 1.0)
    assert not engine.bot("comp_agg").portfolio.direction
    open_all(engine, 3500, close + 100.0)
    for bot in engine.bots:
        assert engine._close_position(bot, close + 200.0)
        assert engine.rest_until[bot.portfolio_id] == close + 200.0 + max(60, RULES[bot.portfolio_id].rest_sec)
        assert bot.portfolio_id not in engine.position_entry_ts and engine.intents[bot.portfolio_id].split()[0] in ("Looks", "Waits", "Watches")


def test_nothing_is_forced_when_every_bot_is_flat():
    engine = _live(rows([3000.0 + (i % 2) for i in range(400)], DAY))
    for i in range(300):
        _tick(engine, DAY + 400 * 900 + i, 3000.0 + (i % 5))
    assert all(bot.portfolio.total_fills == 0 for bot in engine.bots)


ZIGZAG = [3000.0 + 20 * (i % 2) for i in range(400)]
FALLING = [4000.0 - 2 * i for i in range(400)]


@pytest.mark.parametrize("closes, why", [(ZIGZAG, "prices move sideways"), (FALLING, "the hourly trend points the other way")])
def test_the_trend_filters_apply_only_to_the_bots_that_use_them(closes, why):
    engine = _live(rows(closes, DAY))
    end = DAY + 400 * 900
    _tick(engine, end + 500.0)
    price = engine.broker.current_price = Decimal(str(closes[-1]))
    opened = {bot.portfolio_id for bot in engine.bots if engine._open_position(bot, setup_for(bot.portfolio_id), price, end + 501.0)}
    assert opened == {"comp_agg", "comp_cons", "comp_vwap"}
    assert engine.intents["comp_orb"] == engine.intents["comp_trail"] == f"Skipped a signal: {why}"
    if closes is FALLING:  # with the trend it may
        assert engine._open_position(engine.bot("comp_orb"), setup_for("comp_orb", -1), price, end + 502.0)


def test_costs_that_eat_the_risk_block_the_trade():
    engine = _live([])
    engine.broker.on_tick(Decimal("3500.00"), timestamp=1000.0)
    bot = engine.bot("comp_cons")
    # A round trip costs about 4.41 at 3500. A stop 10 away would put 44% of the risk into costs.
    assert engine._open_position(bot, Setup(1, 10.0, 20.0), Decimal("3500.00"), 1000.0) is False
    assert engine.intents["comp_cons"] == "Skipped a signal: fees would eat too much of it"
    assert engine._open_position(bot, Setup(1, 30.0, 60.0), Decimal("3500.00"), 1000.0) is True


def test_positions_end_when_their_time_is_up():
    engine = _live([])
    open_all(engine, 3500, 1000.0)
    limits = {pid: rule.hold_sec for pid, rule in RULES.items() if rule.hold_sec}
    assert set(limits) == {"comp_orb", "comp_vwap", "comp_cons"}
    for pid, seconds in sorted(limits.items(), key=lambda item: item[1]):
        _tick(engine, 1000.0 + seconds - 1, 3500)
        assert engine.bot(pid).portfolio.direction
        _tick(engine, 1000.0 + seconds, 3500)
        assert not engine.bot(pid).portfolio.direction
    assert engine.bot("comp_agg").portfolio.direction and engine.bot("comp_trail").portfolio.direction


def test_trend_stop_moves_after_each_hour_only_forward(market):
    hours = Candles.of(market).every(3600)
    genes = genes_of("comp_trail")
    level = signals.trend_stop(hours, genes, 1)
    k = int(np.argmax(level[200:] > level[199] + 5)) + 200  # an hour whose stop is higher than before
    history = market[: (k + 1) * 4]
    engine = _live(history)
    price = Decimal(f"{history[-1]['c'] + 200:.2f}")
    engine.broker.on_tick(price, timestamp=1.0)
    bot = engine.bot("comp_trail")
    assert engine._open_position(bot, Setup(1, 900.0), price, 1.0)
    _tick(engine, hours.t[k] + 3600 + 500.0, price)  # late is fine: a stop is never stale
    assert engine.broker.active_stops["comp_trail"].price == Decimal(f"{level[k]:.2f}")
    assert bot.tighten_stop(engine.broker, Decimal(f"{level[k] - 10:.2f}"), 2.0) is False


def test_restored_momentum_position_gets_its_trailing_stop_back(market):
    """Positions saved by an older version have no trailing distance yet."""
    engine = _live(market)
    open_all(engine, market[-1]["c"], 1.0)
    bot = engine.bot("comp_agg")
    bot.trail_distance = Decimal("0")
    _tick(engine, DAY + len(market) * 900 + 500.0)
    b = Candles.of(market).every(1800)
    assert float(bot.trail_distance) == pytest.approx(4.0 * signals.atr(b)[-1], abs=0.01)


# --- Backtest ----------------------------------------------------------------

def test_backtest_trades_the_rules_with_real_accounts(market):
    arena = TimeMachineArena()
    ranking = arena.run_simulation(market)
    assert sorted(r.rank for r in ranking) == [1, 2, 3, 4, 5]
    entries = {}
    for f in arena.broker.execution_audit:
        if not f.is_closing_fill:
            entries.setdefault(f.portfolio_id, []).append((f.timestamp + 900, 1 if f.position_side == PositionSide.LONG else -1))
    assert set(entries) == set(RULES)
    for pid, trades in entries.items():
        planned = setups(pid, Candles.of(market), genes_of(pid))
        assert all(planned[t].side == side for t, side in trades), pid
    for bot in arena.bots:
        p = bot.portfolio
        assert p.total_fees_paid > Decimal("0")
        if not p.direction:
            assert p.cash == p.total_equity


def test_the_trend_filters_keep_only_their_own_bots_out(market):
    trades = {}
    for gate in (False, True):
        arena = TimeMachineArena()
        arena.run_simulation(market, trend_gate=gate)
        trades[gate] = {bot.portfolio_id: bot.portfolio.total_fills for bot in arena.bots}
        assert (arena.blocked > 0) is gate
    assert {pid for pid in RULES if trades[True][pid] != trades[False][pid]} == {pid for pid, rule in RULES.items() if rule.filtered}


def test_evolving_a_backtest_starts_with_fresh_accounts(market):
    arena = TimeMachineArena()
    notes = arena.evolve(arena.run_simulation(market[:2000]), market[:2000])
    assert len(notes) == 5 and all(n.startswith("Generation 2: ") and "not enough price history" in n for n in notes)
    assert all(b.genome.generation == 2 and b.portfolio.total_fills == 0 for b in arena.bots)
    assert {b.portfolio_id: b.portfolio for b in arena.bots} == arena.broker.portfolios


def test_the_console_shows_every_generation(market, monkeypatch, capsys):
    asked = []
    monkeypatch.setattr(timemachine, "fetch_candles", lambda minutes, days: asked.append(days) or market[-1200:])
    ranking = timemachine.run(generations=2)
    shown = capsys.readouterr().out
    assert asked == [95] and len(ranking) == 5
    assert "Generation 1: replaying 1200 candles" in shown and "Generation 2: Aggressive" in shown and shown.count("fitness") == 10
    monkeypatch.setattr(timemachine, "fetch_candles", lambda minutes, days: [])
    with pytest.raises(SystemExit, match="No exchange returned past prices"):
        timemachine.run()


def test_quick_replay_agrees_with_the_backtest(market):
    """Evolution scores variants with the quick replay, so both must tell the same story."""
    arena = TimeMachineArena()
    arena.run_simulation(market)
    for bot in arena.bots:
        quick = backtest(bot.portfolio_id, Candles.of(market), bot.rule_genes)
        closed = bot.portfolio.closed_trades_count
        assert abs(len(quick) - closed) <= max(2, closed // 10), bot.portfolio_id
        if len(quick) >= 8:
            won = (quick[:, 1] > 0).mean() * 100
            real = bot.portfolio.win_count / closed * 100
            assert abs(won - real) <= 12, bot.portfolio_id


def test_quick_replay_counts_costs_and_takes_the_stop_first():
    genes = {"entry_level": 1.0, "stop_atr": 1.0, "exit_atr": 1.0}
    base = Candles.of(rows([100.0] * 400, DAY, wick=0.5))
    fake = signals.Rule(900, False, lambda b, h, g: (np.where(np.arange(len(b)) == 300, 1, 0), np.full(len(b), 1.0), np.full(len(b), 1.0), None), {})
    h, low = base.h.copy(), base.l.copy()
    h[305], low[305] = 102.0, 98.0  # one candle touches both
    old = RULES["comp_vwap"]
    RULES["comp_vwap"] = fake
    try:
        both = backtest("comp_vwap", Candles(900, base.t, base.o, h, low, base.c), genes)
        only_target = backtest("comp_vwap", Candles(900, base.t, base.o, h, base.l, base.c), genes)
    finally:
        RULES["comp_vwap"] = old
    cost = 2 * signals.SIDE_COST * 100.0
    assert both[0, 1] == pytest.approx(-1.0 - cost)
    assert only_target[0, 1] == pytest.approx(1.0 - cost)
