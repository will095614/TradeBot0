"""The simulated exchange. All seats trade here, at the same prices and by the same rules."""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
import logging
import time

from src.arena.order import ExecutionReason, FillEvent, OrderSide, OrderTicket, OrderType
from src.arena.portfolio import NO_CASH, ONE, PRECISION_CASH, ZERO, Portfolio, cents, coins, usable
from src.arena.risk_guard import MAX_DRAWDOWN_LIMIT_PCT, RiskGuard

logger = logging.getLogger(__name__)

# How deep the order book is taken to be, in ETH: an assumption of the slippage model, not a measurement.
DEFAULT_POOL_DEPTH = Decimal("200.0")
# A position is liquidated once only this share of its margin is left.
LIQUIDATION_MAINTENANCE_RATIO = Decimal("0.10")
KEPT_REJECTIONS = 500

_EXIT_REASONS = frozenset((
    ExecutionReason.STOP_LOSS, ExecutionReason.TAKE_PROFIT, ExecutionReason.TRAILING_STOP, ExecutionReason.SIGNAL_EXIT,
))


@dataclass(frozen=True)
class _Bar:
    """What the price did since the last tick. open is None when it is not known."""
    price: Decimal
    high: Decimal
    low: Decimal
    open: Optional[Decimal]
    ts: float

    def touches(self, level: Decimal, way: int) -> bool:
        """Whether the price was at the level or beyond it. way: 1 for above, -1 for below."""
        return self.high >= level if way > 0 else self.low <= level

    def fill(self, level: Decimal, way: int, start: Optional[Decimal]) -> Decimal:
        """What an order that waited at the level gets: the level, or the start of the bar where the price
        jumped over it. way: 1 when the price came from below. Never a price that was not traded."""
        price = level if start is None else max(start, level) if way > 0 else min(start, level)
        return max(PRECISION_CASH, self.low, min(self.high, price))


