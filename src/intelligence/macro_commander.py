"""What the news mean for trading: which way the bots may go, and how large.

Only Gemini gives a direction, and only as far as the scored news carry it: its answer is untrusted text, so the
rules it is asked to follow are checked here. Without a key the news are shown, and the bots trade on prices alone.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Callable, Collection, Dict, List, Optional, Tuple
import logging
import math
import threading
import time

from src.arena.order import OrderSide
from src.intelligence.gemini_client import GeminiClient
from src.intelligence.ingestion import NewsCollector
from src.intelligence.stories import Story, is_english, read_by_rules, read_with_gemini, write_article

logger = logging.getLogger(__name__)

BOTH, LONG, SHORT, NOTHING = "BIDIRECTIONAL", "LONG_ONLY", "SHORT_ONLY", "HOLD_CASH"
WAY = {LONG: 1, SHORT: -1}

KEPT_STORIES, SHOWN_STORIES = 60, 25
NEWEST = 15  # stories Gemini judges the direction by
READ_BY_GEMINI, READ_BY_RULES = 8, 15  # stories at a time
RETOLD_FIRST = 8  # of the stories that are read again in another language: those that are seen without scrolling
SLOW_NEWS_SEC = 900.0  # between two looks at the news while Gemini has no requests left

# A direction ends when nothing has confirmed it for so long. By then all the news behind it have left the window.
DIRECTION_SEC = 7200.0
# What a direction needs, whoever claims it.
MIN_COVERAGE = 1.9  # about two separate fresh stories
MIN_LEAN = 0.15  # the scored news have to point the same way
MIN_CONFIDENCE = 0.6
CASH_LEAN, CASH_URGENCY, CASH_CONFIDENCE = -0.65, 8.99, 0.8
# It is dropped when the price moves this far against it, and the same one is not accepted again until the news
# behind it have aged out.
REJECT_MOVE = 0.01
REJECT_SEC = 3600.0

# How much a story weighs: by its source, its urgency and its age.
TIER_WEIGHTS = {0: 1.5, 1: 1.2, 2: 1.0, 3: 0.7}
WINDOW_MIN, HALF_LIFE_MIN = 60.0, 60.0
FRESHEST = 30

_JUDGE = (
    "You are the Supreme Macro Commander governing a 5-strategy ETH/USD crypto trading arena.\n"
    "Your mission: synthesize real-time news and events and decide which way the strategies may trade.\n"
    "If conditions strongly favor one direction, command LONG_ONLY or SHORT_ONLY, so that all trades against it are vetoed.\n"
    "If a black swan or a regulatory crackdown occurs, command SHORT_ONLY or HOLD_CASH.\n"
    "Most news does not move the market for long. When the evidence is thin, mixed or already old, answer BIDIRECTIONAL with risk_multiplier 1.0.\n"
    "Output a single JSON object with this exact schema:\n"
    '{"directional_bias": "LONG_ONLY" | "SHORT_ONLY" | "BIDIRECTIONAL" | "HOLD_CASH", '
    '"risk_multiplier": float between 0.5 and 1.5, "confidence": float between 0.5 and 1.0}'
)


def _clamped(value: Any, default: float, low: float, high: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number)) if math.isfinite(number) else default


def _same_story(a: Story, b: Story) -> bool:
    """True when two titles share most of their words."""
    one, two = ({w for w in s.key.split() if len(w) > 2} for s in (a, b))
    return bool(one and two) and len(one & two) / len(one | two) >= 0.6


def votes(stories: List[Story], now: float) -> List[Tuple[float, float, Story]]:
    """The news of the past hour with their weight and how fresh they are, the freshest first. One story carried by
    several outlets has one vote, that of its heaviest version."""
    scored = []
    for s in stories:
        age = max(0.0, now - s.ts) / 60.0
        if age <= WINDOW_MIN:
            fresh = 0.5 ** (age / HALF_LIFE_MIN)
            scored.append((TIER_WEIGHTS.get(s.tier, 1.0) * (0.5 + s.urgency / 10.0) * fresh, fresh, s))
    kept: List[Tuple[float, float, Story]] = []
    for item in sorted(scored, key=lambda item: -item[0]):
        if not any(_same_story(item[2], other[2]) for other in kept):
            kept.append(item)
    return sorted(kept, key=lambda item: -item[1])[:FRESHEST]


def weigh(stories: List[Story], now: float) -> Tuple[float, float, float]:
    """The lean of the past hour's news from -1 to 1, their urgency from 1 to 10, and how many fresh stories that is."""
    kept = votes(stories, now)
    total = sum(weight for weight, _, _ in kept)
    if total <= 0.0:
        return 0.0, 0.0, 0.0
    lean = sum(weight * s.sentiment for weight, _, s in kept) / total
    urgency = sum(weight * s.urgency for weight, _, s in kept) / total
    return lean, urgency, sum(fresh for _, fresh, _ in kept)


