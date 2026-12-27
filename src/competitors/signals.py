"""Entry and exit rules of the five bots.

One source for live trading and for the evolution tests, so what is tested is
what trades. Every rule reads closed candles only and can never see the future.

Prices here are statistics (floats). Order prices, sizes and balances are
computed from them in Decimal by the competitors and the broker.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

BASE_SEC = 900  # everything is built from closed 15-minute candles
# One side of a trade: 0.05% fee plus typical slippage of the simulated broker.
SIDE_COST = 0.00063
# A trade whose costs eat more than this share of its risk is not worth taking.
MAX_COST_R = 0.25
# Trend filters: below this efficiency the 15-minute chart goes nowhere.
CHOP_WINDOW = 20
CHOP_LEVEL = 0.25
# Opening range: starts with the US cash session, when ETH volume picks up.
ORB_OPEN_MIN = 13 * 60 + 30
ORB_LAST_ENTRY_MIN = 20 * 60


@dataclass(frozen=True)
class Candles:
    """Closed candles of one length, oldest first."""
    sec: int
    t: np.ndarray
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray  # noqa: E741
    c: np.ndarray

    def __len__(self) -> int:
        return len(self.t)

    @classmethod
    def of(cls, rows: Sequence[Mapping[str, Any]], sec: int = BASE_SEC) -> "Candles":
        a = np.array([[r["t"], r["o"], r["h"], r["l"], r["c"]] for r in rows], dtype=np.float64).reshape(-1, 5)
        return cls(sec, *a.T)

    def every(self, sec: int) -> "Candles":
        """Longer candles. A group with a missing part is left out."""
        k = sec // self.sec
        if k == 1:
            return self
        slot = self.t // sec
        first = np.flatnonzero(np.r_[True, slot[1:] != slot[:-1]]) if len(slot) else np.empty(0, dtype=int)
        full = first[np.diff(np.r_[first, len(slot)]) == k]
        take = full[:, None] + np.arange(k)
        return Candles(sec, slot[full] * sec, self.o[full], self.h[take].max(1), self.l[take].min(1), self.c[full + k - 1])


@dataclass(frozen=True)
class Setup:
    """A trade to open now. Distances are in price."""
    side: int  # 1 long, -1 short
    stop: float
    target: Optional[float] = None
    trail: Optional[float] = None


@dataclass(frozen=True)
class Gene:
    default: float
    low: float
    high: float
    step: float
    shown_as: str  # key in the interface, which carries the unit


@dataclass(frozen=True)
class Rule:
    """When a bot enters, and how long it stays."""
    sec: int
    # Whether the shared chop and 1-hour filters apply. Not to the reversal bots, which trade
    # against the last move, and not to the momentum bot: it has its own, stricter test for a
    # straight market, and a second filter only made it enter later.
    filtered: bool
    signals: Callable[..., Tuple[np.ndarray, ...]]
    genes: Dict[str, Gene]
    hold_sec: Optional[int] = None
    rest_sec: int = 0


# --- Indicators ------------------------------------------------------------------

def smooth(x: np.ndarray, alpha: float) -> np.ndarray:
    """Exponential average, seeded with the first value."""
    out = np.empty(len(x))
    prev = x[0] if len(x) else 0.0
    for i, v in enumerate(x.tolist()):
        prev += alpha * (v - prev)
        out[i] = prev
    return out


def ema(x: np.ndarray, n: float) -> np.ndarray:
    return smooth(x, 2.0 / (n + 1.0))


def atr(b: Candles, n: int = 14) -> np.ndarray:
    prev = np.r_[b.c[:1], b.c[:-1]]
    return smooth(np.maximum(b.h, prev) - np.minimum(b.l, prev), 1.0 / n)


def window(x: np.ndarray, n: int, fn: Callable[..., np.ndarray]) -> np.ndarray:
    """fn over the last n values, NaN until there are n of them."""
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        out[n - 1:] = fn(np.lib.stride_tricks.sliding_window_view(x, n), axis=1)
    return out


def efficiency(c: np.ndarray, n: int = 20) -> np.ndarray:
    """How straight the last n moves were: 1 is a line, 0 goes nowhere."""
    steps = np.abs(np.diff(c, prepend=c[:1]))
    net = np.abs(c - np.r_[np.full(min(n, len(c)), np.nan), c[:-n]])
    return net / np.maximum(window(steps, n, np.sum), 1e-9)


def shift(x: np.ndarray) -> np.ndarray:
    return np.r_[np.nan, x[:-1]]


def fresh(side: np.ndarray) -> np.ndarray:
    """Only the first candle of each run of the same signal."""
    return np.where(side != np.r_[0, side[:-1]], side, 0)


def session_mean(b: Candles) -> Tuple[np.ndarray, np.ndarray]:
    """Average typical price since 00:00 UTC, and minutes since then."""
    day = b.t // 86400
    first = np.flatnonzero(np.r_[True, day[1:] != day[:-1]]) if len(b) else np.empty(0, dtype=int)
    start = np.repeat(first, np.diff(np.r_[first, len(b)]))
    total = np.r_[0.0, np.cumsum((b.h + b.l + b.c) / 3.0)]
    i = np.arange(len(b))
    return (total[i + 1] - total[start]) / (i + 1 - start), (b.t % 86400) / 60.0


def opening_range(b: Candles, minutes: int) -> Tuple[np.ndarray, np.ndarray]:
    """High and low of the day's opening range, NaN while it is still forming."""
    minute = (b.t % 86400) / 60.0
    inside = (minute >= ORB_OPEN_MIN) & (minute < ORB_OPEN_MIN + minutes)
    hi, lo = np.full(len(b), np.nan), np.full(len(b), np.nan)
    need = minutes * 60 // b.sec
    days = b.t // 86400
    for d in np.unique(days[inside]):
        r = np.flatnonzero(inside & (days == d))
        if len(r) == need:
            after = np.flatnonzero((days == d) & (minute >= ORB_OPEN_MIN + minutes))
            hi[after], lo[after] = b.h[r].max(), b.l[r].min()
    return hi, lo


