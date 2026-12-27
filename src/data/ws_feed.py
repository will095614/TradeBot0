"""The stream of live prices from Binance. While it is silent, the exchanges in quotes.py are asked instead."""
from __future__ import annotations

from typing import Callable, Optional
import json
import logging
import threading
import time

from websockets.sync.client import connect

from src import paths
from src.data.quotes import LiveQuote, valid_quote

logger = logging.getLogger(__name__)

URLS = ("wss://stream.binance.com:9443/ws/ethusdt@ticker", "wss://stream.binance.com:443/ws/ethusdt@ticker")
SILENT_SEC = 3.0  # without a price for this long, the stream counts as silent
LOST_SEC = 15.0  # without any message for this long, the connection is opened anew
FIRST_WAIT, LONGEST_WAIT = 1.0, 15.0  # between two attempts to connect


def parse_ticker(message: str | bytes) -> Optional[LiveQuote]:
    """A 24 hour ticker of Binance, or None when the message is something else. c: last price, b and a: best bid and
    ask, h and l: high and low, P: change in percent."""
    try:
        ticker = json.loads(message)
    except ValueError:
        return None
    return valid_quote("Binance", *map(ticker.get, "cbahlP")) if isinstance(ticker, dict) else None


class StreamingCryptoFeed:
    """Listens on a thread of its own and hands every price to on_quote. Connects again by itself."""

    def __init__(self, on_quote: Callable[[LiveQuote], None], urls: tuple[str, ...] = URLS) -> None:
        self.on_quote = on_quote
        self.urls = urls
        self.last_quote_at: float = 0.0
        self.reconnects: int = 0
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def is_fresh(self, now: Optional[float] = None) -> bool:
        return (time.time() if now is None else now) - self.last_quote_at < SILENT_SEC

    def start(self) -> None:
        if paths.offline() or self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="PriceStream")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.last_quote_at = 0.0
        if self._thread is not None:
            self._thread.join(timeout=2.5)
            self._thread = None

    def _run(self) -> None:
        wait, attempt = FIRST_WAIT, 0
        while not self._stop.is_set():
            heard, url = False, self.urls[attempt % len(self.urls)]
            try:
                heard = self._listen(url)
                logger.info("The price stream ended")
            except Exception as e:
                logger.info("The price stream broke off: %s", e)
            if not heard:
                attempt += 1  # the other address may work
            wait = FIRST_WAIT if heard else wait
            self.reconnects += 1
            self._stop.wait(wait)
            wait = min(LONGEST_WAIT, wait * 1.5)

    def _listen(self, url: str) -> bool:
        """Hands on prices until the connection ends. Says whether there was one."""
        heard, last = False, time.monotonic()
        with connect(url, open_timeout=5, ping_interval=20, ping_timeout=10, close_timeout=1) as stream:
            logger.info("Connected to the price stream")
            while not self._stop.is_set():
                try:
                    message = stream.recv(timeout=0.5)
                except TimeoutError:
                    if time.monotonic() - last > LOST_SEC:
                        raise ConnectionError("no message for a while") from None
                    continue
                last = time.monotonic()
                quote = parse_ticker(message)
                if quote is not None:
                    heard, self.last_quote_at = True, quote.timestamp
                    self.on_quote(quote)
        return heard
