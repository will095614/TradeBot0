"""Going on after a restart: nothing is lost, and a damaged session changes nothing."""
from copy import deepcopy
from decimal import Decimal as D
import json
import time

import pytest

from src.data import session_codec
from src.data.live_engine import LiveArenaEngine
from src.data.persistence import ArenaStorage
from trading_helpers import open_all, quote


@pytest.fixture
def engine():
    """An arena in the middle of a session: open positions on both sides, a waiting order, closed trades."""
    engine = LiveArenaEngine()
    engine.is_bootstrapped = engine.live_orders_enabled = True
    now = time.time()
    engine._hear(quote(3000, now))
    engine._step(now)
    open_all(engine, 3000, now)
    engine._close_position(engine.bot("comp_agg"), now)
    by_hand = {"side": -1, "qty": 4, "leverage": 3, "stop": 3100, "target": 2800}
    assert engine.trade_by_hand("open", order=by_hand)["ok"] and engine.trade_by_hand("close", percent=50)["ok"]
    engine._evolve()
    engine.set_auto_evolve_interval(7200)
    engine.toggle_auto_evolve()
    engine.evolve_clock, engine.closed_since_evolve = 1234.0, 7
    yield engine
    engine.stop()


def restarted(engine) -> LiveArenaEngine:
    assert engine.save_session_state()
    engine.stop()
    return LiveArenaEngine()


def what_counts(engine):
    accounts = {seat.portfolio_id: {k: v for k, v in vars(seat.portfolio).items() if k != "metrics_cache"} for seat in engine.seats}
    trail = {seat.portfolio_id: (seat.genome, seat.trail_distance, seat.best_price) for seat in engine.seats}
    broker = engine.broker
    return accounts, trail, broker.active_stops, broker.active_targets, broker.pending_orders, engine.position_entry_ts, engine.fill_records, engine.evolution_events


def test_everything_is_as_it_was(engine):
    before = deepcopy(what_counts(engine))
    again = restarted(engine)
    try:
        for now, then in zip(what_counts(again), before):
            assert now == then
        assert (again.auto_evolve_enabled, again.auto_evolve_interval_sec, again.evolve_clock, again.closed_since_evolve) == (False, 7200, 1234.0, 7)
        assert again.generation == 2 and again.broker.last_seq == engine.broker.last_seq
        shown, was = again.state, engine.state
        assert [s["equity"] for s in shown["strategies"]] == [s["equity"] for s in was["strategies"]] and shown["fills"] == was["fills"]
        assert not again.live_orders_enabled  # trading waits for the page
    finally:
        again.stop()


def test_a_waiting_order_goes_on_waiting(engine):
    engine.trade_by_hand("close", percent=100)
    engine.trade_by_hand("open", order={"side": 1, "qty": 10, "limit": 2980, "stop": 2940})
    again = restarted(engine)
    order = again.you.waiting(again.broker)
    assert (order.price, order.stop_loss, order.take_profit, order.qty) == (D("2980.00"), D("2940.00"), None, D("10.0000"))
    again.stop()


def test_a_stop_still_works_after_the_restart(engine):
    again = restarted(engine)
    again.is_bootstrapped = again.live_orders_enabled = True
    now = time.time() + 5
    again._hear(quote(3200, now))
    again._step(now)
    assert not again.you.portfolio.direction and again.fill_records[-1].reason.value in ("STOP_LOSS", "TAKE_PROFIT")
    again.stop()