def cost_in_r(price: float, stop_distance: float) -> float:
    """Fees and slippage of a round trip, as a share of the amount at risk."""
    return 2.0 * SIDE_COST * price / stop_distance if stop_distance > 0 else float("inf")


def trend_filters(base: Candles, hours: Candles) -> Dict[int, np.ndarray]:
    """For each 15-minute candle, whether the shared filters allow a long (1) or a short (-1).

    Same tests as the live chop gate and 1-hour trend gate.
    """
    chop = efficiency(base.c, CHOP_WINDOW) < CHOP_LEVEL
    if len(hours) < 50:
        return {1: ~chop, -1: ~chop}
    fast, slow = ema(hours.c, 50), ema(hours.c, 200)
    up, down = (hours.c > fast) & (fast >= slow), (hours.c < fast) & (fast <= slow)
    last = np.searchsorted(hours.t + hours.sec, base.t + base.sec, side="right") - 1
    known, pick = last >= 49, np.maximum(last, 0)
    return {1: ~chop & ~(known & down[pick]), -1: ~chop & ~(known & up[pick])}


# --- Rules: (candles, hourly candles, genes) -> side, stop, target, trail ----------

def _momentum(b: Candles, hours: Candles, g: Mapping[str, float]) -> Tuple[np.ndarray, ...]:
    """Close beyond the recent range while the market moves in a straight line."""
    n, a = int(g["lookback"]), atr(b)
    up = b.c > shift(window(b.h, n, np.max))
    down = b.c < shift(window(b.l, n, np.min))
    side = np.where(efficiency(b.c) > g["entry_level"], up.astype(int) - down.astype(int), 0)
    return side, g["stop_atr"] * a, None, g["exit_atr"] * a


def _trend(b: Candles, hours: Candles, g: Mapping[str, float]) -> Tuple[np.ndarray, ...]:
    """The fast hourly average crosses the slow one. The stop then follows the slow one."""
    slow = g["lookback"]
    side = fresh(np.sign(ema(b.c, slow / 4.0) - ema(b.c, slow)).astype(int))
    side[: int(slow)] = 0
    return side, g["stop_atr"] * atr(b), None, None


def trend_stop(b: Candles, g: Mapping[str, float], side: int) -> np.ndarray:
    """Where the trend bot's stop belongs after each closed hour."""
    return ema(b.c, g["lookback"]) - side * g["exit_atr"] * atr(b)


