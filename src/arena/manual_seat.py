"""The sixth seat: the user trades by hand, on the same simulated exchange as the bots.

Same fee, slippage, position cap and 15% loss limit as the bots. One position at a time,
opened by a market or limit order, with an optional stop and target.
"""
from __future__ import annotations

from dataclasses import replace
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Optional
import logging

from src.arena.broker_sim import BrokerSim
from src.arena.order import ExecutionReason, FillEvent, OrderSide, OrderTicket, OrderType
from src.arena.portfolio import PRECISION_CASH, PRECISION_CRYPTO, ZERO, Portfolio, coins
from src.arena.risk_guard import CAP_ROOM
from src.competitors.base import CompetitorGenome

logger = logging.getLogger(__name__)

SEAT_ID = "you"
MAX_LEVERAGE = Decimal("3")
POSITION_CAP = Decimal("0.70")


class OrderRefused(ValueError):
    """Why an order was not taken, in words for the user."""


def _number(value: Any, name: str, step: Decimal, rounding: str = ROUND_HALF_UP) -> Decimal:
    """A positive number from the page, rounded to the step the exchange uses."""
    try:
        number = Decimal(str(value))
        rounded = number.quantize(step, rounding=rounding) if number.is_finite() else ZERO
    except (InvalidOperation, ValueError, TypeError):
        rounded = ZERO
    if rounded <= ZERO:
        raise OrderRefused(f"Enter a {name} above zero")
    return rounded


def _level(value: Any, name: str) -> Optional[Decimal]:
    """An optional price: None, an empty field or zero mean there is none."""
    return None if value in (None, "", 0, False) else _number(value, name, PRECISION_CASH)


class ManualSeat:
    """The user's portfolio and its orders. Looks like a bot to the engine, but never acts by itself."""

    portfolio_id = SEAT_ID
    title = "You"
    max_position_ratio = POSITION_CAP

    def __init__(self, initial_cash: Decimal) -> None:
        self.genome = CompetitorGenome(position_ratio=POSITION_CAP)
        self.portfolio = Portfolio(SEAT_ID, self.title, initial_cash)
        self.trail_distance = self.best_price = ZERO  # stops of the user never move by themselves

    @staticmethod
    def waiting(broker: BrokerSim) -> Optional[OrderTicket]:
        """The limit order that has not been filled yet."""
        return next((t for t in broker.pending_orders.values() if t.portfolio_id == SEAT_ID), None)

    # --- Orders ---------------------------------------------------------------------

    def open(self, broker: BrokerSim, order: dict[str, Any], ts: float) -> Optional[FillEvent]:
        """Places a market or limit order. Returns the fill, or None while a limit order waits.

        order: side (1 long, -1 short), qty, leverage, and optionally limit, stop, target.
        A new limit order takes the place of the one that is waiting.
        """
        p = self.portfolio
        if p.direction:
            raise OrderRefused("Close your position first")
        if p.is_circuit_breaker_tripped:
            raise OrderRefused("Your seat stopped after a 15% loss. Reset the portfolios to trade again")
        side = -1 if order.get("side") == -1 else 1
        qty = _number(order.get("qty"), "size", PRECISION_CRYPTO, ROUND_DOWN)
        leverage = _number(order.get("leverage", 1), "leverage", Decimal("1"))
        if leverage > MAX_LEVERAGE:
            raise OrderRefused(f"Leverage goes up to {MAX_LEVERAGE}x")
        limit = _level(order.get("limit"), "limit price")
        now = broker.current_price
        if limit is not None and (limit - now) * side >= ZERO:
            limit = None  # the price is already there, so take the better one
        entry = limit or now
        stop, target = self._levels(order.get("stop"), order.get("target"), side, entry, "your entry")
        if qty * entry > p.total_equity * POSITION_CAP * CAP_ROOM:
            raise OrderRefused(f"One position can hold {POSITION_CAP:.0%} of your equity at most")

        self.cancel(broker)
        self.genome, p.leverage = replace(self.genome, leverage=leverage), leverage
        ticket = OrderTicket(
            portfolio_id=SEAT_ID,
            symbol=broker.symbol,
            side=OrderSide.BUY if side > 0 else OrderSide.SELL,
            order_type=OrderType.MARKET if limit is None else OrderType.LIMIT,
            qty=qty,
            price=limit,
            stop_loss=stop,
            take_profit=target,
            reason=ExecutionReason.SIGNAL_ENTRY,
            timestamp=ts,
        )
        fill = broker.submit_order(ticket)
        if fill is None and self.waiting(broker) is None:
            reason = broker.rejection_audit[-1][1]
            logger.info("An order by hand was refused: %s", reason)
            raise OrderRefused("Not enough cash for this size" if "margin" in reason else "The order was not accepted. Change it and try again")
        return fill

    def cancel(self, broker: BrokerSim) -> bool:
        """Takes back the waiting limit order. False when there is none."""
        ticket = self.waiting(broker)
        return ticket is not None and broker.pending_orders.pop(ticket.order_id, None) is not None

    def move_levels(self, broker: BrokerSim, stop: Any, target: Any, ts: float) -> None:
        """Sets, moves or removes the stop and target of the open position."""
        way = self._holding()
        stop, target = self._levels(stop, target, way, broker.current_price, "the price now")
        broker.set_exit(SEAT_ID, stop, ts, ExecutionReason.STOP_LOSS)
        broker.set_exit(SEAT_ID, target, ts, ExecutionReason.TAKE_PROFIT)

    def close(self, broker: BrokerSim, percent: Any, ts: float) -> FillEvent:
        """Closes a share of the position at market."""
        way, held = self._holding(), self.portfolio.position_qty
        share = min(Decimal("100"), _number(percent, "share", Decimal("1"))) / 100
        fill = broker.submit_order(OrderTicket(
            portfolio_id=SEAT_ID,
            symbol=broker.symbol,
            side=OrderSide.SELL if way > 0 else OrderSide.BUY,
            order_type=OrderType.MARKET,
            qty=held if share >= 1 else coins(held * share),
            reason=ExecutionReason.SIGNAL_EXIT,
            timestamp=ts,
        ))
        if fill is None:
            raise OrderRefused("The position could not be closed. Try again")
        return fill

    def _holding(self) -> int:
        """1 while the user is long, -1 while short."""
        if not self.portfolio.direction:
            raise OrderRefused("There is no open position")
        return self.portfolio.direction

    @staticmethod
    def _levels(stop: Any, target: Any, side: int, price: Decimal, name: str) -> tuple[Optional[Decimal], Optional[Decimal]]:
        """Checks that the stop limits a loss and the target takes a gain."""
        stop, target = _level(stop, "stop price"), _level(target, "target price")
        if stop is not None and (stop - price) * side >= ZERO:
            raise OrderRefused(f"The stop has to be {'below' if side > 0 else 'above'} {name}")
        if target is not None and (target - price) * side <= ZERO:
            raise OrderRefused(f"The target has to be {'above' if side > 0 else 'below'} {name}")
        return stop, target
