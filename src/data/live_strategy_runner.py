"""Live trading of the five bots.

They decide once, when a 15-minute candle closes, by the same rules and filters that the backtest and evolution
use (src/competitors/signals.py). Between candles only stops, targets and time limits act, on every tick.
"""
from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Optional
import logging

from src.arena.order import FillEvent, OrderSide
from src.arena.portfolio import ZERO
from src.competitors.base import BaseCompetitor
from src.competitors.signals import (
    BASE_SEC, CHOP_LEVEL, CHOP_WINDOW, MAX_COST_R, RULES, Candles, Setup, atr, cost_in_r, latest_setup, opening_range, session_mean,
    trend_filters, trend_stop,
)
from src.data.quotes import COIN

if TYPE_CHECKING:
    from src.data.live_engine import LiveArenaEngine as Engine
else:
    Engine = object

logger = logging.getLogger(__name__)

# A setup is only taken this long after its candle closed; later the price has moved on.
SETUP_FRESH_SEC = 120.0
MIN_REST_SEC = 60.0
# Candles handed to the rules. The longest one looks back about ten days.
RULE_CANDLES = 2000
LOOKS_FOR = {"comp_agg": "a breakout", "comp_cons": "an overreaction", "comp_trail": "a new trend"}


def _way(side: int) -> str:
    return "long" if side > 0 else "short"


