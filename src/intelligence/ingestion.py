"""Collects the news from public feeds that need no login."""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Dict, List, Optional
import html
import json
import logging
import re
import time
import xml.etree.ElementTree as ET

import requests

from src import paths
from src.intelligence.stories import Story

logger = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 TradeBot0-Intelligence/1.0"
SEC_EDGAR_USER_AGENT = "TradeBot0 will095614@gmail.com"
MAX_AGE_SEC = 48 * 3600.0  # older stories are left out
MAX_BYTES = 2 * 1024 * 1024  # of one feed
PER_SOURCE = 5  # stories of one feed at a time
PER_PICK = 2  # and how many of them may be read together
SNIPPET = 450
REMEMBERED = 5000
FORUM_SEC = 900.0  # between two looks at a forum

# Only sources that work without an account, a key or a payment. The tier says how much a source counts: 1 are
# wires, prediction markets and security news, 2 trade press and forums, 3 releases of central banks.
FEED_REGISTRY: List[Dict[str, Any]] = [
    {"id": "polymarket_gamma", "name": "Polymarket", "tier": 1, "domain": "prediction", "type": "rest_json", "url": "https://gamma-api.polymarket.com/events?limit=25&active=true"},
    {"id": "sec_edgar_8k", "name": "SEC EDGAR", "tier": 1, "domain": "corporate", "type": "atom", "url": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&CIK=&type=8-K&company=&dateb=&owner=include&start=0&count=40&output=atom"},
    {"id": "aljazeera_world", "name": "Al Jazeera", "tier": 1, "domain": "geopolitics", "type": "rss", "url": "https://www.aljazeera.com/xml/rss/all.xml"},
    {"id": "breaking_defense", "name": "Breaking Defense", "tier": 1, "domain": "geopolitics", "type": "rss", "url": "https://breakingdefense.com/feed/"},
    {"id": "war_zone", "name": "The War Zone", "tier": 1, "domain": "geopolitics", "type": "rss", "url": "https://www.twz.com/feed"},
    {"id": "gcaptain", "name": "gCaptain", "tier": 1, "domain": "geopolitics", "type": "rss", "url": "https://gcaptain.com/feed/"},
    {"id": "forexlive", "name": "ForexLive", "tier": 1, "domain": "macro", "type": "rss", "url": "https://www.forexlive.com/feed/news"},
    {"id": "fxstreet_wire", "name": "FXStreet", "tier": 1, "domain": "macro", "type": "rss", "url": "https://www.fxstreet.com/rss/news"},
    {"id": "theblock_wire", "name": "The Block", "tier": 1, "domain": "crypto", "type": "rss", "url": "https://www.theblock.co/rss.xml"},
    {"id": "tomshardware_ai", "name": "Tom's Hardware", "tier": 2, "domain": "tech", "type": "rss", "url": "https://www.tomshardware.com/feeds/all"},
    {"id": "digitimes", "name": "DigiTimes", "tier": 2, "domain": "tech", "type": "rss", "url": "https://www.digitimes.com/rss/daily.xml"},
    {"id": "technews_tw", "name": "TechNews", "tier": 2, "domain": "tech", "type": "rss", "url": "https://technews.tw/feed/"},
    {"id": "coindesk_wire", "name": "CoinDesk", "tier": 2, "domain": "crypto", "type": "rss", "url": "https://www.coindesk.com/arc/outboundfeeds/rss/"},
    {"id": "cointelegraph_wire", "name": "Cointelegraph", "tier": 2, "domain": "crypto", "type": "rss", "url": "https://cointelegraph.com/rss"},
    {"id": "decrypt_wire", "name": "Decrypt", "tier": 2, "domain": "crypto", "type": "rss", "url": "https://decrypt.co/feed"},
    {"id": "ecb_press", "name": "European Central Bank", "tier": 2, "domain": "macro", "type": "rss", "url": "https://www.ecb.europa.eu/rss/press.html"},
    {"id": "stocktwits_ethx", "name": "StockTwits ETH", "tier": 2, "domain": "forum", "type": "stocktwits", "url": "https://api.stocktwits.com/api/2/streams/symbol/ETH.X.json"},
    {"id": "stocktwits_btcx", "name": "StockTwits BTC", "tier": 2, "domain": "forum", "type": "stocktwits", "url": "https://api.stocktwits.com/api/2/streams/symbol/BTC.X.json"},
    {"id": "fred_releases", "name": "St. Louis Fed", "tier": 3, "domain": "macro", "type": "rss", "url": "https://news.research.stlouisfed.org/feed/"},
    {"id": "fed_press_releases", "name": "Federal Reserve", "tier": 3, "domain": "macro", "type": "rss", "url": "https://www.federalreserve.gov/feeds/press_all.xml"},
]


# --- What the sources send ------------------------------------------------------------------

_ATOM, _DC = "{http://www.w3.org/2005/Atom}", "{http://purl.org/dc/elements/1.1/}"


def clean_text(raw: Any) -> str:
    """Plain words out of the HTML of a feed."""
    text = html.unescape(str(raw or ""))
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def parse_time(raw: Any, now: float) -> Optional[float]:
    """The date of a feed in seconds, None when there is none. One in the future is a wrong clock: it counts as now."""
    text = str(raw or "").strip()
    for read in (datetime.fromisoformat, parsedate_to_datetime):
        try:
            found = read(text)
            ts = (found if found.tzinfo else found.replace(tzinfo=timezone.utc)).timestamp()
        except (ValueError, TypeError, OSError, OverflowError):
            continue
        return min(ts, now) if ts > 0.0 else None
    return None


def parse_feed(xml: bytes | str, entry: Dict[str, Any], now: float) -> List[Story]:
    """RSS and Atom."""
    stories = []
    for item in ET.fromstring(xml).iter():
        if item.tag not in ("item", "entry", _ATOM + "entry"):
            continue

        def first(*names: str) -> str:
            """The text of the first of these children that has one."""
            return next((text for text in ("".join(child.itertext()).strip() for name in names for child in item.findall(name)) if text), "")

        title = clean_text(first("title", _ATOM + "title"))
        if title:
            published = parse_time(first("pubDate", _DC + "date", _ATOM + "published", _ATOM + "updated", "published", "updated", "date"), now)
            snippet = clean_text(first("description", _ATOM + "summary", _ATOM + "content", "summary", "content"))
            stories.append(Story(entry["name"], entry["domain"], title, now if published is None else published, snippet[:SNIPPET], entry["tier"]))
    return stories


def parse_polymarket(raw: bytes | str, entry: Dict[str, Any], now: float) -> List[Story]:
    """What people bet on, with the odds as the snippet: those change all the time, but it stays the same story."""
    stories = []
    for item in json.loads(raw):
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        market = (item.get("markets") or [{}])[0]
        odds = zip(json.loads(market.get("outcomes") or "[]"), json.loads(market.get("outcomePrices") or "[]"))
        chances = ", ".join(f"{name} {float(chance):.0%}" for name, chance in odds)
        stories.append(Story("Polymarket", entry["domain"], title, now, f"Odds: {chances}. ${float(item.get('volume24hr') or 0):,.0f} traded in 24 hours", entry["tier"]))
    return stories


def parse_stocktwits(raw: bytes | str, entry: Dict[str, Any], now: float) -> List[Story]:
    """The newest messages of a forum as one story. It is a new one whenever somebody has written."""
    messages = [m for m in json.loads(raw)["messages"][:20] if clean_text(m.get("body"))]
    if not messages:
        return []
    lines = []
    for m in messages:
        mood = ((m.get("entities") or {}).get("sentiment") or {}).get("basic")
        lines.append(f"{(m.get('user') or {}).get('username', '')}{f' [{mood}]' if mood else ''}: {clean_text(m['body'])[:200]}")
    written = parse_time(messages[0].get("created_at"), now)
    title = f"{entry['name']}: {clean_text(messages[0]['body'])[:80]}"
    return [Story(entry["name"], entry["domain"], title, now if written is None else written, "\n".join(lines)[:1200], entry["tier"])]


PARSERS: Dict[str, Callable[[bytes, Dict[str, Any], float], List[Story]]] = {
    "rss": parse_feed, "atom": parse_feed, "rest_json": parse_polymarket, "stocktwits": parse_stocktwits,
}


# --- Collecting -------------------------------------------------------------------------------


class NewsCollector:
    """Fetches all feeds at once and knows which stories have been read already."""

    def __init__(self) -> None:
        self._seen: Dict[str, None] = {}  # keys of the stories that were read, the oldest first
        self._forums_at = 0.0

    def _fetch_one(self, entry: Dict[str, Any], stopped: Callable[[], bool]) -> List[Story]:
        """The newest stories of one feed. [] when it does not answer: the others go on without it."""
        if stopped():
            return []
        agent = SEC_EDGAR_USER_AGENT if entry["id"] == "sec_edgar_8k" else USER_AGENT
        try:
            with requests.get(entry["url"], headers={"User-Agent": agent}, timeout=4.0, stream=True) as response:
                response.raise_for_status()
                body = b""
                for part in response.iter_content(65536):
                    body += part
                    if stopped() or len(body) > MAX_BYTES:
                        return []
            now = time.time()
            stories = [s for s in PARSERS[entry["type"]](body, entry, now) if now - s.ts <= MAX_AGE_SEC]
        except Exception as e:
            logger.debug("No news from %s: %s", entry["id"], e)
            return []
        return sorted(stories, key=lambda s: -s.ts)[:PER_SOURCE]

    def fetch(self, stopped: Callable[[], bool] = lambda: False) -> List[Story]:
        """Every story that was not read yet, the newest first. One that several outlets carry comes once."""
        if paths.offline():
            return []
        forums = time.time() - self._forums_at >= FORUM_SEC
        if forums:
            self._forums_at = time.time()
        entries = [e for e in FEED_REGISTRY if forums or e["type"] != "stocktwits"]
        with ThreadPoolExecutor(max_workers=10) as pool:
            found = [story for stories in pool.map(lambda entry: self._fetch_one(entry, stopped), entries) for story in stories]
        fresh = {story.key: story for story in sorted(found, key=lambda s: s.ts) if story.key and story.key not in self._seen}
        return sorted(fresh.values(), key=lambda s: -s.ts)

    @staticmethod
    def pick(stories: List[Story], count: int) -> List[Story]:
        """The newest stories to read together, not more than two of one source while others have some."""
        used: Counter[str] = Counter()
        first, rest = [], []
        for story in stories:
            used[story.source] += 1
            (first if used[story.source] <= PER_PICK else rest).append(story)
        return (first + rest)[:count]

    def done(self, stories: List[Story]) -> None:
        """Remembers what was read. Everything else is offered again the next time."""
        self._seen.update((story.key, None) for story in stories)
        while len(self._seen) > REMEMBERED:
            del self._seen[next(iter(self._seen))]

