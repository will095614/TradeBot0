"""The candles of the live market: those of 1, 5 and 15 minutes for the chart, and the closed ones of 15 minutes
that the bots decide on."""
from __future__ import annotations

from typing import Dict, Iterable, List, Optional
import math

import numpy as np

from src.competitors.signals import BASE_SEC, CHOP_WINDOW, Candles, atr, efficiency, smooth
from src.data.history import Candle

MINUTE = 60
CHART_CANDLES = 160  # what the widest chart has room for
KEPT_MINUTES = 1500  # a day and a bit, enough for a chart of 5-minute candles
SIGNAL_DAYS = 95  # of closed 15-minute candles, for the rules and for evolution
SIGNAL_CANDLES = SIGNAL_DAYS * 86400 // BASE_SEC


def put(candles: List[Candle], sec: int, t: float, o: float, h: float, l: float, c: float) -> bool:  # noqa: E741
    """Adds prices to the candle they belong to, in place. Returns True when they began a new one.
    What is older than the running candle comes too late and is left out."""
    start = float(t // sec * sec)
    if candles and start < candles[-1]["t"]:
        return False
    if candles and start == candles[-1]["t"]:
        now = candles[-1]
        now["h"], now["l"], now["c"] = max(now["h"], h), min(now["l"], l), c
        return False
    candles.append({"t": start, "o": o, "h": h, "l": l, "c": c})
    return True


class CandleBook:
    """Fed with every price. Knows nothing of the network: load_minutes and load_quarters take what was fetched."""

    def __init__(self) -> None:
        self.minutes: List[Candle] = []
        self.fives: List[Candle] = []
        self.quarters: List[Candle] = []
        self.closed: List[Candle] = []  # of 15 minutes, without gaps
        self.rsi: float = 50.0
        self.swing: float = 12.0  # how far a minute usually goes, in dollars (ATR)
        self.straightness: Optional[float] = None  # of the closed candles: 1 is a line, 0 goes nowhere

    def load_minutes(self, rows: Iterable[Candle]) -> None:
        """Takes over the past day. What the live prices made of the last minutes meanwhile goes on top."""
        live, self.minutes, self.fives, self.quarters = self.minutes, [], [], []
        for row in [*rows, *live]:
            self._add(**row)
        self._reach_back()
        self._measure()

    def load_quarters(self, rows: Iterable[Candle], now: float) -> bool:
        """Takes over closed 15-minute candles. Returns True when the newest one is among them."""
        known = {c["t"]: c for c in self.closed}
        known.update((r["t"], r) for r in rows if r["t"] + BASE_SEC <= now)
        self.closed = [known[t] for t in sorted(known)][-SIGNAL_CANDLES:]
        self._reach_back()
        self._judge()
        return bool(self.closed) and self.closed[-1]["t"] + 2 * BASE_SEC > now

    def tick(self, ts: float, o: float, h: float, l: float, c: float) -> bool:  # noqa: E741
        """Adds the prices of one moment. Returns True when 15 minutes have ended but their candle has holes, after
        a pause or a lost connection: it has to be fetched, because it would mislead the rules."""
        if not all(math.isfinite(v) and v > 0.0 for v in (ts, o, h, l, c)):
            return False
        before = self.minutes[-1]["t"] if self.minutes else ts
        self._add(ts, o, h, l, c)
        self._measure()
        end = ts // BASE_SEC * BASE_SEC
        return before < end and not self._close(end - BASE_SEC)

    def _add(self, t: float, o: float, h: float, l: float, c: float) -> None:  # noqa: E741
        if self.minutes and t // MINUTE * MINUTE < self.minutes[-1]["t"]:
            return
        for candles, sec, kept in ((self.minutes, MINUTE, KEPT_MINUTES), (self.fives, 5 * MINUTE, CHART_CANDLES), (self.quarters, BASE_SEC, CHART_CANDLES)):
            if put(candles, sec, t, o, h, l, c):
                del candles[:-kept]

    def _reach_back(self) -> None:
        """The minutes cover a day. The chart of 15 minutes shows more, so its older part comes from the closed candles."""
        first = self.quarters[0]["t"] if self.quarters else math.inf
        self.quarters = [dict(c) for c in self.closed[-CHART_CANDLES:] if c["t"] < first] + self.quarters

    def _close(self, start: float) -> bool:
        """Adds the 15-minute candle that began at start, made of its minutes. False when some are missing."""
        part = [m for m in self.minutes[-2 * BASE_SEC // MINUTE:] if start <= m["t"] < start + BASE_SEC]
        if not self.closed or self.closed[-1]["t"] != start - BASE_SEC or len(part) * MINUTE != BASE_SEC:
            return False
        self.closed.append({"t": start, "o": part[0]["o"], "h": max(m["h"] for m in part), "l": min(m["l"] for m in part), "c": part[-1]["c"]})
        del self.closed[:-SIGNAL_CANDLES]
        self._judge()
        return True

    def _judge(self) -> None:
        closes = np.array([c["c"] for c in self.closed[-CHOP_WINDOW - 1:]])
        self.straightness = float(efficiency(closes, CHOP_WINDOW)[-1]) if len(closes) > CHOP_WINDOW else None

    def _measure(self, n: int = 14) -> None:
        """Wilder's RSI and ATR of the newest minutes."""
        rows = self.minutes[-CHART_CANDLES:]
        if len(rows) <= n:
            return
        b = Candles.of(rows, MINUTE)
        moves = np.diff(b.c)
        up, down = (float(smooth(np.maximum(way * moves, 0.0), 1.0 / n)[-1]) for way in (1, -1))
        self.rsi = 50.0 if up == down == 0.0 else 100.0 * up / (up + down)
        self.swing = float(atr(b, n)[-1])

    # --- For the page ----------------------------------------------------------------------

    def charts(self) -> Dict[str, List[Candle]]:
        """What the chart shows, by the name the page knows it by."""
        return {"candles": self.minutes[-CHART_CANDLES:], "candles_5m": self.fives, "candles_15m": self.quarters}
