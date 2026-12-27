"""The simulated exchange and the rules every order has to keep."""
from decimal import Decimal as D
import logging

import pytest

from src.arena.broker_sim import KEPT_REJECTIONS, BrokerSim
from src.arena.order import ExecutionReason, OrderSide, OrderTicket, OrderType
from src.arena.portfolio import Portfolio
from src.arena.risk_guard import RiskGuard

BUY, SELL = OrderSide.BUY, OrderSide.SELL
MARKET, LIMIT, STOP = OrderType.MARKET, OrderType.LIMIT, OrderType.STOP_MARKET


def order(side, qty, price=None, kind=None, seat="p", **more) -> OrderTicket:
    kind = kind or (MARKET if price is None else LIMIT)
    more = {k: D(str(v)) if k in ("stop_loss", "take_profit") else v for k, v in more.items()}
    return OrderTicket(seat, "ETH/USD", side, kind, D(str(qty)), None if price is None else D(str(price)), timestamp=100.0, **more)


def exchange(price=2500, slippage="0", cash="100000.00", cap="0.8", leverage="1", seats=("p",)) -> BrokerSim:
    broker = BrokerSim(slippage_pct=D(slippage))
    for seat in seats:
        broker.register_portfolio(Portfolio(seat, seat, D(cash), leverage=D(leverage)), D(cap))
    tick(broker, price)
    return broker


def tick(broker, price, low=None, high=None, open=None, ts=101.0):
    given = {k: None if v is None else D(str(v)) for k, v in (("low", low), ("high", high), ("open_price", open))}
    return broker.on_tick(D(str(price)), timestamp=ts, **given)


# --- Filling -----------------------------------------------------------------------


def test_all_seats_trade_at_the_same_price():
    broker = exchange(seats=("one", "two"))
    fills = [broker.submit_order(order(side, 1, seat=seat)) for seat, side in (("one", BUY), ("two", SELL))]
    assert [f.price for f in fills] == [D("2500.00")] * 2 and [f.fill_seq for f in fills] == [1, 2]
    tick(broker, 2600)
    assert broker.portfolios["one"].unrealized_pnl == D("100.00") == -broker.portfolios["two"].unrealized_pnl


def test_market_orders_pay_slippage_and_limit_orders_do_not():
    broker = exchange(slippage="0.0002", seats=("one", "two"))
    assert D("2500") < broker.submit_order(order(BUY, "0.1", seat="one")).price < D("2502")
    assert D("2498") < broker.submit_order(order(SELL, "0.1", seat="two")).price < D("2500")
    broker = exchange(slippage="0.0002")
    assert broker.submit_order(order(BUY, 1, 2400)) is None
    assert tick(broker, 2395, low=2390, high=2405)[0].price == D("2400.00")


@pytest.mark.parametrize("wilder", [dict(qty=D("150")), dict(atr=D("60"))])
def test_large_orders_and_wild_markets_cost_more(wilder):
    broker = exchange(slippage="0.0002")
    calm = dict(side=BUY, order_type=MARKET, qty=D("1"), mid_price=D("2500"), atr=D("12"))
    assert broker.compute_execution_slippage(**{**calm, **wilder}) > broker.compute_execution_slippage(**calm) > D("2500")


def test_a_deeper_order_book_makes_large_orders_cheaper():
    ask = dict(side=BUY, order_type=MARKET, qty=D("100"), mid_price=D("2500"))
    assert BrokerSim(pool_depth=D("2000")).compute_execution_slippage(**ask) < BrokerSim().compute_execution_slippage(**ask)


@pytest.mark.parametrize("side, kind, price, near, reached", [
    (BUY, LIMIT, 2400, 2440, 2390), (SELL, LIMIT, 2600, 2560, 2610), (BUY, STOP, 2600, 2560, 2610), (SELL, STOP, 2400, 2440, 2390),
])
def test_an_order_waits_until_its_price_comes(side, kind, price, near, reached):
    broker = exchange()
    waiting = order(side, "0.1", price, kind)
    assert broker.submit_order(waiting) is None and waiting.order_id in broker.pending_orders and not broker.rejection_audit
    assert tick(broker, near) == []
    fills = tick(broker, near, low=min(near, reached), high=max(near, reached))
    assert [f.price for f in fills] == [D(price)] and not broker.pending_orders


def test_an_order_whose_price_is_already_there_fills_at_once():
    assert exchange().submit_order(order(SELL, "0.1", 2400)).price == D("2400.00")


def test_a_waiting_order_that_makes_no_sense_is_refused_at_once():
    """Not only when its price comes: the user would wait for nothing."""
    broker = exchange(cap="0.5")
    for bad, words in (
        (order(BUY, "0.1", 2400, stop_loss=2400), "stop-loss must be below"),
        (order(BUY, "0.1", 2600, STOP, stop_loss=2600), "stop-loss must be below"),
        (order(SELL, "0.1", 2600, take_profit=2650), "take-profit must be below"),
        (order(BUY, 25, 2400), "position cap"),
        (order(BUY, "NaN", 2400), "quantity"),
    ):
        assert broker.submit_order(bad) is None
        assert words in broker.rejection_audit[-1][1] and not broker.pending_orders


