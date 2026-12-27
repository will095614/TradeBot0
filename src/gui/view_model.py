"""What the page shows, built from the engine once a second, and what of it the page does not have yet."""
from __future__ import annotations

from bisect import bisect_right
from typing import TYPE_CHECKING, Any, Dict, List, Optional
import math
import threading
import time

from src.arena.leaderboard import CompetitorStats, Leaderboard
from src.arena.manual_seat import SEAT_ID
from src.arena.order import ExecutionReason, FillEvent, OrderSide
from src.competitors.signals import CHOP_LEVEL, RULES

if TYPE_CHECKING:
    from src.data.live_engine import LiveArenaEngine

CURVE_POINTS = 60
SHOWN_FILLS = 60
ACTIVITY_STEPS, ACTIVITY_STEP_SEC = 12, 300
REASONS = {
    ExecutionReason.STOP_LOSS: "Stop Loss",
    ExecutionReason.TAKE_PROFIT: "Take Profit",
    ExecutionReason.TRAILING_STOP: "Trailing Stop",
    ExecutionReason.CIRCUIT_BREAKER: "Circuit Breaker",
    ExecutionReason.LIQUIDATION: "Margin Liquidation",
}


def finite(value: Any, default: float = 0.0) -> float:
    """A number the page can read: its JSON knows no NaN and no Infinity."""
    number = float(value)
    return number if math.isfinite(number) else default


# --- Seats ---------------------------------------------------------------------------------


def _curve(history: List[tuple]) -> List[float]:
    """The equity at evenly spaced moments from the first to the last."""
    if len(history) <= CURVE_POINTS:
        return [finite(equity) for _, equity in history]
    times = [t for t, _ in history]
    step = (times[-1] - times[0]) / (CURVE_POINTS - 1)
    return [finite(history[bisect_right(times, times[0] + step * i) - 1][1]) for i in range(CURVE_POINTS - 1)] + [finite(history[-1][1])]


def _seat(engine: LiveArenaEngine, seat: Any, stats: CompetitorStats) -> Dict[str, Any]:
    """What every seat shows, bot or user: account, open position and results."""
    p, pid = seat.portfolio, seat.portfolio_id
    stop, target = (orders.get(pid) for orders in (engine.broker.active_stops, engine.broker.active_targets))
    return {
        "id": pid,
        "equity": finite(stats.equity),
        "cash": finite(p.cash),
        "curve": _curve(p.equity_history),
        "roi_pct": finite(stats.roi_pct),
        "side": p.direction,
        "qty": finite(p.position_qty),
        "entry_price": finite(p.avg_entry_price) if p.direction else None,
        "opened_at": engine.position_entry_ts.get(pid) if p.direction else None,
        "unrealized_pnl": finite(p.unrealized_pnl),
        "stop_loss": finite(stop.price) if stop else None,
        "take_profit": finite(target.price) if target else None,
        "leverage": finite(seat.genome.leverage),
        "closed_trades": stats.closed_trades,
        "win_rate_pct": finite(stats.win_rate_pct),
        "max_dd_pct": finite(stats.max_drawdown_pct),
        "sharpe": finite(stats.sharpe_ratio),
        "fitness": finite(stats.fitness_score),
        "stopped": p.is_circuit_breaker_tripped,
    }


def _bot(engine: LiveArenaEngine, bot: Any, stats: CompetitorStats) -> Dict[str, Any]:
    """A seat plus what only bots have: the settings that evolve, and what they wait for."""
    genes = RULES[bot.portfolio_id].genes
    return {
        **_seat(engine, bot, stats),
        "generation": bot.genome.generation,
        "intent": engine.intents[bot.portfolio_id],
        "settings": {
            "leverage": finite(bot.genome.leverage),
            "position_ratio_pct": round(finite(bot.genome.position_ratio) * 100.0, 2),
            **{genes[name].shown_as: round(value, 3) for name, value in bot.rule_genes.items()},
        },
    }


def _user(engine: LiveArenaEngine, stats: CompetitorStats) -> Dict[str, Any]:
    """The sixth seat, with the limit order that is still waiting."""
    order = engine.you.waiting(engine.broker)
    return {
        **_seat(engine, engine.you, stats),
        "order": None if order is None else {
            "side": 1 if order.side == OrderSide.BUY else -1,
            "qty": finite(order.qty),
            "price": finite(order.price),
            "stop_loss": finite(order.stop_loss) if order.stop_loss else None,
            "take_profit": finite(order.take_profit) if order.take_profit else None,
            "leverage": finite(engine.you.genome.leverage),
            "placed_at": order.timestamp,
        },
    }


# --- Trades ----------------------------------------------------------------------------------


