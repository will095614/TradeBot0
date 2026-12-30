"""What an article is written from.

A feed sends a sentence or two about a story, and from that nobody can write more than platitudes. So the whole
text is read first: from the feed if it sends it, or else from the page of the story. Pages are untrusted: only
their words are taken, no script runs, and only addresses on the public web are opened.
"""
from __future__ import annotations

from json.decoder import scanstring  # type: ignore[attr-defined]
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import urljoin
import html
import re
import time

import requests

MOST = 9000  # letters of a page that are handed on
PARAGRAPH = 40  # what is shorter is a button or a caption
SURE = 1200  # so long a text is the article itself
PAGE_BYTES = 2 * 1024 * 1024  # what comes after that is not read
PAGE_SEC = 7.0
HOPS = 4  # times that a page may point to another one

_BLOCKS = {"p", "h2", "h3", "li", "blockquote"}
_ASIDE = {"noscript", "svg", "figure", "aside", "nav", "footer", "header", "form", "iframe", "button"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
_CHATTER = re.compile(
    r"cookie|newsletter|premium stories|subscribe|sign up|sign in|log in|all rights reserved|read more|advertis|disclos|follow us"
    r"|terms of (?:use|service)|privacy policy|javascript|訂閱|版權所有|延伸閱讀", re.IGNORECASE)
_WHOLE = re.compile(r'"articleBody"\s*:\s*"')


def clean_text(raw: Any) -> str:
    """Plain words out of the HTML of a feed."""
    text = html.unescape(str(raw or ""))
    text = re.sub(r"<(script|style)\b.*?(?:</\1\s*>|\Z)", " ", text, flags=re.IGNORECASE | re.DOTALL)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^<>]+>", " ", text))).strip()


# --- A page -----------------------------------------------------------------------------------


# A tag with all that stands in it. Written so that no page, however broken, is looked through more than a few times: the
# parser of Python itself takes hours for some.
_TAG = re.compile(r"""<(/?)([a-z][a-z0-9:-]*+)(?:[^<>"']|"[^"]*"|'[^']*')*+>""", re.IGNORECASE)
_DEEPEST = 400  # parts inside of each other; what lies deeper is taken for part of the last one


def _paragraphs(page: str) -> Tuple[List[Tuple[int, str, str]], str]:
    """The paragraphs of a page as (number of the article it stands in or 0, tag, words), without those of menus, notices and
    the like. And the whole text, as many pages repeat it for search engines."""
    found: List[Tuple[int, str, str]] = []
    opened: List[str] = []
    told, block, words = "", "", []  # type: Tuple[str, str, List[str]]
    aside = articles = article = at = 0

    def end_block() -> None:
        nonlocal block
        text = re.sub(r"\s+", " ", html.unescape("".join(words))).strip()
        if block and text:
            found.append((article, block, text))
        block = ""
        words.clear()

    while at < len(page):
        start = page.find("<", at)
        if block and not aside:
            words.append(page[at:start if start >= 0 else len(page)])
        if start < 0:
            break
        if page.startswith("<!--", start):
            end = page.find("-->", start + 4)
            at = end + 3 if end >= 0 else len(page)
            continue
        found_tag = _TAG.match(page, start)
        if found_tag is None:
            end = page.find(">", start) if page.startswith(("<!", "<?"), start) else start
            at = end + 1 if end >= 0 else len(page)
            continue
        at, tag = found_tag.end(), found_tag[2].lower()
        if found_tag[1]:
            while tag in opened:  # what was left open inside of it ends with it
                last = opened.pop()
                aside -= last in _ASIDE
                if last in _BLOCKS and not aside:
                    end_block()
                if last == "article" and "article" not in opened:
                    article = 0
                if last == tag:
                    break
        elif tag in ("script", "style"):  # not HTML: it goes on until it says that it ends
            ends = re.compile(f"</{tag}\\s*>", re.IGNORECASE).search(page, at)
            inside, at = page[at:ends.start() if ends else len(page)], ends.end() if ends else len(page)
            if tag == "script" and (whole := _WHOLE.search(inside)):
                try:
                    told = max(told, clean_text(scanstring(inside, whole.end(), False)[0]), key=len)
                except ValueError:
                    pass  # it is cut off
        elif tag == "br":
            words.append(" ")
        elif tag not in _VOID and not found_tag[0].endswith("/>") and len(opened) < _DEEPEST:
            opened.append(tag)
            aside += tag in _ASIDE
            if tag == "article" and not article:
                articles += 1
                article = articles
            if tag in _BLOCKS and not aside:
                end_block()
                block = tag
    end_block()
    return found, told


