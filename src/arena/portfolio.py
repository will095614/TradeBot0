"""One account: cash, the open position and its results, all in exact decimals."""
from __future__ import annotations

from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, List, Optional, Tuple
import time

from src.arena.order import FillEvent, OrderSide, PositionSide

PRECISION_CASH = Decimal("0.01")
PRECISION_CRYPTO = Decimal("0.0001")
PRECISION_AVG_PRICE = Decimal("0.000001")
ZERO, ONE, HUNDRED = Decimal("0"), Decimal("1"), Decimal("100")
NO_CASH, NO_QTY = Decimal("0.00"), Decimal("0.0000")
FINE_POINTS = 120  # the equity curve has a point for every minute this far back, before that one for every 15
KEPT_POINTS = 10000  # more than 95 days of the latter
SLOT_SEC = 900


def cents(value: Decimal) -> Decimal:
    """Rounded to the cent."""
    return value.quantize(PRECISION_CASH, rounding=ROUND_HALF_UP)


def coins(value: Decimal) -> Decimal:
    """Rounded to the smallest amount the exchange trades."""
    return value.quantize(PRECISION_CRYPTO, rounding=ROUND_HALF_UP)


def usable(value: Optional[Decimal]) -> bool:
    """True for a price or an amount one can calculate with: there, finite and above zero."""
    return value is not None and value.is_finite() and value > ZERO


