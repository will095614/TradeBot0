"""What all bots have in common: an account, limits, the size of a trade, and a stop that follows the price."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal
from typing import Optional

from src.arena.broker_sim import BrokerSim
from src.arena.order import ExecutionReason, OrderSide, OrderTicket, OrderType
from src.arena.portfolio import ONE, PRECISION_CASH, PRECISION_CRYPTO, ZERO, Portfolio, cents, usable
from src.arena.risk_guard import CAP_ROOM, MAX_DRAWDOWN_LIMIT_PCT
from src.competitors.signals import Setup, genes_of

START_CASH = Decimal("100000.00")
RULE_GENES = ("lookback", "entry_level", "stop_atr", "exit_atr")
SMALLEST_STOP = Decimal("2.00")  # a stop closer than this, or than 0.1% of the price, counts as this far away


@dataclass(frozen=True)
class CompetitorGenome:
    """The settings of one bot.

    Size, risk and leverage belong to the bot and never evolve. The four rule genes mean what the bot's rule
    in signals.py says they mean; 0 stands for the rule's default. Evolution moves only those, inside the
    ranges of the rule.
    """
    position_ratio: Decimal = Decimal("0.40")  # largest position, as a share of the equity
    risk_per_trade_pct: Decimal = Decimal("0.015")  # what a trade may lose, as a share of the equity
    leverage: Decimal = Decimal("1.0")
    news_sensitivity: float = 0.5  # how much the news change the size of a trade: 0 not at all, 1 fully
    lookback: float = 0.0
    entry_level: float = 0.0
    stop_atr: float = 0.0
    exit_atr: float = 0.0
    generation: int = 1

    def __post_init__(self) -> None:
        """Refuses settings that make no sense instead of trading on them."""
        exact = {"position_ratio": (0.2, 0.75), "risk_per_trade_pct": (0.008, 0.03), "leverage": (1.0, 5.0)}
        for name, (low, high) in {**exact, "news_sensitivity": (0.0, 1.0), **{gene: (0.0, 1000.0) for gene in RULE_GENES}, "generation": (1, 1e9)}.items():
            value = getattr(self, name)
            if not low <= float(value) <= high or name in exact and not isinstance(value, Decimal):
                raise ValueError(f"CompetitorGenome.{name}={value!r} out of range [{low}, {high}]")


class BaseCompetitor:
    """One bot. When to trade is decided by its rule in signals.py; this class turns that into orders, in live
    trading and in backtests alike. Subclasses in bots.py say who it is."""

    portfolio_id: str
    title: str
    GENOME: CompetitorGenome

    def __init__(self, initial_cash: Decimal = START_CASH):
        self.genome = self.GENOME
        self.portfolio = Portfolio(self.portfolio_id, self.title, initial_cash, leverage=self.genome.leverage)
        # How far behind the best price so far the stop of the open position follows. 0: it does not.
        self.trail_distance: Decimal = ZERO
        self.best_price: Decimal = ZERO

    @property
    def max_position_ratio(self) -> Decimal:
        return self.genome.position_ratio

    @property
    def rule_genes(self) -> dict[str, float]:
        """The rule settings in force, defaults filled in."""
        return genes_of(self.portfolio_id, self.genome)

    def start_generation(self, genome: CompetitorGenome, keep_account: bool = True) -> None:
        """Takes over new settings. The account goes on, or starts anew. A bot that was stopped after a 15%
        loss may trade again."""
        p = self.portfolio
        self.genome, p.leverage, p.metrics_cache = genome, genome.leverage, None
        if not keep_account:
            p.reset()
            self.trail_distance = self.best_price = ZERO
        elif p.total_equity > ZERO and (p.is_circuit_breaker_tripped or p.max_drawdown_pct >= MAX_DRAWDOWN_LIMIT_PCT):
            p.is_circuit_breaker_tripped, p.max_drawdown_pct, p.peak_equity = False, Decimal("0.00"), p.total_equity

    # --- Orders -------------------------------------------------------------------------

    def exit_ticket(self, broker: BrokerSim, timestamp: float) -> Optional[OrderTicket]:
        """Closes the whole position at the price now. None when there is none."""
        if not self.portfolio.direction:
            return None
        return OrderTicket(
            portfolio_id=self.portfolio_id,
            symbol=broker.symbol,
            side=OrderSide.BUY if self.portfolio.direction < 0 else OrderSide.SELL,
            order_type=OrderType.MARKET,
            qty=self.portfolio.position_qty,
            reason=ExecutionReason.SIGNAL_EXIT,
            timestamp=timestamp,
        )

    def entry_ticket(
        self, setup: Setup, price: Decimal, broker: BrokerSim, timestamp: float, news_size: Decimal = ONE
    ) -> Optional[OrderTicket]:
        """The order for a setup. None when the bot is stopped, has a position, or no sensible order fits."""
        p = self.portfolio
        if p.is_circuit_breaker_tripped or p.direction or not usable(price):
            return None
        side, way = (OrderSide.BUY if setup.side > 0 else OrderSide.SELL), Decimal(setup.side)
        stop = cents(price - way * Decimal(str(setup.stop)))
        target = None if setup.target is None else max(PRECISION_CASH, cents(price + way * Decimal(str(setup.target))))
        if stop <= ZERO or stop == price or target == price:
            return None
        qty = self._size(price, stop, broker, side, news_size)
        return None if qty <= ZERO else OrderTicket(
            portfolio_id=self.portfolio_id,
            symbol=broker.symbol,
            side=side,
            order_type=OrderType.MARKET,
            qty=qty,
            stop_loss=stop,
            take_profit=target,
            reason=ExecutionReason.SIGNAL_ENTRY,
            timestamp=timestamp,
        )

    def _size(self, price: Decimal, stop: Decimal, broker: BrokerSim, side: OrderSide, news_size: Decimal) -> Decimal:
        """How much to trade: what may be lost at the stop, up to the largest position and to what the cash
        pays for. The news change only the first, so they never push a trade past the limits."""
        p, equity = self.portfolio, self.portfolio.total_equity
        if equity <= ZERO or p.cash <= ZERO:
            return ZERO

        def down(value: Decimal) -> Decimal:
            return value.quantize(PRECISION_CRYPTO, rounding=ROUND_DOWN)

        nearest = min(SMALLEST_STOP, max(PRECISION_CASH, (price * Decimal("0.001")).quantize(PRECISION_CASH)))
        news = max(Decimal("0.5"), min(Decimal("1.5"), news_size)) if news_size.is_finite() else ONE
        by_risk = down(equity * self.genome.risk_per_trade_pct * news / max(nearest, abs(price - stop)))
        largest = equity * self.genome.position_ratio
        by_cap = down(largest / price)
        if by_cap <= ZERO:
            return ZERO
        fill = cents(price)
        if broker.slippage_pct > ZERO:
            fill = broker.compute_execution_slippage(side, OrderType.MARKET, by_cap, price, broker.current_atr)
            by_cap = min(by_cap, down(largest * CAP_ROOM / fill))
        by_cash = down(p.cash / (fill * (ONE / p.effective_leverage + p.fee_rate)))
        qty = min(by_risk, by_cap, by_cash)
        while qty > ZERO and cents(cents(qty * fill) / p.effective_leverage) + cents(qty * fill * p.fee_rate) > p.cash:
            qty -= PRECISION_CRYPTO  # margin and fee are rounded, which can cost a cent too much
        return max(ZERO, qty)

    # --- The stop ---------------------------------------------------------------------------

    def start_trail(self, setup: Setup, fill_price: Decimal) -> None:
        """Remembers how far behind the best price the stop of a new position follows."""
        self.trail_distance = Decimal(str(setup.trail)) if setup.trail else ZERO
        self.best_price = fill_price

    def follow_price(self, broker: BrokerSim, price: Decimal, timestamp: float) -> bool:
        """Moves the stop behind the best price so far. Returns True when it moved."""
        way = self.portfolio.direction
        if self.trail_distance <= ZERO or not way:
            return False
        best = self.best_price if self.best_price > ZERO else self.portfolio.avg_entry_price
        self.best_price = max(best, price) if way > 0 else min(best, price)
        return self.tighten_stop(broker, self.best_price - way * self.trail_distance, timestamp)

    def tighten_stop(self, broker: BrokerSim, level: Decimal, timestamp: float) -> bool:
        """Moves the stop to `level` if that is closer to the price. A stop never moves back."""
        way, now = self.portfolio.direction, broker.active_stops.get(self.portfolio_id)
        if not way or not level.is_finite():
            return False
        level = max(PRECISION_CASH, level.quantize(PRECISION_CASH))
        if now is not None and (level - now.price) * way <= ZERO:
            return False
        broker.set_exit(self.portfolio_id, level, timestamp, ExecutionReason.TRAILING_STOP)
        return True