def readable(page: str) -> str:
    """The paragraphs of a page, without menus, advertisements and notices, one in each line. "" when it has none, as with
    one that is built by a script."""
    everything, told = _paragraphs(page)

    def lines(found: Iterable[Tuple[int, str, str]], lists: bool) -> str:
        kept = [words for _, tag, words in found if (lists or tag != "li") and len(words) >= (8 if tag[0] == "h" else PARAGRAPH) and not (len(words) < 200 and _CHATTER.search(words))]
        return "\n".join(dict.fromkeys(kept))

    articles: Dict[int, List[Tuple[int, str, str]]] = {}
    for line in everything:
        articles.setdefault(line[0], []).append(line)
    # Some pages mark only the teasers of other stories as articles. Then all paragraphs of the page are taken, but not
    # its lists: those are menus.
    article = max((lines(found, True) for number, found in articles.items() if number), key=len, default="")
    read = article if len(article) >= SURE else max(article, lines(everything, False), key=len)
    return max(read, told, key=len)[:MOST]


def safe_link(raw: Any) -> str:
    """An address on the public web that may be opened: encrypted, with a name, and not one inside the network at home. Else ""."""
    link = str(raw or "").strip()
    found = re.fullmatch(r"https://((?=[^/]*[a-z])[a-z0-9-]+(?:\.[a-z0-9-]+)+)(?:/[^\s\"<>\\]*)?", link, re.IGNORECASE)
    return link if found and not re.search(r"\.(?:local|localhost|lan|home|internal|intranet|corp)$", found[1], re.IGNORECASE) else ""


def read_page(link: str, agent: str) -> str:
    """The words of a page, "" when there are none to be had. Every address it points on to is looked at before it is opened."""
    end = time.monotonic() + PAGE_SEC
    for _ in range(HOPS):
        if not safe_link(link):
            return ""
        with requests.get(link, headers={"User-Agent": agent, "Accept": "text/html"}, timeout=4.0, stream=True, allow_redirects=False) as response:
            if response.is_redirect:
                link = urljoin(link, response.headers.get("Location", ""))
                continue
            response.raise_for_status()
            body = b""
            for part in response.iter_content(65536):
                body += part
                if len(body) > PAGE_BYTES or time.monotonic() > end:
                    break
            named = re.search(rb"charset=[\"']?([\w-]+)", response.headers.get("Content-Type", "").encode() + b" " + body[:4096], re.IGNORECASE)
            try:
                return readable(body.decode(named[1].decode() if named else "utf-8", "replace"))
            except LookupError:
                return readable(body.decode("utf-8", "replace"))
    return ""


# --- A forum ------------------------------------------------------------------------------------


class Posts:
    """Posts of a forum, one in each line as parse_stocktwits() writes them, and what can be counted in them, so that
    nobody has to guess it."""

    def __init__(self, text: str) -> None:
        posts = [line for line in text.splitlines() if ": " in line]
        up, down = (sum(f"[{mood}]: " in post for post in posts) for mood in ("Bullish", "Bearish"))
        people = len({post.split(" ")[0].rstrip(":") for post in posts})
        self.facts = f"{len(posts)} posts by {people} people; marked bullish {up}, marked bearish {down}, the others unmarked."
        # Which way they point. Only when enough of them do so clearly, and then weakly: it is talk.
        self.call = "UP WEAK" if up >= 4 and up >= 2 * down else "DOWN WEAK" if down >= 4 and down >= 2 * up else "NONE"


# --- The market -----------------------------------------------------------------------------------


def move_since(charts: Iterable[List[Dict[str, float]]], ts: float, price: float) -> Optional[float]:
    """How much the price has moved since then, in percent. None when that is too long ago for the charts, or only just now.
    charts: the candles, those of the shortest kind first."""
    for candles in charts:
        if len(candles) < 2 or candles[0]["t"] > ts:
            continue
        if candles[-1]["t"] <= ts:
            return None
        return (price / next(c["c"] for c in reversed(candles) if c["t"] <= ts) - 1.0) * 100.0
    return None


def market_line(charts: Iterable[List[Dict[str, float]]], price: float, change: float, low: float, high: float, published: float, now: float) -> str:
    """The market in one line, for whoever writes about it. "" without a price."""
    if price <= 0.0:
        return ""
    charts = list(charts)
    moves = [(move_since(charts, now - 3600.0, price), "in the last hour"), (move_since(charts, published, price), "since this story was published")]
    return f"ETH/USD is at {price:,.2f}: {change:+.2f}% in 24 hours (from {low:,.2f} to {high:,.2f})" + "".join(f", {move:+.2f}% {when}" for move, when in moves if move is not None) + "."
