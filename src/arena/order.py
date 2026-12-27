"""Orders and the trades they become."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Optional
import time
import uuid


class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class PositionSide(str, Enum):
    FLAT = "FLAT"
    LONG = "LONG"
    SHORT = "SHORT"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP_MARKET = "STOP_MARKET"


class ExecutionReason(str, Enum):
    SIGNAL = "SIGNAL"
    SIGNAL_ENTRY = "SIGNAL_ENTRY"
    SIGNAL_EXIT = "SIGNAL_EXIT"
    STOP_LOSS = "STOP_LOSS"
    TAKE_PROFIT = "TAKE_PROFIT"
    TRAILING_STOP = "TRAILING_STOP"
    CIRCUIT_BREAKER = "CIRCUIT_BREAKER"
    LIQUIDATION = "LIQUIDATION"


@dataclass(frozen=True)
class OrderTicket:
    """What somebody wants to trade. price: the limit or the trigger, None for a market order."""
    portfolio_id: str
    symbol: str
    side: OrderSide
    order_type: OrderType
    qty: Decimal
    price: Optional[Decimal] = None
    stop_loss: Optional[Decimal] = None
    take_profit: Optional[Decimal] = None
    reason: ExecutionReason = ExecutionReason.SIGNAL
    order_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    timestamp: float = field(default_factory=time.time)


@dataclass(frozen=True)
class FillEvent:
    """A trade that happened. position_side is the position it opened or closed."""
    order_id: str
    portfolio_id: str
    symbol: str
    side: OrderSide
    qty: Decimal
    price: Decimal
    fee: Decimal
    timestamp: float
    realized_pnl: Decimal = Decimal("0.00")
    reason: ExecutionReason = ExecutionReason.SIGNAL
    fill_seq: int = 0
    entry_price: Optional[Decimal] = None
    position_side: PositionSide = PositionSide.LONG

    @property
    def is_closing_fill(self) -> bool:
        """A long is closed by selling, a short by buying back."""
        return self.side == (OrderSide.BUY if self.position_side == PositionSide.SHORT else OrderSide.SELL)

    @property
    def action_label(self) -> str:
        """The trade in words: OPEN LONG, CLOSE LONG, OPEN SHORT or COVER SHORT."""
        short = self.position_side == PositionSide.SHORT
        return f"{('COVER' if short else 'CLOSE') if self.is_closing_fill else 'OPEN'} {'SHORT' if short else 'LONG'}"
