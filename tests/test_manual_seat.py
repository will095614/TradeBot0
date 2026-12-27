"""The sixth seat: the user trades by hand on the same simulated exchange as the bots."""
from decimal import Decimal as D

import pytest

from src.data.live_engine import LiveArenaEngine
from trading_helpers import DAY


@pytest.fixture
def engine():
    engine = LiveArenaEngine()
    engine.market_online = engine.live_orders_enabled = True
    engine.now = DAY
    tick(engine, 3000)
    yield engine
    engine.stop()


def last_fill(engine):
    return engine.broker.execution_audit[-1]


def tick(engine, price, high=None, low=None):
    """One second of live trading, without the bots opening anything."""
    price = D(str(price))
    engine.now += 1
    engine._trade_tick(price, D(str(high or price)), D(str(low or price)), price, engine.now)


def order(side=1, qty=10, **more):
    return {"side": side, "qty": qty, "leverage": 2, **more}


def test_market_order_with_stop_and_target(engine):
    assert engine.trade_by_hand("open", order=order(stop=2950, target=3100)) == {"ok": True, "waiting": False}
    p = engine.you.portfolio
    assert p.position_qty == D("10.0000") and p.direction == 1
    fill = last_fill(engine)
    assert fill.price > D("3000")  # buying costs the spread and slippage, like for the bots
    assert p.cash == D("100000.00") - p.margin_locked - fill.fee
    assert p.margin_locked == (fill.price * 10 / 2).quantize(D("0.01"))
    assert engine.broker.active_stops["you"].price == D("2950.00")
    assert engine.broker.active_targets["you"].price == D("3100.00")


def test_a_crash_through_the_stop_closes_at_the_worse_price(engine):
    engine.trade_by_hand("open", order=order(stop=2950))
    tick(engine, 2700)  # jumps far below the stop within one second
    p = engine.you.portfolio
    assert p.position_qty == 0 and "you" not in engine.broker.active_stops
    assert last_fill(engine).price < D("2701")
    assert p.realized_pnl < D("-2900") and p.loss_count == 1
    assert "you" not in engine.position_entry_ts


def test_short_reaches_its_target(engine):
    engine.trade_by_hand("open", order=order(side=-1, stop=3060, target=2900))
    tick(engine, 2905, low=2899)
    p = engine.you.portfolio
    assert p.position_qty == 0 and p.win_count == 1
    assert D("900") < p.realized_pnl < D("1000")  # 100 dollars on 10 ETH, less fees and slippage


def test_limit_order_waits_then_fills_at_its_price(engine):
    result = engine.trade_by_hand("open", order=order(limit=2980, stop=2940, target=3050))
    assert result == {"ok": True, "waiting": True}
    assert engine.you.portfolio.direction == 0
    tick(engine, 2990)
    assert engine.you.portfolio.direction == 0
    tick(engine, 2985, low=2979)
    assert last_fill(engine).price == D("2980.00")
    assert engine.you.waiting(engine.broker) is None
    assert engine.broker.active_stops["you"].price == D("2940.00")
    assert engine.position_entry_ts["you"] == engine.now


def test_a_limit_the_price_has_already_passed_gets_the_better_price(engine):
    assert engine.trade_by_hand("open", order=order(limit=3050))["waiting"] is False
    assert last_fill(engine).price < D("3010")


def test_new_limit_takes_the_place_of_the_old_one_and_can_be_cancelled(engine):
    engine.trade_by_hand("open", order=order(limit=2980))
    engine.trade_by_hand("open", order=order(limit=2970, qty=5))
    assert [t.price for t in engine.broker.pending_orders.values()] == [D("2970.00")]
    assert engine.trade_by_hand("cancel") == {"ok": True, "waiting": False}
    assert not engine.broker.pending_orders


def test_closing_a_part_keeps_the_rest_protected(engine):
    engine.trade_by_hand("open", order=order(stop=2950, target=3100))
    entered = engine.position_entry_ts["you"]
    assert engine.trade_by_hand("close", percent=25)["ok"]
    assert engine.you.portfolio.position_qty == D("7.5000")
    assert engine.broker.active_stops["you"].qty == D("7.5000")
    assert engine.position_entry_ts["you"] == entered
    assert engine.trade_by_hand("close", percent=100)["ok"]
    assert engine.you.portfolio.position_qty == 0


