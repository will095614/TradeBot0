"""What a story is, and how it is read: by Gemini with a key, by simple rules on this PC without one."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set, Tuple
import hashlib
import math
import re
import threading

from src.intelligence.gemini_client import GeminiClient

# The languages of the page, as Gemini is told them, and about how many letters or signs a full article has in each.
IN_WORDS = {
    "en": "English",
    "zh-Hant": "Traditional Chinese (繁體中文) as it is written in Taiwan",
    "zh-Hans": "Simplified Chinese (简体中文) as it is written in mainland China",
}
ARTICLE_LENGTH = {"en": 6500, "zh-Hant": 1900, "zh-Hans": 1900}
# What is shown while a story has not been read in a language yet, the best first
NEAREST = {"en": ("en",), "zh-Hant": ("zh-Hant", "zh-Hans", "en"), "zh-Hans": ("zh-Hans", "zh-Hant", "en")}


@dataclass
class Story:
    """One piece of news. title and snippet are the words of its source; the rest is what reading it found."""
    source: str
    domain: str  # "crypto", "macro", "geopolitics", "tech", "prediction", "corporate", "forum"
    title: str
    ts: float  # when it was published, or found if the source does not say
    snippet: str = ""
    tier: int = 2  # how much its source counts, see TIER_WEIGHTS

    told: Dict[str, Tuple[str, str]] = field(default_factory=dict)  # headline and summary, in each language it was read in
    asked: Set[str] = field(default_factory=set)  # the languages Gemini was asked for later on, whatever came of it
    urgency: int = 5  # 1 to 10
    sentiment: float = 0.0  # -1 to 1
    actions: List[Dict[str, str]] = field(default_factory=list)  # what the bots did since, the latest of each
    articles: Dict[str, str] = field(default_factory=dict)  # the full text, in each language Gemini has written it in
    draft: str = ""  # what is there so far of the one that is being written
    draft_language: str = ""
    progress: int = 0  # of writing it, in percent
    writing: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)

    @property
    def key(self) -> str:
        """The same for one story in several outlets."""
        return re.sub(r"\W+", " ", self.title.lower()).strip()

    @property
    def id(self) -> str:
        return hashlib.sha256(self.key.encode("utf-8")).hexdigest()[:12]

    def words(self, language: str) -> Tuple[str, str]:
        """Headline and summary in this language, or as near to it as they are there."""
        own = self.title, self.snippet if is_english(self.snippet) else self.title
        told = {**({"en": own} if is_english(self.title) else {}), **self.told}
        return next((told[name] for name in NEAREST[language] if name in told), next(iter(told.values()), own))


def is_english(text: str) -> bool:
    """Words, and none of them Chinese, Japanese or Korean."""
    return bool(text.strip()) and not re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", text)


def is_chinese(text: str) -> bool:
    return bool(re.search(r"[\u3400-\u9fff]", text))


# --- By rules --------------------------------------------------------------------------------


def _words(*words: str) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + "|".join(words) + r")\b")


_UP = _words("surge", "soar", "gain", "rally", "rise", "jump", "record", "ath", "inflow", "boost", "bull", "approve", "expand", "profit", "deal", "launch", "breakout", "adoption")
_DOWN = _words("crash", "plunge", "drop", "fall", "dump", "hack", "exploit", "lawsuit", "sue", "ban", "freeze", "investigate", "fraud", "bear", "fine", "outflow", "liquidation", "slump")
_URGENT = (
    (9, _words("emergency", "black swan", "halt", "freeze", "war", "ban", "indict", "indicted", "billion")),
    (7, _words("lawsuit", "sues", "sued", "sec", "fed", "rate", "subpoena", "hack", "etf", "tariff", "tariffs", "sanction", "sanctions")),
    (6, _words("deal", "tax", "report", "policy", "million", "launch", "upgrade")),
)


def read_by_rules(story: Story) -> bool:
    """Counts words that move prices. False for a story that is not in English: nobody can translate it here."""
    if not is_english(story.title):
        return False
    text = f"{story.title} {story.snippet}".lower()
    lead = len(set(_UP.findall(text))) - len(set(_DOWN.findall(text)))
    story.sentiment = round(max(-0.85, min(0.85, 0.25 * lead + math.copysign(0.2, lead))), 2) if lead else 0.0
    story.urgency = next((level for level, words in _URGENT if words.search(text)), 5)
    story.told["en"] = story.words("en")
    return True


# --- By Gemini ------------------------------------------------------------------------------------

_READ = (
    "You are an elite quantitative intelligence analyst. Analyze the financial, crypto and geopolitical news items.\n"
    "Output a single JSON object with this exact schema, one entry for every item:\n"
    '{"events": [{"index": 1, "urgency_score": 6, "sentiment_score": 0.35, "headline": "...", "summary": "..."}]}\n'
    "headline: 8 to 16 words that capture the core event (in Chinese 12 to 28 characters).\n"
    "summary: 25 to 50 words with the key facts, figures and the impact on crypto or macro markets (in Chinese 45 to 90 characters).\n"
    "Write both in clear, concise LANGUAGE, whatever language the source is in. Keep the names of companies, products and coins as they are usually written there.\n"
    "sentiment_score: from -1.0 (bearish for crypto) to 1.0 (bullish).\n"
    "urgency_score: 1-4 routine noise, 5-7 notable market mover, 8-10 black swan, Fed rate shock, election result, major war or SEC enforcement."
)
def _number(value: Any, default: float, low: float, high: float) -> float:
    """A number from Gemini. What it writes is untrusted text, so anything odd becomes the default."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number)) if math.isfinite(number) else default