class MacroCommander:
    """Keeps the stories, the language they are told in, and the direction. `lock` guards all of it."""

    def __init__(self, client: GeminiClient, collector: Optional[NewsCollector] = None) -> None:
        self.client = client
        self.collector = collector or NewsCollector()
        self.lock = threading.RLock()
        self._retelling = threading.Lock()
        self.language = "en"
        self.market: Callable[[float], str] = lambda since: ""  # how prices stand and what they did since then, in words
        self.stories: List[Story] = []  # the newest first
        self._shown: List[Dict[str, Any]] = []
        self._judged: Tuple[str, ...] = ()  # the stories the present direction was made of

        self.bias = BOTH
        self.risk_multiplier, self.confidence = 1.0, 0.5
        self.lean = 0.0
        self._since = 0.0  # when the direction was last confirmed
        self._call: Tuple[int, float] = (0, 0.0)  # which way it points, and the price then
        self._rejected: Tuple[int, float] = (0, 0.0)  # the last one the market did not follow, and when
        self._blocked: Tuple[date, int] = (date.today(), 0)
        self._weighed: Tuple[Any, int, Dict[str, Any]] = (None, 0, {})  # the news as they weigh this minute

    # --- Looking at the news -----------------------------------------------------------------------

    def refresh(self, stopped: Callable[[], bool]) -> None:
        """Fetches what is new, has it read, and judges the direction. Takes a while, so it runs beside the market."""
        online = self.client.go_online()
        found = self.collector.fetch(stopped)
        if stopped():
            return
        offered = self.collector.pick(found, READ_BY_GEMINI) if online else []
        if offered:  # reading takes Gemini a while: until then they are there in the words of their source
            self._take_in(offered)
        read = read_with_gemini(self.client, offered, self.language) if offered else []
        if not read:
            read = [s for s in self.collector.pick([s for s in found if is_english(s.title)], READ_BY_RULES) if read_by_rules(s)]
        self.collector.done(read)
        # What nobody could read is offered again. Until then it goes, unless the user has opened it.
        unread = {id(s) for s in offered if not s.draft_language} - {id(s) for s in read}
        evidence, now = self._take_in(read, unread), time.time()
        logger.info("News: %d found, %d read", len(found), len(read))
        if online and not stopped():
            self._judge(evidence, now)
            self.retell(stopped)

    def _take_in(self, stories: List[Story], without: Collection[int] = ()) -> List[Story]:
        """Adds what is new to the stories, and takes out those that are named by their id(). Returns all of them."""
        with self.lock:
            kept = [s for s in self.stories if id(s) not in without]
            known = {s.key for s in kept}
            self.stories = sorted([*(s for s in stories if s.key not in known), *kept], key=lambda s: -s.ts)[:KEPT_STORIES]
            self._show()
            return self.stories

    def run_digest_sync(self, stopped: threading.Event) -> None:
        self.refresh(stopped.is_set)

    # --- In another language ------------------------------------------------------------------------

    def _untold(self) -> List[Story]:
        """The stories on the page that Gemini can still be asked for in the language in use. The caller holds the lock."""
        if not self.client.online or self.client.wait_left():
            return []
        return [s for s in self.stories[:SHOWN_STORIES] if self.language not in s.told and self.language not in s.asked]

    def speak(self, language: str) -> bool:
        """Goes on in another language. True when there are stories to retell()."""
        with self.lock:
            self.language = language
            self._show()
            return bool(self._untold())

    def retell(self, stopped: Callable[[], bool]) -> None:
        """Has Gemini read the stories on the page again, in the language in use. What they mean for trading stays."""
        with self._retelling:
            with self.lock:
                language, untold = self.language, self._untold()
            for part in (untold[:RETOLD_FIRST], untold[RETOLD_FIRST:]):
                if not part or stopped() or language != self.language:
                    return
                read = read_with_gemini(self.client, part, language)
                with self.lock:
                    if self.client.online and not self.client.trouble:  # it was asked, so once is enough
                        for story in part:
                            story.asked.add(language)
                    if read:
                        self._show()

    def digest_interval_sec(self, usual: float) -> float:
        """How long to wait until the next look at the news."""
        return max(usual, SLOW_NEWS_SEC) if self.client.wait_left() > 0.0 else usual

    def _judge(self, evidence: List[Story], now: float) -> None:
        """Asks Gemini for the direction, once for each new state of the news."""
        lean, urgency, coverage = weigh(evidence, now)
        newest = tuple(s.id for s in evidence[:NEWEST])
        if not newest or newest == self._judged:
            return
        items = "\n".join(f"- [{s.source} | Urg {s.urgency}/10 | Sent {s.sentiment:+.2f}] {s.words(self.language)[1]}" for s in evidence[:NEWEST])
        answer = self.client.ask(
            _JUDGE,
            f"Analyze this live intelligence digest and declare the direction:\n\n{items}\n\n"
            f"Weighted reference (deterministic, tier/urgency/60-min half-life): S={lean:+.2f}, U={urgency:.1f}, N={coverage:.1f}. "
            "A directional call needs N>=2, S pointing the same way (at least 0.15) and confidence>=0.6; "
            "HOLD_CASH needs S<-0.65, U>=9 and confidence>=0.8. Calls that miss these are ignored.",
            max_tokens=600,
        )
        if answer is None:
            return  # the present direction stays until its time is up
        claimed = str(answer.get("directional_bias")).upper()
        risk, confidence = _clamped(answer.get("risk_multiplier"), 1.0, 0.5, 1.5), _clamped(answer.get("confidence"), 0.5, 0.0, 1.0)
        with self.lock:
            self._judged, self.lean = newest, lean
            self.bias = self._supported(claimed, confidence, lean, urgency, coverage, now)
            if self.bias != claimed:
                risk = min(1.0, risk)  # no larger trades because of a claim that does not hold
            self.risk_multiplier, self.confidence, self._since = risk, confidence, now
        logger.info("News direction: %s (claimed %s, lean %+.2f, urgency %.1f, stories %.1f, confidence %.2f)", self.bias, claimed, lean, urgency, coverage, confidence)

    def _supported(self, claimed: str, confidence: float, lean: float, urgency: float, coverage: float, now: float) -> str:
        """The claimed direction, or BIDIRECTIONAL when the scored news do not carry it."""
        if coverage < MIN_COVERAGE or confidence < MIN_CONFIDENCE:
            return BOTH
        if claimed == NOTHING:
            return NOTHING if lean < CASH_LEAN and urgency >= CASH_URGENCY and confidence >= CASH_CONFIDENCE else BOTH
        way = WAY.get(claimed, 0)
        rejected = way == self._rejected[0] and now - self._rejected[1] < REJECT_SEC
        return claimed if way and way * lean >= MIN_LEAN and not rejected else BOTH

    # --- What it means for a trade ---------------------------------------------------------------------

    def _go_neutral(self, why: str) -> None:
        if self.bias != BOTH:
            logger.info("News direction %s ended: %s", self.bias, why)
        self.bias, self.risk_multiplier, self.confidence = BOTH, 1.0, 0.5

    def _expire(self) -> None:
        if self._since and time.time() - self._since > DIRECTION_SEC:
            self._go_neutral("no newer news confirmed it")
            self._since = 0.0

    def allows(self, side: OrderSide) -> bool:
        """Whether the news let a bot open a trade this way. Closing never needs to ask."""
        with self.lock:
            self._expire()
            if self.bias == BOTH or self.bias == (LONG if side == OrderSide.BUY else SHORT):
                return True
            self._blocked = (date.today(), self.blocked_today + 1)
            return False

    @property
    def blocked_today(self) -> int:
        day, count = self._blocked
        return count if day == date.today() else 0

    def check_price(self, price: float) -> None:
        """Drops a direction once the market has clearly moved against it."""
        with self.lock:
            way = WAY.get(self.bias, 0)
            if way != self._call[0]:
                self._call = (way, price)
            elif way and way * (price / self._call[1] - 1.0) <= -REJECT_MOVE:
                self._rejected, self._call = (way, time.time()), (0, 0.0)
                self._go_neutral("the price moved against it")

    def news_sizing_multiplier(self, sensitivity: float, side: OrderSide) -> float:
        """How much larger or smaller a trade gets, from 0.5 to 1.5. The more confident the judgement and the more a
        bot listens to news, the more. A trade grows only when it goes the way the news point."""
        with self.lock:
            self._expire()
            certain = (max(0.5, self.confidence) - 0.5) / 0.5
            size = 1.0 + (self.risk_multiplier - 1.0) * certain * sensitivity
            lean = WAY.get(self.bias, self.lean)
        if size > 1.0 and (lean if side == OrderSide.BUY else -lean) < MIN_LEAN:
            return 1.0
        return size

    def record_strategy_action(self, pid: str, action: str) -> None:
        """Notes under the newest story what a bot did, its latest action only."""
        with self.lock:
            if self.stories:
                story = self.stories[0]
                story.actions = [{"seat": pid, "action": action, "time": time.strftime("%H:%M")}, *(a for a in story.actions if a["seat"] != pid)]
                self._show()

    # --- Full articles ----------------------------------------------------------------------------------------

    def _story(self, story_id: str) -> Optional[Story]:
        with self.lock:
            return next((s for s in self.stories if s.id == story_id), None)

    def get_event_article(self, story_id: str) -> Dict[str, Any]:
        """The full article about a story in the language in use, written by Gemini the first time it is asked for.
        {"ok": True, "article": text}, or {"ok": False, "reason": why} and, if it is known, "retry_after_sec"."""
        story, language = self._story(story_id), self.language
        if story is None:
            return {"ok": False, "reason": "this story is gone"}

        def grow(draft: str, percent: int) -> None:
            story.draft, story.draft_language, story.progress = draft, language, percent

        with story.writing:  # whoever asks for it meanwhile gets the same one
            if language not in story.articles:
                if not self.client.online:
                    return {"ok": False, "reason": "AI offline"}
                grow("", 0)
                article = write_article(self.client, story, language, self.collector.material(story), self.market(story.ts), grow)
                if article:
                    story.articles[language] = article
            if language in story.articles:
                return {"ok": True, "article": story.articles[language]}
        wait = math.ceil(self.client.wait_left())
        if wait:
            return {"ok": False, "reason": f"Gemini quota reached. Try again in about {math.ceil(wait / 60)} min", "retry_after_sec": wait}
        return {"ok": False, "reason": "Gemini gave no usable answer"}

    def get_event_article_progress(self, story_id: str) -> Dict[str, Any]:
        """How far the article is that is being written now, and what of it is there. Nothing of one in another language."""
        story = self._story(story_id)
        mine = story is not None and story.draft_language == self.language
        return {"ok": story is not None, "progress": story.progress if mine else 0, "text": story.draft if mine else ""}

    def link_of(self, story_id: str) -> str:
        """The page of a story, "" when there is none."""
        story = self._story(story_id)
        return story.link if story is not None else ""

    # --- For the page ---------------------------------------------------------------------------------------------

    def _show(self) -> None:
        """Builds the list for the page anew. The old one is left as it is: the page may be reading it."""
        self._shown = [
            {"id": s.id, "ts": s.ts, "source": s.source, "domain": s.domain, **dict(zip(("headline", "summary"), s.words(self.language))), "urgency": s.urgency, "sentiment": s.sentiment, "actions": s.actions, "has_page": bool(s.link)}
            for s in self.stories[:SHOWN_STORIES]
        ]

    def shown_events(self) -> List[Dict[str, Any]]:
        return self._shown

    def direction(self) -> Dict[str, Any]:
        with self.lock:
            self._expire()
            return {"bias": self.bias, "risk_multiplier": round(self.risk_multiplier, 2), "confidence": round(self.confidence, 2), "blocked_today": self.blocked_today, **self._weight()}

    def _weight(self) -> Dict[str, Any]:
        """What the news of the last hour say together, and which of them weigh how much, the heaviest first. They lose
        weight slowly, so once a minute is enough."""
        now = time.time()
        if self._weighed[0] is not self._shown or self._weighed[1] != int(now // 60):
            (lean, urgency, _), counted = weigh(self.stories, now), sorted(votes(self.stories, now), key=lambda vote: -vote[0])
            total = sum(weight for weight, _, _ in counted)
            shares = [{"id": s.id, "share": round(weight / total, 3)} for weight, _, s in counted]
            self._weighed = (self._shown, int(now // 60), {"lean": round(lean, 2), "urgency": round(urgency, 1), "shares": shares})
        return self._weighed[2]

    def ai_status(self) -> Dict[str, Any]:
        client = self.client
        return {
            "online": client.online,
            "trouble": client.trouble,
            "retry_sec": math.ceil(client.wait_left()),
            "model": client.model,
            "model_in_use": client.model_in_use,
            "requests": client.requests,
            "failed": client.failed,
            "tokens": client.tokens,
        }