def _opening(b: Candles, hours: Candles, g: Mapping[str, float]) -> Tuple[np.ndarray, ...]:
    """Break out of the opening range, in the direction of the hourly trend."""
    hi, lo = opening_range(b, int(g["lookback"]))
    last = np.searchsorted(hours.t + hours.sec, b.t + b.sec, side="right") - 1
    known = last >= 0
    pick = np.maximum(last, 0)
    a, trend = (np.where(known, x[pick], np.nan) if len(hours) else np.full(len(b), np.nan) for x in (atr(hours), ema(hours.c, 48)))
    side = fresh((b.c > hi + 0.25 * a).astype(int) - (b.c < lo - 0.25 * a).astype(int))
    ok = (side * (b.c - trend) > 0) & (efficiency(b.c) > g["entry_level"]) & ((b.t % 86400) / 60.0 < ORB_LAST_ENTRY_MIN)
    return np.where(ok, side, 0), g["stop_atr"] * a, g["exit_atr"] * a, None


def _turned(b: Candles, side: np.ndarray) -> np.ndarray:
    """Keep a signal only when the candle already closed in its direction."""
    return np.where(np.sign(b.c - b.o) == side, side, 0)


def _mean_fade(b: Candles, hours: Candles, g: Mapping[str, float]) -> Tuple[np.ndarray, ...]:
    """Price is stretched far from the session mean and starts back towards it."""
    mean, minute = session_mean(b)
    a = atr(b)
    gap = (b.c - mean) / np.maximum(a, 1e-9)
    side = (gap < -g["entry_level"]).astype(int) - (gap > g["entry_level"]).astype(int)
    return np.where(minute >= 60, _turned(b, side), 0), g["stop_atr"] * a, g["exit_atr"] * np.abs(b.c - mean), None


def _overreach(b: Candles, hours: Candles, g: Mapping[str, float]) -> Tuple[np.ndarray, ...]:
    """A move over about two days that is large for this market, and has begun to turn."""
    n = int(g["lookback"])
    move = b.c / np.r_[np.full(min(n, len(b)), np.nan), b.c[:-n]] - 1.0
    usual = window(np.diff(np.log(b.c), prepend=np.log(b.c[:1])), 168, np.std) * n ** 0.5
    z = move / np.maximum(usual, 1e-9)
    a = atr(b)
    side = (z < -g["entry_level"]).astype(int) - (z > g["entry_level"]).astype(int)
    return _turned(b, side), g["stop_atr"] * a, g["exit_atr"] * a, None


# Defaults sit in the middle of ranges that all held up in testing, not on the best single value.
RULES: Dict[str, Rule] = {
    "comp_agg": Rule(1800, False, _momentum, {
        "lookback": Gene(30, 20, 48, 2, "breakout_candles"),
        "entry_level": Gene(0.40, 0.30, 0.50, 0.05, "min_efficiency"),
        "stop_atr": Gene(2.5, 2.0, 3.5, 0.25, "stop_atr"),
        "exit_atr": Gene(4.0, 3.0, 6.0, 0.5, "trail_atr")}),
    "comp_trail": Rule(3600, True, _trend, {
        "lookback": Gene(48, 36, 72, 4, "slow_average_hours"),
        "stop_atr": Gene(3.0, 2.0, 3.5, 0.25, "stop_atr"),
        "exit_atr": Gene(1.5, 1.0, 2.5, 0.25, "trail_atr")}),
    "comp_orb": Rule(900, True, _opening, {
        "lookback": Gene(60, 30, 90, 15, "range_minutes"),
        "entry_level": Gene(0.35, 0.25, 0.50, 0.05, "min_efficiency"),
        "stop_atr": Gene(2.0, 1.5, 3.0, 0.25, "stop_atr"),
        "exit_atr": Gene(4.0, 3.0, 6.0, 0.5, "target_atr")}, hold_sec=86400, rest_sec=14400),
    "comp_vwap": Rule(1800, False, _mean_fade, {
        "entry_level": Gene(4.5, 3.5, 6.0, 0.25, "stretch_atr"),
        "stop_atr": Gene(2.0, 1.5, 3.0, 0.25, "stop_atr"),
        "exit_atr": Gene(1.0, 0.7, 1.2, 0.1, "target_share")}, hold_sec=43200),
    "comp_cons": Rule(3600, False, _overreach, {
        "lookback": Gene(48, 36, 72, 4, "move_hours"),
        "entry_level": Gene(1.25, 1.0, 2.0, 0.125, "move_size"),
        "stop_atr": Gene(3.0, 2.0, 3.5, 0.25, "stop_atr"),
        "exit_atr": Gene(6.0, 4.0, 8.0, 0.5, "target_atr")}, hold_sec=172800, rest_sec=14400),
}


