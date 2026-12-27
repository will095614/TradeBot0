"""Past candles of ETH/USD, from the same exchanges as the live prices and in the same order, so that history
and live prices join without a jump between two markets."""
from __future__ import annotations

from typing import Any, Callable, Dict, List
import logging
import time

import requests

from src import paths
from src.data.quotes import USER_AGENT

logger = logging.getLogger(__name__)

Candle = Dict[str, float]  # t: when it opened, in seconds; o, h, l, c: its prices
Ask = Callable[[str, Dict[str, Any]], Any]
FEWEST = 20  # an answer with less is no history


def _binance(ask: Ask, minutes: int, want: int) -> List[list]:
    rows: List[list] = []
    before: Dict[str, Any] = {}
    interval = f"{minutes // 60}h" if minutes >= 60 else f"{minutes}m"
    while len(rows) < want:
        page = ask("https://api.binance.com/api/v3/klines", {"symbol": "ETHUSDT", "interval": interval, "limit": min(1000, want - len(rows)), **before})
        if not page:
            break
        rows = [[k[0] / 1000.0, *k[1:5]] for k in page] + rows
        before = {"endTime": int(page[0][0]) - 1}
    return rows


def _kraken(ask: Ask, minutes: int, want: int) -> List[list]:
    result = ask("https://api.kraken.com/0/public/OHLC", {"pair": "ETHUSD", "interval": minutes})["result"]
    return [row[:5] for name, rows in result.items() if name != "last" for row in rows]


def _coinbase(ask: Ask, minutes: int, want: int) -> List[list]:
    rows: List[list] = []
    end, step = int(time.time()), 300 * minutes * 60
    for _ in range(min(10, -(-want // 300))):
        page = ask("https://api.exchange.coinbase.com/products/ETH-USD/candles", {"granularity": minutes * 60, "start": end - step, "end": end})
        if not page:
            break
        rows += [[t, open_, high, low, close] for t, low, high, open_, close, *_ in page]
        end -= step
    return rows


def clean(rows: List[list]) -> List[Candle]:
    """Sorted by time, one candle for each, without impossible values."""
    candles: Dict[float, Candle] = {}
    for row in rows:
        t, o, h, l, c = map(float, row)  # noqa: E741
        if all(0.0 < v < float("inf") for v in (t, o, h, l, c)):
            candles[t] = {"t": t, "o": o, "h": max(o, h, l, c), "l": min(o, h, l, c), "c": c}
    return [candles[t] for t in sorted(candles)]


def fetch_candles(minutes: int, days: int) -> List[Candle]:
    """The candles of the past days, oldest first, the running one included. [] when no exchange answers."""
    if paths.offline():
        return []
    want = max(FEWEST, days * 1440 // minutes)
    with requests.Session() as session:
        session.headers["User-Agent"] = USER_AGENT

        def ask(url: str, params: Dict[str, Any]) -> Any:
            with session.get(url, params=params, timeout=(3.05, 6.0)) as response:
                response.raise_for_status()
                return response.json()

        for source in (_binance, _kraken, _coinbase):
            try:
                candles = clean(source(ask, minutes, want))[-want:]
            except Exception as e:
                logger.debug("No candles from %s: %s", source.__name__[1:], e)
                continue
            if len(candles) >= FEWEST:
                return candles
    logger.warning("No exchange returned candles (%d days of %d minutes)", days, minutes)
    return []