class Portfolio:
    """The books of one seat. Every trade goes through apply_fill, every price through update_market_price."""

    def __init__(
        self,
        portfolio_id: str,
        name: str,
        initial_cash: Decimal = Decimal("100000.00"),
        maker_taker_fee_rate: Decimal = Decimal("0.0005"),
        leverage: Decimal = ONE,
    ):
        self.portfolio_id = portfolio_id
        self.name = name
        self.fee_rate = maker_taker_fee_rate
        self.leverage = leverage
        self.reset(initial_cash)

    def reset(self, initial_cash: Optional[Decimal] = None) -> None:
        """Back to the start: no position, no history, the initial cash."""
        if initial_cash is not None:
            self.initial_cash: Decimal = cents(initial_cash)
        self.cash: Decimal = self.initial_cash
        self._go_flat()

        self.realized_pnl: Decimal = NO_CASH
        self.total_fees_paid: Decimal = NO_CASH
        self.gross_profit: Decimal = NO_CASH
        self.gross_loss: Decimal = NO_CASH
        # A trade that ends exactly even counts as closed, but neither as won nor as lost.
        self.win_count = self.loss_count = self.breakeven_count = 0
        self.total_fills: int = 0

        self.current_market_price: Decimal = NO_CASH
        self.peak_equity: Decimal = self.cash
        self.max_drawdown_pct: Decimal = NO_CASH
        self.is_circuit_breaker_tripped: bool = False

        self.equity_history: List[Tuple[float, Decimal]] = []
        self.metrics_cache: Any = None  # of the leaderboard; None: calculate them anew

    def _go_flat(self) -> None:
        self.position_qty: Decimal = NO_QTY
        self.position_side: PositionSide = PositionSide.FLAT
        self.avg_entry_price: Decimal = NO_CASH
        self.open_position_entry_fee: Decimal = NO_CASH
        self.margin_locked: Decimal = NO_CASH

    # --- What it is worth ----------------------------------------------------------

    @property
    def direction(self) -> int:
        """1 for a long position, -1 for a short one, 0 for none."""
        if self.position_qty <= ZERO:
            return 0
        return -1 if self.position_side == PositionSide.SHORT else 1

    @property
    def effective_leverage(self) -> Decimal:
        """What the cost of a new position is divided by."""
        return self.leverage if usable(self.leverage) else ONE

    def _gain(self, price: Decimal, qty: Decimal) -> Decimal:
        """Result of this much of the position at a price, before fees."""
        return cents((price - self.avg_entry_price) * qty * (-1 if self.position_side == PositionSide.SHORT else 1))

    def equity_at(self, price: Decimal) -> Decimal:
        """Cash, margin and the result of the open position if the price was this."""
        return self.cash + self.margin_locked + self._gain(price, self.position_qty)

    @property
    def unrealized_pnl(self) -> Decimal:
        if not self.direction or self.current_market_price <= ZERO:
            return NO_CASH
        return self._gain(self.current_market_price, self.position_qty)

    @property
    def total_equity(self) -> Decimal:
        return cents(self.cash + self.margin_locked + self.unrealized_pnl) if self.direction else self.cash

    @property
    def roi_pct(self) -> Decimal:
        if self.initial_cash <= ZERO:
            return NO_CASH
        return cents((self.total_equity - self.initial_cash) / self.initial_cash * HUNDRED)

    @property
    def closed_trades_count(self) -> int:
        return self.win_count + self.loss_count + self.breakeven_count

    @property
    def profit_factor(self) -> float:
        if self.gross_loss <= ZERO:
            return 99.99 if self.gross_profit > ZERO else 0.0
        return round(float(self.gross_profit / self.gross_loss), 2)

    # --- Prices ------------------------------------------------------------------------

    def _note_drawdown(self, equity: Decimal) -> None:
        if equity < self.peak_equity and self.peak_equity > ZERO:
            drop = (self.peak_equity - equity) / self.peak_equity * HUNDRED
            if drop > self.max_drawdown_pct:
                self.max_drawdown_pct = cents(drop)

    def update_market_price(
        self,
        price: Decimal,
        timestamp: Optional[float] = None,
        low_price: Optional[Decimal] = None,
        high_price: Optional[Decimal] = None,
    ) -> None:
        """Values the account at a new price. low and high: how far the price went since the last one."""
        if not usable(price):
            return
        px = self.current_market_price = cents(price)
        if self.direction:
            best, worst = (high_price, low_price) if self.direction > 0 else (low_price, high_price)
            if usable(best) and best != px:
                self.peak_equity = max(self.peak_equity, self.equity_at(best))
            if usable(worst) and worst != px:
                self._note_drawdown(self.equity_at(worst))
        equity = self.equity_at(px) if self.direction else self.cash
        self.peak_equity = max(self.peak_equity, equity)
        self._note_drawdown(equity)

        self._add_point(time.time() if timestamp is None else timestamp, equity)

    def _add_point(self, ts: float, equity: Decimal) -> None:
        """The curve covers the whole session, finer for the last two hours."""
        curve = self.equity_history
        if curve and curve[-1][0] // 60 == ts // 60:
            curve[-1] = (ts, equity)
            return
        curve.append((ts, equity))
        old = len(curve) - FINE_POINTS
        if old > 0 and curve[old - 1][0] // SLOT_SEC == curve[old][0] // SLOT_SEC:
            del curve[old - 1]
        del curve[:-KEPT_POINTS]

    # --- Trades --------------------------------------------------------------------------

    def apply_fill(self, fill: FillEvent) -> FillEvent:
        """Books a trade and returns it with its result.

        It opens or enlarges a position, or closes all or part of one. Raises ValueError,
        and changes nothing, when the numbers are impossible, the cash is not enough or
        more would be closed than is there.
        """
        for name, value in (("qty", fill.qty), ("price", fill.price)):
            if not usable(value):
                raise ValueError(f"Invalid fill {name} in {self.portfolio_id}: {value}")
        if not fill.fee.is_finite() or fill.fee < ZERO:
            raise ValueError(f"Invalid fill fee in {self.portfolio_id}: {fill.fee}")
        qty, price, fee = coins(fill.qty), cents(fill.price), cents(fill.fee)
        if qty <= ZERO or price <= ZERO:
            raise ValueError(f"Fill rounds to nothing in {self.portfolio_id}: {fill.qty} at {fill.price}")

        way = 1 if fill.side == OrderSide.BUY else -1
        booked = replace(fill, qty=qty, price=price, fee=fee)
        booked = self._close(booked) if self.direction == -way else self._open(booked, way)

        self.total_fees_paid = cents(self.total_fees_paid + fee)
        self.total_fills += 1
        self.update_market_price(price, fill.timestamp)
        return booked

    def _open(self, fill: FillEvent, way: int) -> FillEvent:
        """Opens a position, or adds to the one that goes the same way."""
        margin = cents(cents(fill.qty * fill.price) / self.effective_leverage)
        cost = margin + fill.fee
        if cost > self.cash:
            raise ValueError(f"Insufficient cash in {self.portfolio_id}: need {cost}, have {self.cash}")
        if self.direction:
            total = coins(self.position_qty + fill.qty)
            average = (self.position_qty * self.avg_entry_price + fill.qty * fill.price) / total
            self.avg_entry_price = average.quantize(PRECISION_AVG_PRICE, rounding=ROUND_HALF_UP)
            self.position_qty = total
        else:
            self._go_flat()
            self.avg_entry_price, self.position_qty = fill.price, fill.qty
            self.position_side = PositionSide.LONG if way > 0 else PositionSide.SHORT
        self.open_position_entry_fee += fill.fee
        self.margin_locked += margin
        self.cash = cents(self.cash - cost)
        return replace(fill, position_side=self.position_side)

    def _close(self, fill: FillEvent) -> FillEvent:
        """Closes all or part of the position. Its margin and its entry fee go in proportion."""
        if fill.qty > self.position_qty:
            word = "Overselling" if self.direction > 0 else "Overcovering"
            raise ValueError(f"{word} in {self.portfolio_id}: closing {fill.qty}, holding {self.position_qty}")
        entry, side, left = self.avg_entry_price, self.position_side, coins(self.position_qty - fill.qty)
        share = fill.qty / self.position_qty if left > ZERO else ONE
        entry_fee, margin = cents(self.open_position_entry_fee * share), min(self.margin_locked, cents(self.margin_locked * share))
        gain = self._gain(fill.price, fill.qty)
        pnl = cents(gain - fill.fee - entry_fee)

        self.realized_pnl += pnl
        if pnl > ZERO:
            self.win_count += 1
            self.gross_profit += pnl
        elif pnl < ZERO:
            self.loss_count += 1
            self.gross_loss -= pnl
        else:
            self.breakeven_count += 1

        self.cash = cents(self.cash + margin + gain - fill.fee)
        if left > ZERO:
            self.position_qty = left
            self.margin_locked = cents(self.margin_locked - margin)
            self.open_position_entry_fee = max(NO_CASH, self.open_position_entry_fee - entry_fee)
        else:
            self._go_flat()
        return replace(fill, realized_pnl=pnl, entry_price=entry, position_side=side)