def version_3_4() -> dict:
    """A session as version 3.4.0 saved it: a long that is protected by a stop, and a limit order's worth of history."""
    now = 1_796_600_000.0
    order = {"order_id": "abc", "portfolio_id": "comp_cons", "symbol": "ETH/USD", "side": "SELL", "order_type": "STOP_MARKET", "qty": "7.0000",
             "price": "2950.00", "stop_loss": None, "take_profit": None, "reason": "STOP_LOSS", "timestamp": now}
    fill = {"order_id": "abd", "portfolio_id": "comp_cons", "symbol": "ETH/USD", "side": "BUY", "qty": "7.0000", "price": "3000.00", "fee": "10.50",
            "timestamp": now, "realized_pnl": "0.00", "reason": "SIGNAL_ENTRY", "fill_seq": 41, "entry_price": None, "position_side": "LONG"}
    genome = {"position_ratio": "0.99", "risk_per_trade_pct": "0.09", "stop_loss_pct": "0.01", "take_profit_pct": None, "atr_risk_pct": "0.01", "atr_stop_mult": "9",
              "atr_target_mult": "3", "trailing_trigger_pct": "0.01", "trailing_distance_pct": "0.01", "cooldown_bars": 3, "generation": 12, "leverage_enabled": True,
              "leverage": "5.0", "news_sensitivity": 1.0}
    flat = {"initial_cash": "100000.00", "cash": "101000.00", "position_qty": "0.0000", "position_side": "FLAT", "avg_entry_price": "0.00", "open_position_entry_fee": "0.00",
            "margin_locked": "0.00", "current_market_price": "3000.00", "realized_pnl": "1000.00", "total_fees_paid": "50.00", "gross_profit": "1000.00", "gross_loss": "0.00",
            "win_count": 3, "loss_count": 1, "breakeven_count": 0, "peak_equity": "101000.00", "max_drawdown_pct": "0.40", "is_circuit_breaker_tripped": False,
            "trade_history_total": 8, "trade_history_truncated": False, "total_fills": 8, "trade_history": [fill], "equity_history": [[now - 1, "101000.00"], [now, "101000.00"]],
            "genome": genome}
    seats = [{**flat, "portfolio_id": pid, "name": pid} for pid in ("comp_agg", "comp_cons", "comp_trail", "comp_orb", "comp_vwap")]
    seats[1].update(cash="79989.50", position_qty="7.0000", position_side="LONG", avg_entry_price="3000.00", open_position_entry_fee="10.50", margin_locked="21000.00")
    seats[2]["trailing_state"] = {"highest_price_since_entry": "0", "lowest_price_since_entry": "0", "trailing_active": False}
    return {
        "schema_version": 2, "symbol": "ETH/USD", "saved_at": now, "generation": 12, "live_start_ts": now - 60, "live_fill_seq_offset": 0, "live_chop_gate_blocked": 3,
        "closed_trades_since_evolve": 4, "last_evolve_ts": now - 600, "auto_evolve_disabled_ts": None, "tv_champion": {"strategy_id": "comp_agg"}, "strategy_telemetry": {},
        "evolution_events": [{"ts": now, "time": "12:00", "from_gen": 11, "to_gen": 12, "trigger": "auto", "leader_roi_pct": 1.0, "summary": "All kept"}, {"broken": 1}],
        "fill_records": [fill], "broker_execution_audit": [fill], "auto_evolve_interval_sec": 3600, "auto_evolve_enabled": True, "cadence_sec": 1.0, "live_orders_enabled": True,
        "active_stops": {"comp_cons": order}, "active_targets": {}, "pending_orders": {}, "orb_state": {"high": "0.00", "low": "0.00", "frozen": False, "day": None},
        "position_entry_ts": {"comp_cons": now}, "competitors": seats,
    }


def test_a_session_of_version_3_goes_on():
    """Accounts, positions and generations are taken over. The settings are not: the bots had other rules then."""
    storage = ArenaStorage()
    storage.save_session_snapshot(version_3_4())
    storage.close()
    engine = LiveArenaEngine()
    holding = engine.bot("comp_cons").portfolio
    assert (holding.position_qty, holding.direction, holding.cash, holding.leverage) == (D("7.0000"), 1, D("79989.50"), D("1.0"))
    assert engine.broker.active_stops["comp_cons"].price == D("2950.00") and engine.position_entry_ts == {"comp_cons": 1_796_600_000.0}
    assert engine.bot("comp_agg").portfolio.total_equity == D("101000.00") and engine.you.portfolio.total_equity == D("100000.00")
    assert engine.generation == 12 and engine.broker.last_seq == 41 and engine.auto_evolve_interval_sec == 3600
    assert engine.state["evolution"]["events"] == [{"ts": 1_796_600_000.0, "to_gen": 12, "summary": "All kept"}]
    for bot in engine.bots:
        assert {**vars(bot.genome), "generation": 1} == vars(bot.GENOME)
    engine.is_bootstrapped = engine.live_orders_enabled = True
    now = time.time()
    engine._hear(quote(2900, now))
    engine._step(now)
    assert not holding.direction and engine.fill_records[-1].reason.value == "STOP_LOSS" and engine.fill_records[-1].fill_seq == 42
    engine.stop(save=True)
    again = LiveArenaEngine()
    assert again.bot("comp_cons").portfolio.cash == holding.cash and again.generation == 12
    again.stop()


