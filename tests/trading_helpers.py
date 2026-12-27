"""Shared by the tests that need open positions or a price history."""
from decimal import Decimal
import random
import time

from src.competitors.signals import Setup
from src.data.quotes import LiveQuote

DAY = 1_767_225_600.0  # 2026-01-01T00:00:00Z
RUNNERS = ("comp_agg", "comp_trail")  # these two trade without a fixed target


def setup_for(pid: str, side: int = 1, stop: float = 50.0, target: float = 100.0) -> Setup:
    return Setup(side, stop, None if pid in RUNNERS else target, 80.0 if pid == "comp_agg" else None)


def open_all(engine, price, ts, side: int = 1) -> None:
    """Opens every bot through the real entry path: filters, sizing, exchange."""
    price = Decimal(str(price))
    if engine.broker.current_price != price:
        engine.broker.on_tick(price, timestamp=ts)
    for bot in engine.bots:
        assert engine._open_position(bot, setup_for(bot.portfolio_id, side), price, ts), bot.portfolio_id


def quote(price, ts: float | None = None, spread="0.05") -> LiveQuote:
    price, half = Decimal(str(price)), Decimal(spread)
    return LiveQuote(price, price - half, price + half, price + 40, price - 60, Decimal("1.2"), "Test", time.time() if ts is None else ts)


def rows(closes, start: float = DAY, step: int = 900, wick: float = 1.0):
    """Candles as the engine keeps them. Each opens at the previous close."""
    out, prev = [], float(closes[0])
    for i, c in enumerate(closes):
        c = float(c)
        out.append({"t": start + i * step, "o": prev, "h": max(prev, c) + wick, "l": min(prev, c) - wick, "c": c})
        prev = c
    return out


def made_up_market(days: int = 60, seed: int = 4) -> list[dict]:
    """A made-up market with trends, pauses and jumps, so that every rule finds something."""
    rng = random.Random(seed)
    price, drift, closes = 3000.0, 0.0, []
    for i in range(days * 96):
        if i % 48 == 0:
            drift = rng.choice([-1.0, -0.4, 0.0, 0.0, 0.4, 1.0]) * 0.0012
        price *= 1.0 + drift + rng.gauss(0.0, 0.0022)
        closes.append(round(price, 2))
    return rows(closes, DAY, wick=3.0)
