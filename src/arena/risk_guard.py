"""The rules every order has to keep, whoever sends it."""
from __future__ import annotations

from decimal import Decimal
from typing import Tuple

from src.arena.order import OrderSide, OrderTicket, OrderType
from src.arena.portfolio import HUNDRED, ONE, PRECISION_CASH, ZERO, Portfolio, cents, coins, usable

MAX_DRAWDOWN_LIMIT_PCT = Decimal("15.00")
CAP_ROOM = Decimal("1.005")  # slippage may take a position this far over its largest size


class RiskGuard:
    """Checks an order before it is filled.

    Opening is limited by the size of a position, the cash and a loss of 15%. Closing is always
    allowed: it lowers the risk.
    """

    @classmethod
    def validate_order(
        cls,
        ticket: OrderTicket,
        portfolio: Portfolio,
        max_position_ratio: Decimal,
        market_price: Decimal,
        slippage_pct: Decimal = ZERO,
    ) -> Tuple[bool, str]:
        """(True, "PASS"), or False and the reason. slippage_pct: how much worse than the price it fills, as a share."""
        objection = cls._objection(ticket, portfolio, max_position_ratio, market_price, slippage_pct)
        return not objection, objection or "PASS"

    @staticmethod
    def _objection(ticket: OrderTicket, p: Portfolio, cap: Decimal, market_price: Decimal, slippage: Decimal) -> str:
        market = ticket.order_type == OrderType.MARKET
        if not usable(ticket.qty) or not coins(ticket.qty):
            return "Order quantity must be positive."
        if not market and ticket.price is None:
            return f"{ticket.order_type.value} order requires an explicit price."
        price = market_price if market else ticket.price
        if not usable(market_price) or not usable(price) or not cents(price):
            return "The price must be positive and finite."
        if not slippage.is_finite() or slippage < ZERO:
            return "Slippage must be finite and non-negative."
        if not usable(cap):
            return "Max position ratio must be positive and finite."
        for name, level in (("Stop-loss", ticket.stop_loss), ("Take-profit", ticket.take_profit)):
            if level is not None and not usable(level):
                return f"{name} price must be positive and finite."

        qty, way = coins(ticket.qty), 1 if ticket.side == OrderSide.BUY else -1
        if p.direction == -way:
            word = "Overclosing" if p.direction > 0 else "Overcovering"
            return f"{word}: closing {qty}, holding {p.position_qty}" if qty > p.position_qty else ""

        if p.is_circuit_breaker_tripped:
            return f"Portfolio {p.portfolio_id} circuit breaker is tripped."
        if p.max_drawdown_pct >= MAX_DRAWDOWN_LIMIT_PCT:
            return f"Max drawdown exceeded ({p.max_drawdown_pct}% >= {MAX_DRAWDOWN_LIMIT_PCT}%). Circuit breaker condition."

        entry = cents(price) if ticket.order_type == OrderType.LIMIT else max(PRECISION_CASH, cents(price * (ONE + way * slippage)))
        name = "Long" if way > 0 else "Short"
        if ticket.stop_loss is not None and (ticket.stop_loss - entry) * way >= ZERO:
            return f"{name} stop-loss must be {'below' if way > 0 else 'above'} entry price."
        if ticket.take_profit is not None and (ticket.take_profit - entry) * way <= ZERO:
            return f"{name} take-profit must be {'above' if way > 0 else 'below'} entry price."

        # The largest position is a share of the equity. Leverage lowers the margin, never this limit.
        value = cents(qty * entry)
        if cents(p.position_qty * market_price) + value > cents(p.total_equity * cap * CAP_ROOM):
            return f"Order exceeds max position cap ({cap * HUNDRED}% of equity)"
        needed = cents(value / p.effective_leverage) + cents(qty * entry * p.fee_rate)
        return f"Insufficient margin: requires {needed}, available cash {p.cash}" if needed > p.cash else ""
