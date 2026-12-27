"""Ranks the seats, and measures what each made of the risk it took."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
import math
import time

import numpy as np

from src.arena.portfolio import HUNDRED, NO_CASH, SLOT_SEC, Portfolio, cents

# Sharpe and Sortino count one return for every 15 minutes and are stated per year (365 days x 96 of them).
PERIODS_PER_YEAR = 35040.0


@dataclass
class CompetitorStats:
    """One line of the ranking."""
    rank: int
    portfolio_id: str
    name: str
    equity: Decimal
    roi_pct: Decimal
    max_drawdown_pct: Decimal
    sharpe_ratio: float
    sortino_ratio: float
    profit_factor: float
    win_rate_pct: Decimal
    total_trades: int
    closed_trades: int
    fitness_score: float
    status: str


def _ratio(mean: float, spread: float) -> Optional[float]:
    """Average return against its spread, per year. None when there is no spread."""
    return max(-25.0, min(25.0, round(mean / spread * math.sqrt(PERIODS_PER_YEAR), 2))) if spread > 1e-8 else None


def _returns(portfolio: Portfolio) -> np.ndarray:
    """What the account gained or lost from one quarter of an hour to the next, as shares of the equity."""
    last = {t // SLOT_SEC: float(equity) for t, equity in portfolio.equity_history}
    curve = np.fromiter(last.values(), dtype=np.float64)
    before = curve[:-1] > 0.0
    return curve[1:][before] / curve[:-1][before] - 1.0


class Leaderboard:
    """Ranking by equity, with Sharpe, Sortino and a fitness score next to it."""

    # Between two trades the curve moves on slowly, so its numbers are calculated once a minute.
    METRICS_CACHE_TTL_SEC = 60.0

    @classmethod
    def calculate_sharpe_and_sortino(cls, portfolio: Portfolio) -> Tuple[float, Optional[float]]:
        """Sharpe and Sortino of the equity curve. Sortino is None as long as nothing was lost."""
        known, trades = portfolio.metrics_cache, portfolio.total_fills
        if known and known[0] == trades and time.monotonic() - known[1] < cls.METRICS_CACHE_TTL_SEC:
            return known[2]
        returns = _returns(portfolio)
        result: Tuple[float, Optional[float]] = (0.0, 0.0)
        if np.count_nonzero(np.abs(returns) > 1e-9) >= 2:
            mean, losses = float(returns.mean()), returns[returns < 0.0]
            sharpe = _ratio(mean, float(returns.std(ddof=1))) or 0.0
            sortino = _ratio(mean, math.sqrt(float(np.sum(losses ** 2)) / len(returns))) if len(losses) else None
            result = (sharpe, sharpe if len(losses) and sortino is None else sortino)
        portfolio.metrics_cache = (trades, time.monotonic(), result)
        return result

    @staticmethod
    def calculate_win_rate(portfolio: Portfolio) -> Decimal:
        """Share of the decided trades that were won. Those that ended exactly even count for neither side."""
        decided = portfolio.win_count + portfolio.loss_count
        return cents(Decimal(portfolio.win_count) / decided * HUNDRED) if decided else NO_CASH

    @staticmethod
    def calculate_fitness(
        roi_pct: float, max_dd_pct: float, sharpe: float, sortino: Optional[float], is_tripped: bool, closed_trades: int = 0
    ) -> float:
        """One number for return and risk: deep drawdowns, very many trades and a tripped breaker cost points."""
        churn = max(0.0, (closed_trades - 50) / 100.0) * 1.5
        drawdown = max_dd_pct * 1.25 + (max_dd_pct / 15.0) ** 2 * 2.0
        return round(roi_pct * 2.0 + sharpe * 1.5 + (sortino or 0.0) - drawdown - churn - (50.0 if is_tripped else 0.0), 2)

    @classmethod
    def get_rankings(cls, portfolios: Dict[str, Portfolio]) -> List[CompetitorStats]:
        """The seats from the richest to the poorest. Equal ones are sorted by fitness."""
        table = []
        for pid, p in portfolios.items():
            sharpe, sortino = cls.calculate_sharpe_and_sortino(p)
            roi, tripped = p.roi_pct, p.is_circuit_breaker_tripped
            table.append(CompetitorStats(
                rank=0,
                portfolio_id=pid,
                name=p.name,
                equity=p.total_equity,
                roi_pct=roi,
                max_drawdown_pct=p.max_drawdown_pct,
                sharpe_ratio=sharpe,
                sortino_ratio=sortino or 0.0,
                profit_factor=p.profit_factor,
                win_rate_pct=cls.calculate_win_rate(p),
                total_trades=p.total_fills,
                closed_trades=p.closed_trades_count,
                fitness_score=cls.calculate_fitness(float(roi), float(p.max_drawdown_pct), sharpe, sortino, tripped, p.closed_trades_count),
                status="CIRCUIT_TRIPPED" if tripped else "ACTIVE",
            ))
        table.sort(key=lambda s: (s.equity, s.status == "ACTIVE", s.fitness_score, s.roi_pct, -s.max_drawdown_pct), reverse=True)
        for place, stats in enumerate(table, start=1):
            stats.rank = place
        return table