def test_stop_and_target_can_be_moved_and_removed(engine):
    engine.trade_by_hand("open", order=order(stop=2950, target=3100))
    assert engine.trade_by_hand("levels", stop=2990, target=None)["ok"]
    assert engine.broker.active_stops["you"].price == D("2990.00")
    assert "you" not in engine.broker.active_targets
    tick(engine, 2989)
    assert engine.you.portfolio.position_qty == 0


@pytest.mark.parametrize("action, details, words", [
    ("open", {"order": order(qty=0)}, "size above zero"),
    ("open", {"order": order(qty="nan")}, "size above zero"),
    ("open", {"order": order(qty=24)}, "70% of your equity"),
    ("open", {"order": order(leverage=4)}, "up to 3x"),
    ("open", {"order": order(stop=3010)}, "stop has to be below"),
    ("open", {"order": order(side=-1, stop=2990)}, "stop has to be above"),
    ("open", {"order": order(target=2990)}, "target has to be above"),
    ("open", {"order": order(limit=2980, stop=2985)}, "stop has to be below"),
    ("close", {"percent": 50}, "no open position"),
    ("levels", {"stop": 2900, "target": None}, "no open position"),
])
def test_refused_orders_say_why_and_change_nothing(engine, action, details, words):
    result = engine.trade_by_hand(action, **details)
    assert result["ok"] is False and words in result["error"]
    assert engine.you.portfolio.cash == D("100000.00") and not engine.broker.pending_orders


def test_a_refused_order_keeps_the_waiting_one(engine):
    engine.trade_by_hand("open", order=order(limit=2980))
    assert not engine.trade_by_hand("open", order=order(limit=2970, qty=50))["ok"]
    assert [t.price for t in engine.broker.pending_orders.values()] == [D("2980.00")]


def test_no_orders_without_live_prices(engine):
    engine.market_online = False
    assert "no live price" in engine.trade_by_hand("open", order=order())["error"]
    engine.market_online, engine.paused = True, True
    assert "paused" in engine.trade_by_hand("open", order=order())["error"]


def test_the_seat_stops_after_a_15_percent_loss(engine):
    engine.trade_by_hand("open", order={"side": 1, "qty": 23, "leverage": 3})
    tick(engine, 2300)  # 23 ETH lose about 16,000 dollars
    assert engine.you.portfolio.is_circuit_breaker_tripped
    assert engine.you.portfolio.position_qty == 0
    assert "15% loss" in engine.trade_by_hand("open", order=order(qty=1))["error"]


def test_bots_are_ranked_and_evolved_without_the_user(engine):
    engine.trade_by_hand("open", order=order())
    engine.trade_by_hand("close", percent=100)
    assert engine.closed_since_evolve == 0
    assert "you" not in [s["id"] for s in engine.state["strategies"]] and len(engine.state["strategies"]) == 5
    generation, leverage = engine.you.genome.generation, engine.you.genome.leverage
    engine._evolve()
    assert (engine.you.genome.generation, engine.you.genome.leverage) == (generation, leverage) and engine.generation == 2


def test_the_page_sees_the_seat_and_its_waiting_order(engine):
    engine.trade_by_hand("open", order=order(limit=2980, stop=2940))
    you = engine.state["you"]
    assert you["order"] == {"side": 1, "qty": 10.0, "price": 2980.0, "stop_loss": 2940.0, "take_profit": None, "leverage": 2.0, "placed_at": you["order"]["placed_at"]}
    assert you["side"] == 0 and you["entry_price"] is None and you["opened_at"] is None
    tick(engine, 2980)
    engine._harvest_fills()
    engine.publish()
    you, fill = engine.state["you"], engine.state["fills"][0]
    assert you["order"] is None and you["side"] == 1 and you["stop_loss"] == 2940.0
    assert you["opened_at"] == engine.now and you["equity"] < 100000
    assert fill["seat"] == "you" and fill["ts"] == engine.now and fill["is_entry"]