class LiveTradingMixin(Engine):
    """The part of the engine that trades: entries on closed candles, exits on every tick."""

    def _trade_tick(self, price: Decimal, high: Decimal, low: Decimal, open_price: Decimal, ts: float) -> None:
        """Stops and targets first, then time limits and trailing stops, then new entries."""
        for fill in self.broker.on_tick(price=price, high=high, low=low, timestamp=ts, open_price=open_price):
            self._note_fill(fill)
        for bot in self.bots:
            if not bot.portfolio.direction:
                continue
            bot.follow_price(self.broker, price, ts)
            limit = RULES[bot.portfolio_id].hold_sec
            if limit is not None and ts - self.position_entry_ts.setdefault(bot.portfolio_id, ts) >= limit:
                self._close_position(bot, ts)
        self.macro_commander.check_price(float(price))
        self._on_closed_candle(price, ts)

    def _note_fill(self, fill: FillEvent) -> None:
        """Remembers since when a position is open. After a close a bot rests before it may trade again."""
        pid = fill.portfolio_id
        logger.info("%s: %s %s %s at %s (%s, %+.2f)", pid, fill.action_label, fill.qty, COIN, fill.price, fill.reason.value, fill.realized_pnl)
        if not fill.is_closing_fill:
            self.position_entry_ts.setdefault(pid, fill.timestamp)
            return
        if not self.broker.portfolios[pid].direction:
            self.position_entry_ts.pop(pid, None)
        if pid not in RULES:  # the user needs no rest between trades
            return
        self.rest_until[pid] = fill.timestamp + max(MIN_REST_SEC, RULES[pid].rest_sec)
        self.intents[pid] = self._waiting_text(pid)
        gain = f"{'+' if fill.realized_pnl >= ZERO else '-'}${abs(fill.realized_pnl):,.2f}"
        self.macro_commander.record_strategy_action(
            pid, f"Closed {fill.position_side.value.lower()} {fill.qty.normalize():f} {COIN} at {fill.price:,.2f}, {gain}"
        )

    def _close_position(self, bot: BaseCompetitor, ts: float) -> bool:
        """Closes at market. Never blocked by filters: a position can always be closed."""
        ticket = bot.exit_ticket(self.broker, ts)
        fill = self.broker.submit_order(ticket) if ticket is not None else None
        if fill is not None:
            self._note_fill(fill)
        return fill is not None

    # --- Decisions on closed candles -----------------------------------------------

    def _on_closed_candle(self, price: Decimal, ts: float) -> None:
        """Runs once for each closed 15-minute candle: the stop of the trend bot, and new entries."""
        closed = self.book.closed
        ended = closed[-1]["t"] + BASE_SEC if closed else 0.0
        if not closed or ended == self._decided_at or ended > ts:
            return
        self._decided_at = ended
        self.base = Candles.of(closed[-RULE_CANDLES:])
        for bot in self.bots:
            pid = bot.portfolio_id
            if bot.portfolio.direction:
                self._refresh_stop(bot, ts)
                continue
            awake = ts - ended <= SETUP_FRESH_SEC and ts >= self.rest_until.get(pid, 0.0)
            setup = latest_setup(pid, self.base, bot.rule_genes) if awake else None
            if setup is None:
                self.intents[pid] = self._waiting_text(pid)
            else:
                self._open_position(bot, setup, price, ts)

    def _refresh_stop(self, bot: BaseCompetitor, ts: float) -> None:
        """Moves the trend bot's stop after each hour. Gives a momentum position from a saved session its distance back."""
        pid = bot.portfolio_id
        if pid not in ("comp_trail", "comp_agg"):
            return
        b, genes = self.base.every(RULES[pid].sec), bot.rule_genes
        if len(b) < 60:
            return
        if pid == "comp_trail":
            level = Decimal(f"{trend_stop(b, genes, bot.portfolio.direction)[-1]:.2f}")
            if bot.tighten_stop(self.broker, level, ts):
                logger.info("%s moved its stop to %s", bot.title, level)
        elif bot.trail_distance <= ZERO:
            bot.trail_distance = Decimal(f"{genes['exit_atr'] * atr(b)[-1]:.2f}")

    def _trend_objection(self, side: int) -> str:
        """Why the market is not one for the two trend bots, or '' when it is."""
        if self.base is None or len(self.base) <= CHOP_WINDOW or trend_filters(self.base, self.base.every(3600))[side][-1]:
            return ""
        straight = self.book.straightness
        return "prices move sideways" if straight is not None and straight < CHOP_LEVEL else "the hourly trend points the other way"

    def _open_position(self, bot: BaseCompetitor, setup: Setup, price: Decimal, ts: float) -> bool:
        """Sends a setup through the filters and to the exchange. Returns True when a position opened."""
        pid, side = bot.portfolio_id, OrderSide.BUY if setup.side > 0 else OrderSide.SELL
        objection = self._trend_objection(setup.side) if RULES[pid].filtered else ""
        if not objection and not self.macro_commander.allows(side):
            objection = "the news points the other way"
            self.macro_commander.record_strategy_action(pid, f"Wanted to go {_way(setup.side)}, stopped by the news")
        if not objection and cost_in_r(float(price), setup.stop) > MAX_COST_R:
            objection = "fees would eat too much of it"
        if objection:
            self.intents[pid] = f"Skipped a signal: {objection}"
            logger.info("%s skipped a %s signal: %s", bot.title, _way(setup.side), objection)
            return False
        size = Decimal(str(self.macro_commander.news_sizing_multiplier(bot.genome.news_sensitivity, side)))
        ticket = bot.entry_ticket(setup, price, self.broker, ts, size)
        fill = self.broker.submit_order(ticket) if ticket is not None else None
        if fill is None:
            return False
        bot.start_trail(setup, fill.price)
        self.position_entry_ts.pop(pid, None)
        self._note_fill(fill)
        self.macro_commander.record_strategy_action(pid, f"Opened {_way(setup.side)} {fill.qty.normalize():f} {COIN} at {fill.price:,.2f}")
        return True

    def _waiting_text(self, pid: str) -> str:
        """What a bot without a position is looking for, in words for its card."""
        minutes = RULES[pid].sec // 60
        every = "hour" if minutes == 60 else f"{minutes} min"
        levels: Optional[tuple[float, ...]] = None
        if self.base is not None and len(self.base):
            if pid == "comp_orb":
                high, low = opening_range(self.base, int(self.bot(pid).rule_genes["lookback"]))
                levels = (low[-1], high[-1]) if high[-1] == high[-1] else None  # NaN until today's range is complete
            elif pid == "comp_vwap":
                b = self.base.every(RULES[pid].sec)
                levels = (session_mean(b)[0][-1],) if len(b) else None
        if pid == "comp_orb":
            return f"Watches ${levels[0]:,.0f} to ${levels[1]:,.0f} every {every}" if levels else "Waits for the range from 13:30 UTC"
        if levels:
            return f"Waits for a stretch from ${levels[0]:,.0f}"
        return f"Looks for {LOOKS_FOR.get(pid, 'a setup')} every {every}"