# --- Stops and targets ----------------------------------------------------------------


def opened(side, stop=None, target=None, **more) -> BrokerSim:
    broker = exchange(**more)
    levels = {k: v for k, v in (("stop_loss", stop), ("take_profit", target)) if v is not None}
    assert broker.submit_order(order(side, 1, **levels)) is not None
    return broker


@pytest.mark.parametrize("side, stop, target, bar, price, reason", [
    (BUY, 2450, 2600, dict(price=2510, low=2495, high=2620, open=2505), "2600.00", "TAKE_PROFIT"),
    (BUY, 2450, 2600, dict(price=2460, low=2440, high=2620, open=2505), "2450.00", "STOP_LOSS"),  # touched both: the loss counts
    (SELL, 2550, 2400, dict(price=2490, low=2390, high=2510, open=2495), "2400.00", "TAKE_PROFIT"),
    (SELL, 2550, 2400, dict(price=2540, low=2390, high=2560, open=2495), "2550.00", "STOP_LOSS"),
    (BUY, 2450, None, dict(price=2435, low=2430, high=2450, open=2440), "2440.00", "STOP_LOSS"),  # jumped over the stop
    (SELL, 2550, None, dict(price=2565, low=2560, high=2570, open=2562), "2562.00", "STOP_LOSS"),
    (BUY, 2450, 2600, dict(price=2620, low=2610, high=2630, open=2615), "2615.00", "TAKE_PROFIT"),  # jumped over the target
])
def test_stop_and_target_fill_where_the_price_was(side, stop, target, bar, price, reason):
    broker = opened(side, stop, target)
    fills = tick(broker, **bar)
    assert [(f.price, f.reason) for f in fills] == [(D(price), ExecutionReason(reason))]
    assert not broker.portfolios["p"].direction and not broker.active_stops and not broker.active_targets


def test_a_target_pays_slippage_like_a_stop():
    fill, = tick(opened(BUY, target=2600, slippage="0.0002"), 2510, low=2495, high=2620, open=2505)
    assert D("2598") < fill.price < D("2600")


def test_a_stop_that_kept_a_gain_is_called_a_trailing_stop():
    broker = opened(BUY, 2450)
    broker.set_exit("p", D("2520"), 101.0)
    assert tick(broker, 2515)[0].reason == ExecutionReason.TRAILING_STOP


def test_stop_and_target_follow_the_size_of_the_position():
    broker = opened(BUY, 2450, 2600)
    broker.submit_order(order(BUY, 1))
    assert (broker.active_stops["p"].qty, broker.active_stops["p"].price) == (D("2.0000"), D("2450.00"))
    broker.submit_order(order(SELL, "1.5"))
    assert broker.active_targets["p"].qty == D("0.5000")
    broker.submit_order(order(SELL, "0.5"))
    assert not broker.active_stops and not broker.active_targets
    broker.submit_order(order(SELL, 1))
    assert "p" not in broker.active_stops  # those of the old position do not come back


def test_waiting_exits_end_with_the_position():
    broker = opened(BUY)
    broker.submit_order(order(SELL, 1, 2700, reason=ExecutionReason.SIGNAL_EXIT))
    broker.submit_order(order(SELL, 1))
    assert not broker.pending_orders  # or it would open a short later


# --- Losses --------------------------------------------------------------------------------


def test_a_loss_of_15_percent_ends_trading():
    broker = exchange(cap="0.5")
    p = broker.portfolios["p"]
    broker.submit_order(order(BUY, 20))
    broker.submit_order(order(SELL, 20, 2900))
    fill, = tick(broker, 1700, low=1700, high=2500)
    assert (fill.reason, fill.side, p.is_circuit_breaker_tripped) == (ExecutionReason.CIRCUIT_BREAKER, SELL, True)
    assert not p.direction and not broker.pending_orders and p.max_drawdown_pct >= D("15")
    assert broker.submit_order(order(BUY, 1)) is None and "circuit breaker" in broker.rejection_audit[-1][1]


def test_a_stopped_seat_can_still_close():
    broker = opened(BUY)
    broker.portfolios["p"].is_circuit_breaker_tripped = True
    assert broker.submit_order(order(SELL, 1)) is not None


def test_a_crash_does_not_buy_into_itself():
    """The breaker takes the waiting orders away before the price reaches them."""
    broker = exchange(cap="0.8")
    broker.submit_order(order(BUY, 20))
    broker.submit_order(order(BUY, 5, 2000))
    assert [f.reason for f in tick(broker, 1700)] == [ExecutionReason.CIRCUIT_BREAKER]


