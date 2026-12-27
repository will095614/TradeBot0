"""What the page is told: complete, safe for JSON, small, and only what changed."""
from decimal import Decimal as D
import copy
import json
import time

import pytest

from src.arena.order import ExecutionReason, FillEvent, OrderSide, PositionSide
from src.data.live_engine import LiveArenaEngine
from src.gui.view_model import CURVE_POINTS, SHOWN_FILLS, Publisher
from trading_helpers import made_up_market, open_all, rows


@pytest.fixture
def engine():
    engine = LiveArenaEngine()
    yield engine
    engine.stop()


def _candle(i: int, close: float = 3000.0) -> dict:
    return {"t": 60.0 * i, "o": 3000.0, "h": 3010.0, "l": 2990.0, "c": close}


def _state(**changes) -> dict:
    return {
        "paused": False,
        "strategies": [{"id": "comp_agg", "equity": 100000.0}],
        "candles": [_candle(i) for i in range(150)],
        "candles_5m": [_candle(i) for i in range(20)],
        "candles_15m": [],
        "fills": [{"seq": 9 - i} for i in range(5)],
        "events": [{"id": "e1", "headline": "One"}, {"id": "e2", "headline": "Two"}],
        **changes,
    }


# --- Only what changed ------------------------------------------------------------


def test_what_the_page_has_already_is_left_out():
    publisher, state = Publisher(), _state()
    assert publisher.delta(state) == state
    second = publisher.delta(copy.deepcopy(state))
    assert second == {
        "paused": False, "strategies": state["strategies"], "candles_15m": [],
        "running": {"candles": state["candles"][-1], "candles_5m": state["candles_5m"][-1]},
    }
    assert publisher.delta(state, force_full=True) == state


@pytest.mark.parametrize("name, change", [
    ("candles", lambda s: s["candles"][-2].update(h=3050.0)),
    ("candles", lambda s: s["candles"].append(_candle(150))),
    ("candles", lambda s: s.update(candles=[])),
    ("candles_5m", lambda s: s["candles_5m"].pop(0)),
    ("fills", lambda s: s["fills"].insert(0, {"seq": 10})),
    ("events", lambda s: s["events"][0].update(headline="Other")),
])
def test_a_changed_list_is_sent_again(name, change):
    publisher, state = Publisher(), _state()
    publisher.delta(state)
    changed = copy.deepcopy(state)
    change(changed)
    sent = publisher.delta(changed)
    assert sent[name] == changed[name]
    assert {"candles", "candles_5m", "fills", "events"} & sent.keys() == {name}


def test_of_a_chart_only_the_running_candle_moves():
    publisher, state = Publisher(), _state()
    publisher.delta(state)
    changed = copy.deepcopy(state)
    changed["candles"][-1].update(c=3001.0, h=3011.0)
    sent = publisher.delta(changed)
    assert sent["running"]["candles"] == changed["candles"][-1] and "candles" not in sent


