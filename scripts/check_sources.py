"""Asks every price and news source once, with the app's own code, and says which ones answer.

    .venv\\Scripts\\python.exe scripts\\check_sources.py

Reads public data only. One source that is silent is no error: the app goes on with the others.
SEC EDGAR is left out, because it asks for a contact address with every request.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable
import sys
import time

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.data import history, quotes  # noqa: E402
from src.data.ws_feed import URLS, StreamingCryptoFeed  # noqa: E402
from src.intelligence.ingestion import FEED_REGISTRY, NewsCollector  # noqa: E402


def quote(name: str) -> str:
    with requests.Session() as session:
        session.headers["User-Agent"] = quotes.USER_AGENT

        def get(url: str) -> object:
            response = session.get(url, timeout=5)
            response.raise_for_status()
            return response.json()

        q = quotes.EXCHANGES[name](get)
    return f"{q.price} ({q.change_24h_pct:+}% in 24 hours)" if q else ""


def stream(url: str) -> str:
    heard: list[quotes.LiveQuote] = []
    feed = StreamingCryptoFeed(heard.append, urls=(url,))
    feed.start()
    end = time.monotonic() + 10
    while not heard and time.monotonic() < end:
        time.sleep(0.05)
    feed.stop()
    return str(heard[0].price) if heard else ""


def candles(source: Callable, minutes: int, days: int) -> str:
    def ask(url: str, params: dict) -> object:
        response = requests.get(url, params=params, headers={"User-Agent": quotes.USER_AGENT}, timeout=8)
        response.raise_for_status()
        return response.json()

    found = history.clean(source(ask, minutes, days * 1440 // minutes))
    return f"{len(found)} candles, the last from {time.strftime('%H:%M', time.localtime(found[-1]['t']))}" if found else ""


def feed(entry: dict) -> str:
    found = NewsCollector()._fetch_one(entry, lambda: False)
    return f"{len(found)} stories, the newest {(time.time() - found[0].ts) / 3600:.0f} h old" if found else ""


def main() -> int:
    checks: list[tuple[str, Callable[[], str]]] = [
        *((f"Price, {name}", lambda name=name: quote(name)) for name in quotes.EXCHANGES),
        *((f"Price stream, port {url.split(':')[2].split('/')[0]}", lambda url=url: stream(url)) for url in URLS),
        *(
            (f"Candles of {minutes} min, {source.__name__[1:].capitalize()}", lambda source=source, minutes=minutes, days=days: candles(source, minutes, days))
            for source in (history._binance, history._kraken, history._coinbase) for minutes, days in ((1, 1), (15, 5))
        ),
        *((f"News, {entry['name']}", lambda entry=entry: feed(entry)) for entry in FEED_REGISTRY if entry["id"] != "sec_edgar_8k"),
    ]

    def run(check: tuple[str, Callable[[], str]]) -> bool:
        name, work = check
        try:
            said = work()
        except Exception as e:
            said, name = "", f"{name}: {type(e).__name__}: {str(e)[:90]}"
        print(f"{'ok ' if said else 'NO '} {name}{': ' + said if said else ''}", flush=True)
        return bool(said)

    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(run, checks))
    print(f"{sum(answers)} of {len(answers)} sources answer")
    return 0 if any(answers[: len(quotes.EXCHANGES) + len(URLS)]) else 1


if __name__ == "__main__":
    sys.exit(main())
