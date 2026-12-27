"""The five bots: who they are, how large they trade and what they may borrow. When they trade is in signals.py."""
from __future__ import annotations

from decimal import Decimal

from src.competitors.base import BaseCompetitor, CompetitorGenome


class AggressiveCompetitor(BaseCompetitor):
    """Momentum breakout on 30-minute candles.

    Enters when a candle closes beyond the range of the last 30 candles while the market moves in a straight
    line, and lets the trade run: no target, the stop follows the best price.
    """
    portfolio_id, title = "comp_agg", "Aggressive"
    GENOME = CompetitorGenome(Decimal("0.70"), Decimal("0.025"), leverage=Decimal("3.0"), news_sensitivity=0.8)


class ConservativeCompetitor(BaseCompetitor):
    """Reversal after an overreaction, on 1-hour candles.

    Waits for a two-day move that is large for the current market and trades the other way once a candle
    closes against it. Fixed target, out after 48 hours.
    """
    portfolio_id, title = "comp_cons", "Conservative"
    GENOME = CompetitorGenome(Decimal("0.25"), Decimal("0.010"), leverage=Decimal("1.0"), news_sensitivity=0.3)


class TrailingGuardCompetitor(BaseCompetitor):
    """Trend following on 1-hour candles.

    Enters when the fast average crosses the slow one. No target: after each closed hour the stop follows the
    slow average and never moves back.
    """
    portfolio_id, title = "comp_trail", "Trailing Guard"
    GENOME = CompetitorGenome(Decimal("0.40"), Decimal("0.015"), leverage=Decimal("2.0"), news_sensitivity=0.5)


class ORBCompetitor(BaseCompetitor):
    """Opening range breakout on 15-minute candles.

    Takes the range of the first hour after the US open (13:30-14:30 UTC) and trades a clear close beyond it in
    the direction of the hourly trend. Fixed target, out after 24 hours.
    """
    portfolio_id, title = "comp_orb", "ORB Breakout"
    GENOME = CompetitorGenome(Decimal("0.45"), Decimal("0.015"), leverage=Decimal("2.5"), news_sensitivity=1.0)


class SessionMeanPullbackCompetitor(BaseCompetitor):
    """Return to the session mean, on 30-minute candles.

    When the price is stretched far from its average since 00:00 UTC and turns back, trades towards that
    average. Out after 12 hours.
    """
    portfolio_id, title = "comp_vwap", "Session Mean"
    GENOME = CompetitorGenome(Decimal("0.50"), Decimal("0.018"), leverage=Decimal("1.0"), news_sensitivity=0.3)


ALL_BOTS = (AggressiveCompetitor, ConservativeCompetitor, TrailingGuardCompetitor, ORBCompetitor, SessionMeanPullbackCompetitor)