@pytest.mark.parametrize("side, bar, price", [
    (BUY, dict(price=1700, low=1700, high=2500, open=2490), "1750.00"),  # 3x: 90% of the margin of 833.33 are gone after 750
    (SELL, dict(price=3300, low=2500, high=3300, open=2510), "3250.00"),
    (BUY, dict(price=1500, low=1500, high=1650, open=1600), "1600.00"),  # opened below that price already
])
def test_a_position_that_used_up_its_margin_is_liquidated(side, bar, price):
    broker = exchange(cash="3000.00", cap="0.9", leverage="3")
    p = broker.portfolios["p"]
    broker.submit_order(order(side, 1))
    assert [(f.reason, f.price) for f in tick(broker, **bar)] == [(ExecutionReason.LIQUIDATION, D(price))]
    assert not p.direction and p.is_circuit_breaker_tripped


@pytest.mark.parametrize("stop, reason, price", [(1900, "STOP_LOSS", "1900.00"), (1740, "LIQUIDATION", "1750.00")])
def test_whichever_comes_first_ends_the_position(stop, reason, price):
    broker = exchange(cash="3000.00", cap="0.9", leverage="3")
    broker.submit_order(order(BUY, 1, stop_loss=stop))
    assert [(f.reason, f.price) for f in tick(broker, 1700, low=1700, high=2500, open=2490)] == [(ExecutionReason(reason), D(price))]


def test_a_position_paid_in_full_cannot_be_liquidated():
    broker = opened(BUY, cash="3000.00", cap="0.9")
    assert [f.reason for f in tick(broker, 300)] == [ExecutionReason.CIRCUIT_BREAKER]


# --- What is refused ----------------------------------------------------------------------------


@pytest.mark.parametrize("ticket, words", [
    (order(BUY, 0), "quantity"), (order(BUY, "0.00001"), "quantity"), (order(BUY, "NaN"), "quantity"),
    (order(BUY, 1, stop_loss="NaN"), "Stop-loss"), (order(BUY, 1, take_profit=0), "Take-profit"),
    (order(BUY, 1, stop_loss=2600), "Long stop-loss must be below"), (order(SELL, 1, stop_loss=2400), "Short stop-loss must be above"),
    (order(BUY, 1, take_profit=2400), "Long take-profit must be above"), (order(SELL, 1, take_profit=2600), "Short take-profit must be below"),
    (order(BUY, 1, kind=LIMIT), "explicit price"),
    (order(BUY, 84), "position cap"),  # three times the leverage does not allow three times the position
])
def test_nonsense_is_refused_and_changes_nothing(ticket, words):
    broker = exchange(cap="0.7", leverage="3")
    assert broker.submit_order(ticket) is None
    assert words in broker.rejection_audit[-1][1]
    assert broker.portfolios["p"].cash == D("100000.00")


def test_nobody_closes_more_than_there_is_or_spends_more_than_the_cash():
    broker = opened(BUY)
    p = broker.portfolios["p"]
    assert "Overclosing" in RiskGuard.validate_order(order(SELL, 2), p, D("0.8"), D("2500"))[1]
    broker.submit_order(order(SELL, 1))
    broker.submit_order(order(SELL, 1))
    assert "Overcovering" in RiskGuard.validate_order(order(BUY, 2), p, D("0.8"), D("2500"))[1]
    assert "Insufficient margin" in RiskGuard.validate_order(order(SELL, 100), p, D("5"), D("2500"))[1]


def test_an_account_that_cannot_book_a_trade_does_not_stop_the_others(monkeypatch, caplog):
    broker = exchange(seats=("one", "two"))
    for seat in ("one", "two"):
        broker.submit_order(order(BUY, 1, seat=seat, stop_loss=2450))

    def fail(fill):
        raise ValueError("Insufficient cash in one")

    monkeypatch.setattr(broker.portfolios["one"], "apply_fill", fail)
    with caplog.at_level(logging.WARNING):
        fills = tick(broker, 2440)
    assert [f.portfolio_id for f in fills] == ["two"]
    assert "Insufficient cash in one" in broker.rejection_audit[-1][1] and "Insufficient cash" in caplog.text


def test_the_lists_do_not_grow_forever_and_numbers_never_repeat():
    broker = exchange()
    for _ in range(KEPT_REJECTIONS + 20):
        broker.submit_order(order(BUY, 0))
    assert len(broker.rejection_audit) == KEPT_REJECTIONS
    broker.reset_seq(40)
    assert broker.submit_order(order(BUY, 1)).fill_seq == 41
    broker.reset_seq(3)
    assert broker.submit_order(order(SELL, 1)).fill_seq == 42
    with pytest.raises(KeyError):
        broker.submit_order(order(BUY, 1, seat="nobody"))


def test_a_price_that_is_none_changes_nothing():
    broker = opened(BUY, 2450)
    for bad in ("NaN", "0", "-1"):
        assert broker.on_tick(D(bad)) == []
    assert broker.current_price == D("2500")
