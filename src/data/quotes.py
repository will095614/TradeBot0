"""Live prices of ETH/USD: what a quote is, and the exchanges that are asked while the stream is silent."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Dict, Optional
import logging
import time

import requests

from src import paths

logger = logging.getLogger(__name__)

SYMBOL, COIN = "ETH/USD", "ETH"
USER_AGENT = "TradeBot0-LiveArena/4.0"
QUOTE_STALE_SEC = 5.0  # an older quote is never traded on
REST_SEC = 15.0  # an exchange that did not answer is left alone this long
CENT, ZERO = Decimal("0.01"), Decimal("0")


@dataclass(frozen=True)
class LiveQuote:
    price: Decimal
    bid: Decimal
    ask: Decimal
    high_24h: Decimal
    low_24h: Decimal
    change_24h_pct: Decimal
    source: str
    timestamp: float

    def is_fresh(self, now: float) -> bool:
        return now - self.timestamp <= QUOTE_STALE_SEC


def _number(raw: Any) -> Optional[Decimal]:
    """A finite number of an exchange, to the cent. None for anything else."""
    try:
        value = Decimal(str(raw)).quantize(CENT)
    except (InvalidOperation, ValueError):
        return None
    return value if value.is_finite() else None


def valid_quote(source: str, price: Any, bid: Any = None, ask: Any = None, high: Any = None, low: Any = None, change: Any = None) -> Optional[LiveQuote]:
    """A quote from the raw answer of an exchange, or None without a usable price. A missing or impossible
    detail is replaced by the price itself, so nothing odd ever reaches the simulated exchange."""
    now = _number(price)
    if now is None or now <= ZERO:
        return None

    def or_price(raw: Any) -> Decimal:
        value = _number(raw)
        return value if value is not None and value > ZERO else now

    bid, ask = or_price(bid), or_price(ask)
    if bid > ask:
        bid = ask = now
    return LiveQuote(now, bid, ask, or_price(high), or_price(low), _number(change) or ZERO, source, time.time())


# --- The exchanges, in the order they are asked --------------------------------------

Get = Callable[[str], Any]


def _change(price: Any, open_: Any) -> Optional[Decimal]:
    now, before = _number(price), _number(open_)
    return (now - before) / before * 100 if now and before else None


def _binance(get: Get) -> Optional[LiveQuote]:
    q = get("https://api.binance.com/api/v3/ticker/24hr?symbol=ETHUSDT")
    return valid_quote("Binance", q["lastPrice"], q.get("bidPrice"), q.get("askPrice"), q.get("highPrice"), q.get("lowPrice"), q.get("priceChangePercent"))


def _kraken(get: Get) -> Optional[LiveQuote]:
    # c: last trade, b and a: best bid and ask, h and l: today's and those of the last 24 hours, o: opening price
    q = next(iter(get("https://api.kraken.com/0/public/Ticker?pair=ETHUSD")["result"].values()))
    price = q["c"][0]
    return valid_quote("Kraken", price, q["b"][0], q["a"][0], q["h"][1], q["l"][1], _change(price, q["o"]))


def _coinbase(get: Get) -> Optional[LiveQuote]:
    q = get("https://api.exchange.coinbase.com/products/ETH-USD/ticker")
    try:
        day = get("https://api.exchange.coinbase.com/products/ETH-USD/stats")
    except Exception as e:
        logger.debug("Coinbase told the price but not the day: %s", e)
        day = {}
    return valid_quote("Coinbase", q["price"], q.get("bid"), q.get("ask"), day.get("high"), day.get("low"), _change(q["price"], day.get("open")))


EXCHANGES: Dict[str, Callable[[Get], Optional[LiveQuote]]] = {"Binance": _binance, "Kraken": _kraken, "Coinbase": _coinbase}


class QuoteCascade:
    """Asks one exchange after the other until one tells a price. The one that did is asked first the next time."""

    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        self.preferred = "Binance"
        self.asleep: Dict[str, float] = {}  # exchange -> when it may be asked again

    def _get(self, url: str) -> Any:
        with self.session.get(url, timeout=1.5) as response:
            response.raise_for_status()
            return response.json()

    def fetch(self, stopped: Callable[[], bool] = lambda: False) -> Optional[LiveQuote]:
        """The price now, or None when no exchange answers."""
        if paths.offline():
            return None
        for name in sorted(EXCHANGES, key=lambda name: name != self.preferred):
            if stopped():
                return None
            if self.asleep.get(name, 0.0) > time.time():
                continue
            quote = None
            try:
                quote = EXCHANGES[name](self._get)
            except Exception as e:
                logger.debug("%s does not answer: %s", name, e)
            if quote is not None:
                self.preferred = name
                return quote
            self.asleep[name] = time.time() + REST_SEC
        return None

    def close(self) -> None:
        self.session.close()