def read_with_gemini(client: GeminiClient, stories: List[Story], language: str = "en") -> List[Story]:
    """Reads several stories with one question. Returns those Gemini said something about. One that has been read before,
    in another language, keeps its scores."""
    items = "\n".join(f"{i}. [{s.source} | {s.domain}] Title: {s.title}" + (f" | Snippet: {s.snippet[:220]}" if s.snippet else "") for i, s in enumerate(stories, 1))
    answer = client.ask(_READ.replace("LANGUAGE", IN_WORDS[language]), f"News items:\n\n{items}", max_tokens=300 * max(8, len(stories))) or {}
    read: List[Story] = []
    fits = is_english if language == "en" else is_chinese
    events = answer.get("events")
    for event in events if isinstance(events, list) else []:
        index = _number(event.get("index"), 0, 0, len(stories) + 1) if isinstance(event, dict) else 0
        story: Optional[Story] = stories[int(index) - 1] if 1 <= index <= len(stories) else None
        if story is None or story in read:
            continue
        headline, summary = (str(event.get(name) or "").strip() for name in ("headline", "summary"))
        if not fits(headline) or not fits(summary):
            continue
        if not story.told:
            story.urgency = int(_number(event.get("urgency_score"), 5, 1, 10))
            story.sentiment = round(_number(event.get("sentiment_score"), 0.0, -1.0, 1.0), 2)
        story.told[language] = headline, summary
        read.append(story)
    return read
# --- The full article ----------------------------------------------------------------------------------

_WRITE = (
    "You are a financial editor. Based strictly on the one item provided, write a structured analysis in clear, professional LANGUAGE: "
    "six paragraphs, about 1000 words (in Chinese about 1800 characters), in plain text without headings, lists or Markdown.\n"
    "The paragraphs cover, in this order: what happened, background, market implications, risk factors, what to watch, summary.\n"
    "Use only what is in the item. Never invent figures, dates, quotes or sources. If the item is short, keep the article short and honest."
)
SHORTEST_ARTICLE = 0.03  # of the usual length; less is no article


def write_article(client: GeminiClient, story: Story, language: str, on_progress: Callable[[str, int], None]) -> str:
    """The full article about a story, or "" when Gemini gave none. on_progress hears what is there so far, and how
    much of it that is, in percent."""
    headline, summary = story.words(language)
    item = f"Source: {story.source}\nTitle: {story.title}\nHeadline: {headline}\nSummary: {summary}\n" + (f"Snippet: {story.snippet}\n" if story.snippet else "")
    length = ARTICLE_LENGTH[language]
    text = (client.write(
        _WRITE.replace("LANGUAGE", IN_WORDS[language]), item, max_tokens=2500, timeout=150.0,
        on_progress=lambda so_far: on_progress(so_far, min(95, 10 + 85 * len(so_far) // length)),
    ) or "").strip()
    return text if len(text) >= length * SHORTEST_ARTICLE else ""