def test_the_page_gets_the_whole_picture_from_the_pieces(engine):
    """Puts the answers together as app.js does, and compares with the state."""
    publisher, page = Publisher(), {}
    engine.book.load_minutes(rows([3000.0 + i % 9 for i in range(300)], time.time() // 60 * 60 - 299 * 60, step=60))
    for second in range(150):
        engine.book.tick(time.time() + second, 3000, 3001 + second, 2999, 3000)
        if second == 70:
            open_all(engine, "3500.00", 1700000000.0)
            engine._harvest_fills()
        engine.publish()
        answer = publisher.delta(engine.state)
        for name, candle in answer.pop("running", {}).items():
            page[name] = [*page[name][:-1], candle]
        page.update(answer)
        assert page == engine.state


# --- The state itself -----------------------------------------------------------------


def test_the_state_is_small_and_safe_for_json(engine):
    engine.book.load_minutes(rows([3000.0 + i % 9 for i in range(1440)], 1700006400.0, step=60))
    engine.book.load_quarters(made_up_market(days=5), 9e12)
    open_all(engine, "3500.00", 1700000000.0)
    for bot in engine.bots:
        engine._close_position(bot, 1700000001.0)
    engine._harvest_fills()
    engine.fill_records *= 9
    for seat in engine.seats:
        seat.portfolio.equity_history = [(1700000000.0 + i, D("100000") + i) for i in range(500)]
    engine.book.rsi = float("nan")
    engine.publish()
    state = engine.state
    assert len(json.dumps(state, allow_nan=False)) < 75_000 and state["market"]["rsi"] == 50.0
    assert len(state["fills"]) == SHOWN_FILLS and all(len(s["curve"]) == CURVE_POINTS and s["curve"][-1] == 100499.0 for s in state["strategies"])
    publisher = Publisher()
    publisher.delta(state)
    engine.publish()
    assert len(json.dumps(publisher.delta(engine.state))) < 13_000  # what is sent every second


def test_a_published_state_is_never_changed_later(engine):
    engine.book.load_minutes(rows([3000.0] * 30, 1700006400.0, step=60))
    engine.publish()
    state, before = engine.state, copy.deepcopy(engine.state)
    engine.book.tick(1700006400.0 + 29 * 60 + 5, 3000, 3300, 2900, 3200)
    open_all(engine, "3500.00", 1700000000.0)
    engine._harvest_fills()
    engine._evolve()
    engine.toggle_pause()
    assert state == before and engine.state != before


def _fill(pid: str, side: OrderSide, position: PositionSide, ts: float, pnl: str = "0", reason=ExecutionReason.SIGNAL_ENTRY) -> FillEvent:
    return FillEvent("o", pid, "ETH/USD", side, D("1"), D("3000"), D("1.5"), ts, D(pnl), reason, 1, position_side=position)


def test_trades_say_what_happened(engine):
    now = time.time()
    engine.fill_records = [
        _fill("comp_orb", OrderSide.SELL, PositionSide.SHORT, now - 7200),
        _fill("comp_orb", OrderSide.SELL, PositionSide.SHORT, now - 300),
        _fill("comp_orb", OrderSide.BUY, PositionSide.SHORT, now - 50, "12.5", ExecutionReason.TAKE_PROFIT),
        _fill("you", OrderSide.BUY, PositionSide.LONG, now),
    ]
    engine.publish()
    assert [(f["seat"], f["is_entry"], f["side"], f["pnl"], f["reason"]) for f in engine.state["fills"][:3]] == [
        ("you", True, 1, None, "Strategy Signal"), ("comp_orb", False, -1, 12.5, "Take Profit"), ("comp_orb", True, -1, None, "Strategy Signal"),
    ]
    assert {seat: (len(steps), sum(steps)) for seat, steps in engine.state["activity"].items()} == {"comp_orb": (12, 2), "you": (12, 1)}
    assert engine.state["activity"]["you"][-1] == 1


def test_every_bot_shows_the_settings_it_trades_with(engine):
    settings = {s["id"]: s["settings"] for s in engine.state["strategies"]}
    assert set(settings) == {bot.portfolio_id for bot in engine.bots}
    assert (settings["comp_agg"]["leverage"], settings["comp_agg"]["position_ratio_pct"]) == (3.0, 70.0)
    for bot in engine.bots:
        shown = settings[bot.portfolio_id]
        assert len(shown) == 2 + len(bot.rule_genes) and {round(v, 3) for v in bot.rule_genes.values()} <= set(shown.values())


def test_the_next_evolution_counts_seconds_and_trades(engine):
    engine.evolve_clock, engine.closed_since_evolve = 600.0, 29
    engine.publish()
    assert (engine.state["evolution"]["next_sec"], engine.state["evolution"]["next_trades"]) == (21000, 1)


def test_leverage_used_is_the_bots_share_of_equity(engine):
    assert engine.state["market"]["leverage_used"] == 0.0
    open_all(engine, "3500.00", 1700000000.0)
    engine.trade_by_hand("open", order={"side": 1, "qty": 5})
    engine.publish()
    used = sum(float(b.portfolio.position_qty) * 3500.0 for b in engine.bots) / sum(float(b.portfolio.total_equity) for b in engine.bots)
    assert engine.state["market"]["leverage_used"] == pytest.approx(used, abs=1e-3)