def genes_of(pid: str, genome: Any = None) -> Dict[str, float]:
    """The bot's genes. Zero or missing means its default; anything out of range is pulled back in."""
    out = {}
    for name, gene in RULES[pid].genes.items():
        value = float(getattr(genome, name, 0) or 0)
        out[name] = min(gene.high, max(gene.low, value)) if value > 0 else gene.default
    return out


def setups(pid: str, base: Candles, genes: Mapping[str, float], last_only: bool = False) -> Dict[float, Setup]:
    """Every trade the rule asks for, by the time its candle closed. Filters are not applied here."""
    rule = RULES[pid]
    b = base.every(rule.sec)
    if len(b) < 60:
        return {}
    side, *dist = rule.signals(b, base.every(3600), genes)
    out: Dict[float, Setup] = {}
    for i in ([len(b) - 1] if last_only else np.flatnonzero(side)):
        stop, target, trail = (None if d is None else float(d[i]) for d in dist)
        if side[i] and stop is not None and 0 < stop < float("inf") and (target is None or 0 < target < float("inf")):
            out[float(b.t[i]) + b.sec] = Setup(int(side[i]), stop, target, trail)
    return out


def latest_setup(pid: str, base: Candles, genes: Mapping[str, float]) -> Optional[Setup]:
    """The trade the newest closed candle asks for. None while this bot's own candle is still open."""
    return setups(pid, base, genes, last_only=True).get(float(base.t[-1]) + base.sec) if len(base) else None


def backtest(pid: str, base: Candles, genes: Mapping[str, float]) -> np.ndarray:
    """Replays one bot over 15-minute candles. Returns rows of (exit time, result in R after costs).

    Entries fill at the next candle's open. When a candle touches both the stop
    and the target, the stop counts.
    """
    rule = RULES[pid]
    b, hours = base.every(rule.sec), base.every(3600)
    if len(b) < 60:
        return np.empty((0, 2))
    side, stop, target, trail = rule.signals(b, hours, genes)
    if rule.filtered:
        ok = trend_filters(base, hours)
        at = np.minimum(np.searchsorted(base.t, b.t + b.sec - base.sec), len(base) - 1)
        side = np.where(np.where(side > 0, ok[1][at], ok[-1][at]), side, 0)
    follow = {d: trend_stop(b, genes, d) for d in (1, -1)} if pid == "comp_trail" else None
    start = np.searchsorted(base.t, b.t + b.sec)
    t, o, h, lo = base.t, base.o, base.h, base.l
    rows: List[Tuple[float, float]] = []
    free, n = 0, len(base)
    for i in np.flatnonzero(side):
        s = int(start[i])
        if s < free or s >= n or not np.isfinite(stop[i]) or stop[i] <= 0:
            continue
        d, entry, risk = int(side[i]), float(o[s]), float(stop[i])
        if cost_in_r(entry, risk) > MAX_COST_R:
            continue
        level = entry - d * risk
        goal = entry + d * float(target[i]) if target is not None else None
        best, end, k = entry, n if rule.hold_sec is None else min(n, s + rule.hold_sec // base.sec), int(i)
        exit_price = None
        for j in range(s, end):
            if (lo[j] <= level) if d > 0 else (h[j] >= level):
                exit_price = min(o[j], level) if d > 0 else max(o[j], level)
            elif goal is not None and ((h[j] >= goal) if d > 0 else (lo[j] <= goal)):
                exit_price = goal
            if exit_price is not None:
                break
            if trail is not None:
                best = max(best, h[j]) if d > 0 else min(best, lo[j])
                level = max(level, best - trail[i]) if d > 0 else min(level, best + trail[i])
            if follow is not None and k + 1 < len(b) and t[j] + base.sec >= b.t[k + 1] + b.sec:
                k += 1
                level = max(level, follow[d][k]) if d > 0 else min(level, follow[d][k])
        else:
            j = end - 1
            exit_price = float(base.c[j])
        gain = d * (exit_price / entry - 1.0) - 2.0 * SIDE_COST
        rows.append((float(t[j]), gain * entry / risk))
        free = j + 1 + rule.rest_sec // base.sec
    return np.array(rows, dtype=np.float64).reshape(-1, 2)