@pytest.mark.parametrize("damage", [
    lambda s: s.pop("competitors"),
    lambda s: s["competitors"][1].update(cash="NaN"),
    lambda s: s["competitors"][1].update(position_qty="-5"),
    lambda s: s["competitors"][1].update(position_side="SIDEWAYS"),
    lambda s: s["competitors"][1].update(win_count="many"),
    lambda s: s["position_entry_ts"].update(comp_cons="yesterday"),
    lambda s: s.update(competitors="none"),
    lambda s: s.update(evolve_clock_sec="NaN"),
])
def test_a_damaged_session_changes_nothing(engine, damage):
    snapshot = json.loads(json.dumps(session_codec.snapshot_of(engine)))
    damage(snapshot)
    fresh = LiveArenaEngine()
    before = deepcopy(what_counts(fresh))
    assert session_codec.restore(fresh, snapshot) is False
    assert all(now == then for now, then in zip(what_counts(fresh), before))
    fresh.stop()


@pytest.mark.parametrize("damage, gone", [
    (lambda s: s["active_stops"]["comp_cons"].update(price="NaN"), "active_stops"),
    (lambda s: s["active_targets"]["comp_cons"].pop("qty"), "active_targets"),
])
def test_one_damaged_order_does_not_take_the_others_with_it(engine, damage, gone):
    snapshot = json.loads(json.dumps(session_codec.snapshot_of(engine)))
    damage(snapshot)
    fresh = LiveArenaEngine()
    assert session_codec.restore(fresh, snapshot)
    left = getattr(fresh.broker, gone)
    assert "comp_cons" not in left and "comp_orb" in left and "you" in left
    fresh.stop()


def test_an_unreadable_session_starts_a_new_one(engine, caplog):
    engine.save_session_state()
    engine.storage._run(lambda db: db.execute("UPDATE session_snapshot SET data = '{broken'"))
    engine.stop()
    fresh = LiveArenaEngine()
    assert fresh.generation == 1 and all(seat.portfolio.total_equity == D("100000.00") for seat in fresh.seats)
    assert fresh.broker.last_seq == engine.broker.last_seq  # the trades themselves are not lost
    fresh.stop()


def test_closing_without_saving_puts_the_old_session_back(engine):
    again = restarted(engine)
    kept = again.storage.load_session_snapshot()
    again.is_bootstrapped = again.live_orders_enabled = True
    again.reset_accounts()
    assert again.save_session_state()
    again.stop()
    again.discard_session_progress()
    last = LiveArenaEngine()
    assert last._launch_snapshot == kept and last.you.portfolio.direction == -1
    last.stop()


def test_closing_a_first_run_without_saving_leaves_no_session():
    engine = LiveArenaEngine()
    engine.save_session_state()
    engine.stop()
    engine.discard_session_progress()
    assert LiveArenaEngine()._launch_snapshot is None


def test_a_long_session_stays_small(engine):
    curve = [(float(i * 900), D("100000.00") + i) for i in range(5000)]
    for seat in engine.seats:
        seat.portfolio.equity_history = list(curve)
    snapshot = session_codec.snapshot_of(engine)
    assert all(len(seat["equity_history"]) == session_codec.SAVED_POINTS for seat in snapshot["competitors"])
    assert snapshot["competitors"][0]["equity_history"][-1] == [curve[-1][0], str(curve[-1][1])]
    assert len(json.dumps(snapshot)) < 400_000