class BrokerSim:
    """Matches orders and keeps the stop and target of every position.

    Market orders fill at once, with slippage. Limit and stop orders wait in pending_orders until the
    price reaches them. Whatever RiskGuard or the account refuses ends up in rejection_audit.
    """

    def __init__(
        self,
        symbol: str = "ETH/USD",
        slippage_pct: Decimal = Decimal("0.0002"),
        pool_depth: Decimal = DEFAULT_POOL_DEPTH,
        max_audit_size: Optional[int] = None,
    ):
        self.symbol = symbol
        self.slippage_pct = slippage_pct
        self.pool_depth = pool_depth
        self.max_audit_size = max_audit_size
        self.portfolios: Dict[str, Portfolio] = {}
        self.competitor_caps: Dict[str, Decimal] = {}  # largest position, as a share of the equity
        self.active_stops: Dict[str, OrderTicket] = {}  # by seat
        self.active_targets: Dict[str, OrderTicket] = {}  # by seat
        self.pending_orders: Dict[str, OrderTicket] = {}  # by order
        self.current_price: Decimal = NO_CASH
        self.current_atr: Decimal = Decimal("12.00")
        self.execution_audit: List[FillEvent] = []
        self.rejection_audit: List[Tuple[str, str]] = []
        self.last_seq: int = 0

    def reset_seq(self, start: int = 0) -> None:
        """Goes on numbering trades above this. Never below what was reached: the numbers are the keys of
        the trade history, so a repeated one would overwrite an earlier trade."""
        self.last_seq = max(self.last_seq, int(start))

    def register_portfolio(self, portfolio: Portfolio, max_position_ratio: Decimal = Decimal("0.50")) -> None:
        self.portfolios[portfolio.portfolio_id] = portfolio
        self.competitor_caps[portfolio.portfolio_id] = max_position_ratio

    # --- Prices ------------------------------------------------------------------------

    def compute_execution_slippage(
        self, side: OrderSide, order_type: OrderType, qty: Decimal, mid_price: Decimal, atr: Decimal = Decimal("12.0")
    ) -> Decimal:
        """The price an order really gets: half the spread, more for a large order and in a wild market.
        A limit order gets its own price."""
        if order_type == OrderType.LIMIT:
            return mid_price
        spread = self.slippage_pct if self.slippage_pct > ZERO else Decimal("0.0001")
        depth = self.pool_depth if self.pool_depth > ZERO else DEFAULT_POOL_DEPTH
        size = Decimal("0.0005") * min(Decimal("1.5"), qty / depth) ** 2
        swing = atr / mid_price * Decimal("0.015") if usable(atr) and mid_price > ZERO else ZERO
        way = 1 if side == OrderSide.BUY else -1
        return max(PRECISION_CASH, cents(mid_price + way * (mid_price * spread + mid_price * (size + swing))))

    # --- Orders -------------------------------------------------------------------------

    def submit_order(self, ticket: OrderTicket) -> Optional[FillEvent]:
        """Fills an order and returns the trade. None when it waits for its price, or was refused."""
        portfolio = self._account(ticket)
        if ticket.order_type == OrderType.MARKET or ticket.price is None:
            return self._execute_fill(ticket)
        # An order that could not be filled at its own price is refused now, not when that price comes.
        allowed, reason = RiskGuard.validate_order(ticket, portfolio, self._cap(ticket), ticket.price)
        if allowed and ticket.order_id in self.pending_orders:
            allowed, reason = False, f"Duplicate pending order_id: {ticket.order_id}"
        if not allowed:
            return self._refuse(ticket, reason)
        now = self.current_price
        if now > ZERO and self._reached(ticket, _Bar(now, now, now, None, ticket.timestamp)):
            return self._execute_fill(ticket)
        self.pending_orders[ticket.order_id] = ticket
        return None

    def set_exit(
        self, pid: str, level: Optional[Decimal], ts: float, reason: ExecutionReason = ExecutionReason.STOP_LOSS
    ) -> None:
        """Puts the stop of the open position at a price, or its target (reason: TAKE_PROFIT). None takes it away."""
        target = reason == ExecutionReason.TAKE_PROFIT
        orders, portfolio = self.active_targets if target else self.active_stops, self.portfolios[pid]
        if level is None:
            orders.pop(pid, None)
            return
        orders[pid] = OrderTicket(
            portfolio_id=pid,
            symbol=self.symbol,
            side=OrderSide.BUY if portfolio.direction < 0 else OrderSide.SELL,
            order_type=OrderType.LIMIT if target else OrderType.STOP_MARKET,
            qty=portfolio.position_qty,
            price=max(PRECISION_CASH, cents(level)),
            reason=reason,
            timestamp=ts,
        )

    def _account(self, ticket: OrderTicket) -> Portfolio:
        portfolio = self.portfolios.get(ticket.portfolio_id)
        if portfolio is None:
            raise KeyError(f"Unknown portfolio {ticket.portfolio_id}")
        return portfolio

    def _cap(self, ticket: OrderTicket) -> Decimal:
        return self.competitor_caps.get(ticket.portfolio_id, Decimal("0.50"))

    def _refuse(self, ticket: OrderTicket, reason: str) -> None:
        self.rejection_audit.append((ticket.portfolio_id, reason))
        del self.rejection_audit[:-KEPT_REJECTIONS]

    @staticmethod
    def _closes(portfolio: Portfolio, ticket: OrderTicket) -> bool:
        return portfolio.direction == (-1 if ticket.side == OrderSide.BUY else 1)

    @staticmethod
    def _reached(ticket: OrderTicket, bar: _Bar) -> bool:
        """A limit order waits for a better price, a stop order for a worse one."""
        buys, stop = ticket.side == OrderSide.BUY, ticket.order_type == OrderType.STOP_MARKET
        return bar.touches(ticket.price, 1 if buys == stop else -1)

    def _execute_fill(self, ticket: OrderTicket) -> Optional[FillEvent]:
        """Fills an order whose time has come. ticket.price is where it is filled, None: at the price now."""
        portfolio = self._account(ticket)
        price = self.current_price if ticket.price is None else ticket.price
        qty = coins(ticket.qty) if usable(ticket.qty) else ZERO
        fill_price, slippage = price, ZERO
        if qty > ZERO and usable(price):
            if ticket.order_type != OrderType.LIMIT and self.slippage_pct > ZERO:
                fill_price = self.compute_execution_slippage(ticket.side, ticket.order_type, qty, price, self.current_atr)
                slippage = abs(fill_price - price) / price
            fill_price = cents(fill_price)
        # The account and the guard look at the same price, slippage included.
        allowed, reason = RiskGuard.validate_order(ticket, portfolio, self._cap(ticket), price, slippage)
        if not allowed:
            return self._refuse(ticket, reason)
        try:
            fill = portfolio.apply_fill(FillEvent(
                order_id=ticket.order_id,
                portfolio_id=ticket.portfolio_id,
                symbol=ticket.symbol,
                side=ticket.side,
                qty=qty,
                price=fill_price,
                fee=cents(qty * fill_price * portfolio.fee_rate),
                timestamp=ticket.timestamp,
                reason=ticket.reason,
                fill_seq=self.last_seq + 1,
            ))
        except ValueError as exc:  # one account that cannot book a trade must not stop the others
            logger.warning("apply_fill failed for %s: %s", ticket.portfolio_id, exc)
            return self._refuse(ticket, f"apply_fill failed: {exc}")
        self.last_seq += 1
        self.execution_audit.append(fill)
        if self.max_audit_size is not None:
            del self.execution_audit[:-self.max_audit_size]
        self._renew_exits(ticket, portfolio, opened=not fill.is_closing_fill)
        return fill

    def _renew_exits(self, ticket: OrderTicket, portfolio: Portfolio, opened: bool) -> None:
        """Stop and target follow the size of the position, and end with it."""
        pid = ticket.portfolio_id
        if not portfolio.direction:
            self.active_stops.pop(pid, None)
            self.active_targets.pop(pid, None)
            self._drop_orders(pid, _EXIT_REASONS)  # they would open a new position instead of closing one
            return
        fresh = opened and portfolio.position_qty == coins(ticket.qty)
        for orders, level, reason in (
            (self.active_stops, ticket.stop_loss, ExecutionReason.STOP_LOSS),
            (self.active_targets, ticket.take_profit, ExecutionReason.TAKE_PROFIT),
        ):
            if opened and usable(level):
                self.set_exit(pid, level, ticket.timestamp, reason)
            elif fresh:
                orders.pop(pid, None)  # of an earlier position
            elif pid in orders:
                orders[pid] = replace(orders[pid], qty=portfolio.position_qty)

    def _drop_orders(self, pid: str, reasons: Optional[frozenset] = None) -> None:
        for oid, order in list(self.pending_orders.items()):
            if order.portfolio_id == pid and (reasons is None or order.reason in reasons):
                del self.pending_orders[oid]

    # --- One tick ---------------------------------------------------------------------------

    def on_tick(
        self,
        price: Decimal,
        high: Optional[Decimal] = None,
        low: Optional[Decimal] = None,
        timestamp: Optional[float] = None,
        open_price: Optional[Decimal] = None,
    ) -> List[FillEvent]:
        """Moves the market and returns the trades that follow from it.

        First every position is checked for an exit, losses before gains when a bar touched both. Then the
        accounts are valued and stopped after a 15% loss. Only then may waiting orders open something new:
        a crash must not buy into itself.
        """
        if not usable(price):
            return []
        bar = _Bar(
            price,
            max(price, high) if usable(high) else price,
            min(price, low) if usable(low) else price,
            open_price if usable(open_price) else None,
            time.time() if timestamp is None else timestamp,
        )
        self.current_price = price
        fills = [f for pid, p in self.portfolios.items() if p.direction for f in self._exits(pid, p, bar)]
        for pid, p in self.portfolios.items():
            p.update_market_price(price, bar.ts, low_price=bar.low, high_price=bar.high)
            fills += self._stop_after_loss(pid, p, bar)

        opened = [f for order in list(self.pending_orders.values()) for f in self._try_pending(order, bar)]
        fills += opened
        now = replace(bar, high=price, low=price, open=None)
        for pid in dict.fromkeys(f.portfolio_id for f in opened):
            p = self.portfolios[pid]
            p.update_market_price(price, bar.ts)
            fills += self._liquidate(pid, p, now) or self._stop_after_loss(pid, p, now)
        return fills

    def _exits(self, pid: str, p: Portfolio, bar: _Bar) -> List[FillEvent]:
        """Liquidation, stop, waiting orders that close, and target, in the order the price reaches them."""
        way, stop, target = p.direction, self.active_stops.get(pid), self.active_targets.get(pid)
        limit = self._liquidation_price(p, bar)
        stopped = stop is not None and bar.touches(stop.price, -way)
        if limit is not None and (not stopped or (stop.price - limit) * way <= ZERO or bar.open is not None and (bar.open - limit) * way <= ZERO):
            return self._liquidate(pid, p, bar)
        if stopped:
            kept = (stop.price - p.avg_entry_price) * way > ZERO  # a stop on the right side of the entry kept a gain
            return self._leave(pid, p, bar.fill(stop.price, -way, bar.open), ExecutionReason.TRAILING_STOP if kept else stop.reason, bar.ts)
        fills = []
        for order in list(self.pending_orders.values()):
            if order.portfolio_id == pid and self._closes(p, order):
                fills += self._try_pending(order, bar)
        if p.direction and target is not None and bar.touches(target.price, way):
            price = bar.fill(target.price, way, bar.open)
            fills += self._leave(pid, p, price, ExecutionReason.TAKE_PROFIT, bar.ts)
        return fills

    def _leave(self, pid: str, p: Portfolio, price: Decimal, reason: ExecutionReason, ts: float) -> List[FillEvent]:
        """Closes the whole position at a price, less slippage."""
        fill = self._execute_fill(OrderTicket(
            portfolio_id=pid,
            symbol=self.symbol,
            side=OrderSide.BUY if p.direction < 0 else OrderSide.SELL,
            order_type=OrderType.MARKET,
            qty=p.position_qty,
            price=price,
            reason=reason,
            timestamp=ts,
        ))
        return [fill] if fill else []

    def _try_pending(self, order: OrderTicket, bar: _Bar) -> List[FillEvent]:
        """Fills a waiting order once its price has come. A stop order gets what the market gives then."""
        if order.order_id not in self.pending_orders or not self._reached(order, bar):
            return []
        del self.pending_orders[order.order_id]
        price = order.price
        if order.order_type == OrderType.STOP_MARKET:
            price = bar.fill(price, 1 if order.side == OrderSide.BUY else -1, bar.open)
        fill = self._execute_fill(replace(order, price=price, timestamp=bar.ts))
        return [fill] if fill else []

    # --- Limits of an account ----------------------------------------------------------------

    @staticmethod
    def _liquidation_price(p: Portfolio, bar: _Bar) -> Optional[Decimal]:
        """Where the margin was used up, or None when it was not. A long that is paid in full has no such price."""
        if not p.direction or p.margin_locked <= ZERO:
            return None
        if p.direction > 0 and p.margin_locked >= cents(p.avg_entry_price * p.position_qty) - Decimal("0.05"):
            return None
        worst = bar.low if p.direction > 0 else bar.high
        left = min(p.equity_at(bar.price), p.equity_at(worst)) - p.cash
        if left > p.margin_locked * LIQUIDATION_MAINTENANCE_RATIO:
            return None
        room = p.margin_locked * (ONE - LIQUIDATION_MAINTENANCE_RATIO) / p.position_qty
        return max(PRECISION_CASH, cents(p.avg_entry_price - p.direction * room))

    def _liquidate(self, pid: str, p: Portfolio, bar: _Bar) -> List[FillEvent]:
        """Closes a position that has used up its margin, and stops the seat."""
        limit = self._liquidation_price(p, bar)
        if limit is None:
            return []
        p.is_circuit_breaker_tripped = True
        self._drop_orders(pid)
        price = bar.fill(limit, -p.direction, bar.price if bar.open is None else bar.open)
        return self._leave(pid, p, price, ExecutionReason.LIQUIDATION, bar.ts)

    def _stop_after_loss(self, pid: str, p: Portfolio, bar: _Bar) -> List[FillEvent]:
        """After a loss of 15% the seat closes what it has and trades no more."""
        if p.is_circuit_breaker_tripped or p.max_drawdown_pct < MAX_DRAWDOWN_LIMIT_PCT:
            return []
        p.is_circuit_breaker_tripped = True
        self._drop_orders(pid)
        return self._leave(pid, p, bar.price, ExecutionReason.CIRCUIT_BREAKER, bar.ts) if p.direction else []