def fill_row(f: FillEvent) -> Dict[str, Any]:
    """One trade as the page and the export show it."""
    return {
        "seq": f.fill_seq,
        "ts": f.timestamp,
        "time": time.strftime("%H:%M:%S", time.localtime(f.timestamp)),
        "seat": f.portfolio_id,
        "is_entry": not f.is_closing_fill,
        "side": -1 if "SHORT" in f.action_label else 1,
        "qty": finite(f.qty),
        "price": finite(f.price),
        "pnl": finite(f.realized_pnl) if f.is_closing_fill else None,
        "reason": REASONS.get(f.reason, "Strategy Signal"),
    }


def _activity(fills: List[FillEvent], now: float) -> Dict[str, List[int]]:
    """Trades of the last hour of each seat that traded, counted in steps of five minutes."""
    end, counts = int(now // ACTIVITY_STEP_SEC), {}
    for f in fills:
        step = ACTIVITY_STEPS - 1 - (end - int(f.timestamp // ACTIVITY_STEP_SEC))
        if 0 <= step < ACTIVITY_STEPS:
            counts.setdefault(f.portfolio_id, [0] * ACTIVITY_STEPS)[step] += 1
    return counts


# --- The whole state -----------------------------------------------------------------------------


def _market(engine: LiveArenaEngine) -> Dict[str, Any]:
    """How the market moves, and how much of the bots' equity is at work."""
    accounts, book = [b.portfolio for b in engine.bots], engine.book
    equity = sum(finite(p.total_equity) for p in accounts)
    at_work = sum(finite(p.position_qty * (engine.broker.current_price or p.avg_entry_price)) for p in accounts)
    return {
        "rsi": round(finite(book.rsi, 50.0), 2),
        "swing": round(finite(book.swing), 2),
        "straightness": None if book.straightness is None else round(finite(book.straightness), 4),
        "straight_enough": CHOP_LEVEL,
        "leverage_used": round(at_work / equity, 3) if equity > 0.0 else 0.0,
    }


def build(engine: LiveArenaEngine) -> Dict[str, Any]:
    """Everything the page shows. The caller holds the engine's lock. Nothing in it is changed later."""
    q, news, now = engine.quote, engine.macro_commander, time.time()
    rankings = Leaderboard.get_rankings({b.portfolio_id: b.portfolio for b in engine.bots})
    you = Leaderboard.get_rankings({SEAT_ID: engine.you.portfolio})[0]
    left = max(0.0, engine.auto_evolve_interval_sec - engine.evolve_clock)
    return {
        "paused": engine.paused,
        "market_online": engine.market_online,
        "is_bootstrapped": engine.is_bootstrapped,
        "live_orders_enabled": engine.live_orders_enabled,
        "generation": engine.generation,
        "quote": {name: finite(getattr(q, name)) if q else 0.0 for name in ("price", "bid", "ask", "high_24h", "low_24h", "change_24h_pct")},
        "market": _market(engine),
        "strategies": [_bot(engine, engine.bot(r.portfolio_id), r) for r in rankings],
        "you": _user(engine, you),
        "fills": [fill_row(f) for f in reversed(engine.fill_records[-SHOWN_FILLS:])],
        "activity": _activity(engine.fill_records, now),
        **{name: [dict(c) for c in rows] for name, rows in engine.book.charts().items()},
        "direction": news.direction(),
        "events": news.shown_events(),
        "ai": {**news.ai_status(), "reading": engine.reading_news},
        "evolution": {
            "enabled": engine.auto_evolve_enabled,
            "interval_sec": engine.auto_evolve_interval_sec,
            "next_sec": int(left),
            "next_trades": max(0, engine.trades_per_evolution - engine.closed_since_evolve),
            "events": engine.evolution_events,
        },
        "preload_intel_articles": engine.preload_intel_articles,
    }


class Publisher:
    """Leaves out of an answer what the page already has: it keeps a list that is missing. Of a chart only the
    running candle changes from second to second, so only that is sent, under "running"."""

    CHARTS = ("candles", "candles_5m", "candles_15m")
    LISTS = ("fills", "events")

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sent: Optional[Dict[str, Any]] = None

    def delta(self, state: Dict[str, Any], force_full: bool = False) -> Dict[str, Any]:
        with self._lock:
            before, self._sent = self._sent, state
        if force_full or before is None:
            return state
        out = {name: value for name, value in state.items() if name not in self.LISTS or value != before[name]}
        running = {}
        for name in self.CHARTS:
            now, was = state[name], before[name]
            if now and len(now) == len(was) and now[-1]["t"] == was[-1]["t"] and now[:-1] == was[:-1]:
                running[name] = out.pop(name)[-1]
        return {**out, "running": running}
