"""The news: fetching, reading, and what they may do to a trade. The feeds and Gemini are played by the tests."""
from decimal import Decimal as D
from types import SimpleNamespace
import json
import threading
import time

import pytest

from src import paths
from src.arena.order import OrderSide
from src.competitors.signals import Setup
from src.data.live_engine import LiveArenaEngine
from src.intelligence import ingestion, macro_commander
from src.intelligence.ingestion import FEED_REGISTRY, NewsCollector, clean_text, parse_feed, parse_polymarket, parse_stocktwits, parse_time
from src.intelligence.macro_commander import BOTH, LONG, NOTHING, SHORT, MacroCommander, weigh
from src.intelligence.stories import Story, is_english, read_by_rules, read_with_gemini, speaks, write_article
from trading_helpers import setup_for

BUY, SELL = OrderSide.BUY, OrderSide.SELL
NOW = 1_800_000_000.0
FEED = {"id": "x", "name": "Outlet", "domain": "crypto", "tier": 1, "type": "rss", "url": "https://example.com/x"}


class Gemini:
    """Stands in for the client. `answers`: what it says next. `asked`: the questions it got, `orders`: what it was told to do."""

    def __init__(self, *answers, online=True):
        self.answers, self.asked, self.orders, self.online, self.wait, self.trouble = list(answers), [], [], online, 0.0, ""

    def go_online(self):
        return self.online

    def wait_left(self):
        return self.wait

    def ask(self, system, question, max_tokens, timeout=60.0):
        self.asked.append(question)
        self.orders.append(system)
        return self.answers.pop(0) if self.answers else None

    def write(self, system, question, max_tokens, timeout, on_progress):
        on_progress("Half of " * 400)
        return self.ask(system, question, max_tokens)


def story(title="Ether rallies on record inflows", minutes=5.0, sentiment=0.6, urgency=7, tier=1, source="Outlet", now=None) -> Story:
    ts = (time.time() if now is None else now) - minutes * 60
    return Story(source, "crypto", title, ts, "", tier, told={"en": (title, title)}, urgency=urgency, sentiment=sentiment)


def commander(*found, answers=(), online=True, now=None) -> MacroCommander:
    """One whose stories have been read already. judge() lets it think about them."""
    c = MacroCommander(Gemini(*answers, online=online), SimpleNamespace(fetch=lambda stopped: [], pick=lambda s, n: s[:n], done=lambda s: None, material=lambda s: s.snippet))
    c.stories = list(found)
    return c


def judge(c, bias, risk=1.4, confidence=0.9):
    c.client.answers = [{"directional_bias": bias, "risk_multiplier": risk, "confidence": confidence}]
    c._judged = ()
    c.refresh(lambda: False)
    return c.bias


def two(sentiment=0.6, minutes=1.0, **more):
    """As few stories as can carry a direction."""
    more.update(minutes=minutes)
    return story("Ether funds report record inflows", sentiment=sentiment, **more), story("Large bank opens ether trading desk", sentiment=sentiment, **more)


# --- What the sources send ------------------------------------------------------------------


RSS = """<?xml version="1.0"?><rss xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><title>Outlet</title>
<item><title>Ether &amp;amp; Bitcoin <![CDATA[<b>rise</b>]]></title><description><![CDATA[<script>x()</script><p>By 5%</p>]]></description>
<pubDate>Fri, 15 Jan 2027 07:00:00 GMT</pubDate></item>
<item><title>No date here</title></item><item><title> </title></item>
<item><title>From tomorrow</title><dc:date>2027-01-20T00:00:00Z</dc:date></item></channel></rss>"""
ATOM = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>8-K - Example Corp</title><summary>Filed</summary>
<updated>2027-01-15T02:00:00-05:00</updated></entry></feed>"""


def test_feeds_are_read_with_their_own_dates():
    found = parse_feed(RSS, FEED, NOW)
    assert [(s.title, s.snippet, NOW - s.ts) for s in found] == [
        ("Ether & Bitcoin rise", "By 5%", 3600.0), ("No date here", "", 0.0), ("From tomorrow", "", 0.0),
    ]
    entry, = parse_feed(ATOM, FEED, NOW)
    assert (entry.title, entry.snippet, NOW - entry.ts) == ("8-K - Example Corp", "Filed", 3600.0)


@pytest.mark.parametrize("raw, ts", [
    ("2027-01-15T08:00:00Z", NOW), ("2027-01-15T08:00:00", NOW), ("Fri, 15 Jan 2027 08:00:00 +0000", NOW), ("2099-01-01", NOW),
    ("", None), (None, None), ("yesterday", None), ("1960-01-01", None),
])
def test_dates_come_in_every_form(raw, ts):
    assert parse_time(raw, NOW) == ts


def test_text_loses_its_html():
    assert clean_text("a&nbsp;<b>b</b>\n <style>p{}</style>&lt;i&gt;c&lt;/i&gt;") == "a b c" and clean_text(None) == ""


def test_what_people_bet_on():
    raw = json.dumps([
        {"title": "ETH above $5,000?", "volume24hr": "1234.5", "markets": [{"outcomes": '["Yes", "No"]', "outcomePrices": '["0.21", "0.79"]'}]},
        {"title": ""}, {"title": "No odds yet"},
    ])
    first, second = parse_polymarket(raw, FEED, NOW)
    assert first.snippet == "Odds: Yes 21%, No 79%. $1,234 traded in 24 hours" and second.title == "No odds yet"
    later, _ = parse_polymarket(raw.replace("0.21", "0.35"), FEED, NOW + 600)
    assert later.key == first.key  # other odds, the same story


def test_a_forum_is_one_story():
    messages = [{"body": f"<b>Message</b> {i}", "created_at": "2027-01-15T07:30:00Z", "user": {"username": "someone"}, "entities": {"sentiment": {"basic": "Bullish"} if i else None}} for i in range(30)]
    found, = parse_stocktwits(json.dumps({"messages": [{"body": " "}, *messages]}), {**FEED, "name": "Stocktwits"}, NOW)
    assert found.title == "Stocktwits: Message 0" and found.snippet.startswith("someone: Message 0\nsomeone [Bullish]: Message 1") and len(found.snippet) <= 1200
    assert NOW - found.ts == 1800.0 and parse_stocktwits('{"messages": []}', FEED, NOW) == []


FACT = "The fund took in 1.2 billion dollars on Monday, the most since March, according to the issuer."


def test_feeds_say_where_the_whole_story_stands():
    whole = "".join(f"<p>{i} {FACT}</p>" for i in range(20))
    rss_ = f"""<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><item><title>T</title><link> https://example.com/a </link>
        <description>Two words</description><content:encoded><![CDATA[{whole}]]></content:encoded></item><item><title>U</title><link>http://192.168.0.1/x</link></item></channel></rss>"""
    first, second = parse_feed(rss_, FEED, NOW)
    assert first.link == "https://example.com/a" and first.snippet == "Two words" and f"19 {FACT}" in first.body and (second.link, second.body) == ("", "")
    entry, = parse_feed(ATOM.replace("<summary>", '<link rel="self" href="https://a.example/self"/><link rel="alternate" href="https://a.example/8k"/><summary>'), FEED, NOW)
    assert entry.link == "https://a.example/8k"
    bet, = parse_polymarket(json.dumps([{"title": "ETH in June", "slug": "eth-june", "description": "<p>Decided by a price.</p>", "markets": [
        {"question": "Above 4,000?", "volume24hr": 5, "outcomes": '["Yes"]', "outcomePrices": '["0.2"]'}, {"question": "Above 5,000?", "volume24hr": 900, "outcomes": '["Yes"]', "outcomePrices": '["0.1"]'}]}]), FEED, NOW)
    assert bet.link == "https://polymarket.com/event/eth-june" and bet.body == "Above 5,000?: Yes 10%, $900 in 24 hours\nAbove 4,000?: Yes 20%, $5 in 24 hours\nRules: Decided by a price."


def test_the_page_of_a_story_is_read_once_and_only_when_the_feed_did_not_send_the_text(monkeypatch):
    monkeypatch.delenv(paths.OFFLINE_ENV)
    opened, page = [], "\n".join(f"{i} {FACT}" for i in range(20))

    def read(link, agent):
        opened.append(link)
        if "broken" in link:
            raise ingestion.requests.ConnectionError
        return page

    monkeypatch.setattr(ingestion, "read_page", read)
    make = lambda link, body="", domain="crypto": Story("S", domain, "T", NOW, "Two words", link=link, body=body)  # noqa: E731
    short = make("https://example.com/a")
    assert NewsCollector.material(short) == page == NewsCollector.material(short) and len(opened) == 1
    assert NewsCollector.material(make("https://example.com/b", page + "!")) == page + "!" and len(opened) == 1
    for other in (make("https://example.com/broken"), make(""), make("https://example.com/c", domain="corporate"), make("https://example.com/d", domain="prediction")):
        assert NewsCollector.material(other) == "Two words"
    assert opened[1:] == ["https://example.com/broken"]
    monkeypatch.setenv(paths.OFFLINE_ENV, "1")
    assert NewsCollector.material(make("https://example.com/e")) == "Two words" and len(opened) == 2


def test_the_list_of_feeds_is_sound():
    assert len({e["id"] for e in FEED_REGISTRY}) == len(FEED_REGISTRY) >= 10
    for e in FEED_REGISTRY:
        assert e["url"].startswith("https://") and e["type"] in ingestion.PARSERS and e["tier"] in macro_commander.TIER_WEIGHTS and e["name"] and e["domain"]


# --- Collecting -----------------------------------------------------------------------------------


@pytest.fixture
def web(monkeypatch):
    """Every feed gives what `web` says for its id; an exception or nothing at all if it is missing."""
    monkeypatch.delenv(paths.OFFLINE_ENV)
    monkeypatch.setattr(ingestion, "FEED_REGISTRY", [{**FEED, "id": i, "name": i, "url": f"https://example.com/{i}", "type": "stocktwits" if i == "forum" else "rss"} for i in ("one", "two", "forum")])
    given, asked = {}, []

    def get(url, **_):
        name = url.rsplit("/", 1)[-1]
        asked.append(name)
        body = given[name]
        return SimpleNamespace(__enter__=None, raise_for_status=lambda: None, iter_content=lambda n: iter([body[:50].encode(), body[50:].encode()]))

    class Opened:
        def __init__(self, response):
            self.response = response

        def __enter__(self):
            return self.response

        def __exit__(self, *_):
            return None

    monkeypatch.setattr(ingestion.requests, "get", lambda url, **more: Opened(get(url, **more)))
    given["asked"] = asked
    return given


def rss(*titles, minutes=5):
    when = time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(time.time() - minutes * 60))
    return "<rss><channel>" + "".join(f"<item><title>{t}</title><pubDate>{when}</pubDate></item>" for t in titles) + "</channel></rss>"


def test_one_silent_feed_does_not_stop_the_others(web):
    web["two"] = rss("Two speaks")
    assert [s.title for s in NewsCollector().fetch()] == ["Two speaks"]
    web["one"] = "<rss><broken"
    assert [s.title for s in NewsCollector().fetch()] == ["Two speaks"]


def test_a_story_is_offered_until_it_was_read(web):
    web.update(one=rss("First", "Second"), two=rss("first!", minutes=1))
    collector = NewsCollector()
    found = collector.fetch()
    assert [s.title for s in found] == ["first!", "Second"]  # the same story from two outlets comes once
    assert len(collector.fetch()) == 2
    collector.done(found[:1])
    assert [s.title for s in collector.fetch()] == ["Second"]


def test_old_stories_and_long_lists_are_left_out(web):
    web.update(one=rss("Old", minutes=49 * 60), two=rss(*(f"Story number {i}" for i in range(20))))
    assert len(NewsCollector().fetch()) == ingestion.PER_SOURCE


def test_a_feed_that_never_ends_is_cut_off(web, monkeypatch):
    monkeypatch.setattr(ingestion, "MAX_BYTES", 60)
    web["one"] = rss("Something")
    assert NewsCollector().fetch() == []


def test_forums_are_asked_every_quarter_of_an_hour(web, monkeypatch):
    collector = NewsCollector()
    collector.fetch()
    collector.fetch()
    assert web["asked"].count("forum") == 1 and web["asked"].count("one") == 2
    collector._forums_at -= ingestion.FORUM_SEC
    collector.fetch()
    assert web["asked"].count("forum") == 2


def test_nothing_is_fetched_offline_or_after_the_end(web, monkeypatch):
    web["one"] = rss("Something")
    assert NewsCollector().fetch(lambda: True) == []
    monkeypatch.setenv(paths.OFFLINE_ENV, "1")
    assert NewsCollector().fetch() == [] and web["asked"] == []


def test_no_source_takes_all_the_places():
    loud = [story(f"Loud {i}", minutes=i, source="Loud") for i in range(9)]
    quiet = [story(f"Quiet {i}", minutes=20 + i, source=f"Quiet {i}") for i in range(3)]
    assert [s.title for s in NewsCollector.pick(loud + quiet, 6)] == ["Loud 0", "Loud 1", "Quiet 0", "Quiet 1", "Quiet 2", "Loud 2"]


def test_the_memory_for_stories_has_an_end(monkeypatch):
    monkeypatch.setattr(ingestion, "REMEMBERED", 10)
    collector = NewsCollector()
    collector.done([story(f"Story {i}") for i in range(25)])
    assert list(collector._seen) == [f"story {i}" for i in range(15, 25)]


# --- Reading ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("title, sentiment, urgency", [
    ("Ether surges to a record as funds launch", 0.7, 6), ("Exchange hack: 40 million drained in exploit", -0.7, 7),
    ("Ethereum developers meet in Prague", 0.0, 5), ("Fedora 42 released", 0.0, 5), ("Bank issues a warning about forecasts", 0.0, 5),
    ("War fears freeze markets", -0.45, 9),
])
def test_rules_count_whole_words(title, sentiment, urgency):
    s = Story("Outlet", "crypto", title, NOW, "Its own words.")
    assert read_by_rules(s) and (s.sentiment, s.urgency) == (sentiment, urgency)
    assert s.told == {"en": (title, "Its own words.")}


def test_what_nobody_can_translate_here_is_left_out():
    assert not read_by_rules(Story("Outlet", "crypto", "以太坊上漲", NOW)) and not is_english("ビットコイン") and is_english("Naïve café")
    s = Story("Outlet", "crypto", "Ether rises", NOW, "以太坊上漲")
    assert read_by_rules(s) and s.words("en") == ("Ether rises", "Ether rises")


def test_gemini_reads_several_stories_with_one_question():
    given = [Story("Outlet", "crypto", t, NOW, "s" * 500) for t in ("以太坊上漲", "Second", "Third", "Fourth")]
    client = Gemini({"events": [
        {"index": 1, "urgency_score": 8, "sentiment_score": 0.456, "headline": "Ether rises", "summary": "It went up."},
        {"index": "2", "urgency_score": 99, "sentiment_score": "nan", "headline": "Two", "summary": "Second."},
        {"index": 3, "headline": "以太坊", "summary": "Not English."},
        {"index": 2, "headline": "Again", "summary": "Twice."}, {"index": 9, "headline": "x", "summary": "y"}, {"index": 4, "headline": "", "summary": "Empty"},
        "nonsense", {"index": None},
    ]})
    assert [s.title for s in read_with_gemini(client, given)] == ["以太坊上漲", "Second"]
    assert (given[0].told, given[0].urgency, given[0].sentiment) == ({"en": ("Ether rises", "It went up.")}, 8, 0.46) and (given[1].urgency, given[1].sentiment) == (10, 0.0)
    assert len(client.asked) == 1 and "4. [Outlet | crypto] Title: Fourth | Snippet: " in client.asked[0] and "s" * 451 not in client.asked[0]


@pytest.mark.parametrize("answer", [None, {}, {"events": None}, {"events": {"index": 1}}, {"events": [[]]}])
def test_a_useless_answer_reads_nothing(answer):
    assert read_with_gemini(Gemini(answer), [story()]) == []


def test_stories_are_there_before_gemini_has_read_them():
    found, early = [Story("Outlet", "crypto", t, time.time() - i) for i, t in enumerate(("Ether funds take in money", "Never read", "Read later on"))], []
    client = Gemini()
    c = MacroCommander(client, SimpleNamespace(fetch=lambda stopped: found, pick=NewsCollector.pick, done=lambda s: early.append([x.title for x in s])))

    def ask(system, question, max_tokens, timeout=60.0):
        early.append([e["headline"] for e in c.shown_events()])
        if len(early) > 1:
            return None
        found[2].draft_language = "en"  # the user has opened it meanwhile
        return {"events": [{"index": 1, "urgency_score": 7, "sentiment_score": 0.8, "headline": "Money flows in", "summary": "For the fifth day."}]}

    client.ask = ask
    c.refresh(lambda: False)
    assert early[:2] == [["Ether funds take in money", "Never read", "Read later on"], ["Ether funds take in money"]]  # what nobody could read is offered again
    assert [(e["headline"], e["urgency"]) for e in c.shown_events()] == [("Money flows in", 7), ("Read later on", 5)]


def test_without_an_answer_the_rules_read():
    fetched = [Story("Outlet", "crypto", "Ether surges", time.time())]
    for client in (Gemini(online=False), Gemini(None)):
        c = MacroCommander(client, SimpleNamespace(fetch=lambda stopped: list(fetched), pick=NewsCollector.pick, done=lambda s: None))
        c.refresh(lambda: False)
        assert [e["headline"] for e in c.shown_events()] == ["Ether surges"] and c.bias == BOTH


def test_news_are_shown_newest_first_and_not_twice(monkeypatch):
    batches = [[story("Older one", minutes=30), story("Newest one", minutes=1)], [story("newest ONE!", minutes=0), story("Between them", minutes=9)]]
    c = MacroCommander(Gemini(online=False), SimpleNamespace(fetch=lambda stopped: batches.pop(0), pick=NewsCollector.pick, done=lambda s: None))
    c.refresh(lambda: False)
    before = c.shown_events()
    c.refresh(lambda: False)
    assert [e["headline"] for e in c.shown_events()] == ["Newest one", "Between them", "Older one"] and len(before) == 2
    assert "snippet" not in c.shown_events()[0] and "article" not in c.shown_events()[0]


# --- In another language ------------------------------------------------------------------------------------


def retold(*words, scores=(1, -1.0)):
    """What Gemini says about stories it reads again. None: it says nothing about that one."""
    return {"events": [{"index": i, "headline": w, "summary": w + "。", "urgency_score": scores[0], "sentiment_score": scores[1]} for i, w in enumerate(words, 1) if w]}


def test_gemini_reads_in_the_language_of_the_page():
    found = [Story("Outlet", "crypto", t, time.time()) for t in ("Ether rises", "Bank opens desk")]
    client = Gemini(retold("以太坊上漲", "Still English"))
    c = MacroCommander(client, SimpleNamespace(fetch=lambda stopped: found, pick=NewsCollector.pick, done=lambda s: None))
    c.speak("zh-Hant")
    c.refresh(lambda: False)
    assert [e["headline"] for e in c.shown_events()] == ["以太坊上漲"] and c.shown_events()[0]["summary"] == "以太坊上漲。"  # what is not Chinese is left out
    assert "Traditional Chinese" in client.orders[0] and "LANGUAGE" not in client.orders[0]


def test_another_language_changes_the_words_and_nothing_else():
    c = commander(*(story(f"Story number {i}", minutes=i, sentiment=0.5, urgency=7) for i in range(10)))
    c.client.answers = [retold(*(f"第 {i} 則" for i in range(8))), retold("第 8 則", None)]
    assert c.speak("zh-Hant") and [e["headline"] for e in c.shown_events()][0] == "Story number 0"  # until it has been told
    c.retell(lambda: False)
    assert [e["headline"] for e in c.shown_events()] == [f"第 {i} 則" for i in range(9)] + ["Story number 9"]  # in two parts, those that are seen first
    assert {(e["urgency"], e["sentiment"]) for e in c.shown_events()} == {(7, 0.5)} and len(c.client.asked) == 2
    assert not c.speak("zh-Hant")  # what Gemini left out is not asked for again and again
    assert not c.speak("en") and c.shown_events()[3]["headline"] == "Story number 3"  # and the way back costs nothing
    c.retell(lambda: False)
    assert len(c.client.asked) == 2


@pytest.mark.parametrize("change", [{"online": False}, {"wait": 60.0}])
def test_nobody_is_asked_for_another_language_while_gemini_cannot_answer(change):
    c = commander(story())
    vars(c.client).update(change)
    assert not c.speak("zh-Hans") and c.shown_events()[0]["headline"] == "Ether rallies on record inflows"
    c.retell(lambda: False)
    assert c.client.asked == []
    vars(c.client).update(online=True, wait=0.0)
    assert c.speak("zh-Hans")  # later it can still be asked


def test_a_question_that_never_got_through_is_asked_again():
    c = commander(story())
    c.client.trouble = "quota"
    c.speak("zh-Hans")
    c.retell(lambda: False)
    c.client.trouble = ""
    assert len(c.client.asked) == 1 and c.speak("zh-Hans")


@pytest.mark.parametrize("title, told, language, shown", [
    ("Ether rises", {}, "zh-Hant", "Ether rises"), ("Ether rises", {"zh-Hans": ("以太坊上涨", "")}, "zh-Hant", "以太坊上涨"),
    ("Ether rises", {"zh-Hans": ("以太坊上涨", "")}, "en", "Ether rises"), ("以太坊上漲", {"en": ("Ether up", "")}, "zh-Hans", "Ether up"),
    ("以太坊上漲", {"zh-Hant": ("以太坊走高", "")}, "en", "以太坊走高"), ("Ether rises", {"en": ("Ether up", "")}, "en", "Ether up"),
])
def test_a_story_that_was_not_told_yet_shows_the_nearest_words(title, told, language, shown):
    assert Story("Outlet", "crypto", title, NOW, told=told).words(language)[0] == shown


# --- Weighing ---------------------------------------------------------------------------------------------


def test_the_lean_of_the_news_is_a_weighted_mean():
    a, b = story(minutes=0, sentiment=0.8, urgency=5, tier=0, now=NOW), story("Large bank leaves", minutes=60, sentiment=-0.4, urgency=10, tier=3, now=NOW)
    heavy, light = 1.5 * 1.0, 0.7 * 1.5 * 0.5
    lean, urgency, coverage = weigh([a, b], NOW)
    assert lean == pytest.approx((heavy * 0.8 - light * 0.4) / (heavy + light)) and urgency == pytest.approx((heavy * 5 + light * 10) / (heavy + light))
    assert coverage == pytest.approx(1.5)


def test_only_the_last_hour_counts_and_each_story_once():
    assert weigh([story(minutes=61, now=NOW)], NOW) == weigh([], NOW) == (0.0, 0.0, 0.0)
    versions = [story("Ether funds see record inflows today", minutes=0, tier=t, source=str(t), now=NOW) for t in (1, 2, 3)] + [story("Ether funds see record inflows", minutes=0, now=NOW)]
    assert weigh(versions, NOW)[2] == pytest.approx(1.0)


# --- Direction -----------------------------------------------------------------------------------------------


def test_a_claim_the_news_carry_is_followed():
    c = commander(*two(0.6))
    assert judge(c, LONG) == LONG
    assert c.allows(BUY) and not c.allows(SELL) and not c.allows(SELL)
    assert c.direction().items() >= {"bias": LONG, "risk_multiplier": 1.4, "confidence": 0.9, "blocked_today": 2}.items()
    assert judge(commander(*two(-0.6)), SHORT) == SHORT


@pytest.mark.parametrize("found, bias, confidence", [
    ((story(),), LONG, 0.9),  # one story alone
    (two(0.6), SHORT, 0.9),  # the news points the other way
    (two(0.05), LONG, 0.9),  # they point nowhere
    (two(0.6), LONG, 0.55),  # Gemini is not sure
    (two(0.6, minutes=70.0), LONG, 0.9),  # too old
    (two(-0.6), NOTHING, 0.9), (two(-0.9), NOTHING, 0.9),  # everything stops only with the strongest evidence
    (two(0.6), "BUY EVERYTHING", 0.9), (two(0.6), None, 0.9),
])
def test_a_claim_the_news_do_not_carry_changes_nothing(found, bias, confidence):
    c = commander(*found)
    assert judge(c, bias, confidence=confidence) == BOTH and c.allows(BUY) and c.allows(SELL)
    assert c.news_sizing_multiplier(1.0, BUY) <= 1.0  # and no trade gets larger


def test_the_page_hears_which_stories_weigh_how_much():
    heavy, light, old = story("Ether funds report record inflows", urgency=9), story("Bank opens a desk", sentiment=-0.2, urgency=3, tier=3), story("Old news", minutes=90)
    told = commander(old, light, heavy).direction()
    assert [s["id"] for s in told["shares"]] == [heavy.id, light.id] and sum(s["share"] for s in told["shares"]) == pytest.approx(1.0, abs=0.01)
    assert (told["lean"], told["urgency"]) == tuple(round(v, n) for v, n in zip(weigh([heavy, light], time.time()), (2, 1))) and told["shares"][0]["share"] > 0.7
    assert commander(old).direction().items() >= {"lean": 0.0, "urgency": 0.0, "shares": []}.items()


def test_a_black_swan_stops_every_entry():
    c = commander(*two(-0.95, urgency=10, minutes=1.0))
    assert judge(c, NOTHING) == NOTHING and not c.allows(BUY) and not c.allows(SELL)


def test_caution_counts_even_without_a_direction():
    c = commander(*two(0.6))
    judge(c, SHORT, risk=0.5, confidence=1.0)
    assert c.bias == BOTH and c.news_sizing_multiplier(1.0, BUY) == c.news_sizing_multiplier(1.0, SELL) == 0.5


@pytest.mark.parametrize("raw", ["nan", None, "a lot", [], float("inf"), -5])
def test_odd_numbers_from_gemini_are_harmless(raw):
    c = commander(*two(0.6))
    judge(c, LONG, risk=raw, confidence=raw)
    assert 0.5 <= c.risk_multiplier <= 1.5 and 0.0 <= c.confidence <= 1.0


def test_gemini_is_asked_once_for_each_state_of_the_news():
    c = commander(*two(0.6), answers=[{"directional_bias": LONG, "confidence": 0.9, "risk_multiplier": 1.2}, {"directional_bias": BOTH}])
    c.refresh(lambda: False)
    c.refresh(lambda: False)
    assert len(c.client.asked) == 1
    c.stories = [story("Something new happened"), *c.stories]
    c.refresh(lambda: False)
    assert len(c.client.asked) == 2 and c.bias == BOTH


def test_a_direction_ends_when_nothing_confirms_it():
    c = commander(*two(0.6))
    judge(c, LONG)
    c._since -= macro_commander.DIRECTION_SEC + 1
    assert c.allows(SELL) and c.direction()["bias"] == BOTH and c.news_sizing_multiplier(1.0, BUY) == 1.0


def test_a_direction_ends_when_the_price_goes_the_other_way():
    c = commander(*two(0.6))
    judge(c, LONG)
    for price in (3000.0, 3050.0, 2971.0):
        c.check_price(price)
        assert c.bias == LONG
    c.check_price(2970.0)  # 1% below the price when it was called
    assert c.bias == BOTH and judge(c, LONG) == BOTH  # the same claim is not accepted again at once
    c._rejected = (1, time.time() - macro_commander.REJECT_SEC)
    assert judge(c, LONG) == LONG


# --- What it does to a trade ------------------------------------------------------------------------------------


@pytest.mark.parametrize("risk, confidence, sensitivity, size", [
    (1.5, 1.0, 1.0, 1.5), (1.5, 0.75, 1.0, 1.25), (1.5, 1.0, 0.3, 1.15), (0.5, 1.0, 1.0, 0.5), (0.5, 0.75, 0.8, 0.8), (1.5, 0.5, 1.0, 1.0), (1.5, 1.0, 0.0, 1.0),
])
def test_how_much_larger_or_smaller(risk, confidence, sensitivity, size):
    c = commander(*two(0.6))
    c.bias, c.risk_multiplier, c.confidence, c._since = LONG, risk, confidence, time.time()
    assert c.news_sizing_multiplier(sensitivity, BUY) == pytest.approx(size)
    assert c.news_sizing_multiplier(sensitivity, SELL) == pytest.approx(min(1.0, size))  # never larger against the news


@pytest.fixture
def engine():
    engine = LiveArenaEngine()
    engine.broker.on_tick(D("3500"), timestamp=1000.0)
    engine.macro_commander.stories = [story()]
    yield engine
    engine.stop()


def test_the_news_change_the_size_but_never_stop_and_target(engine):
    bot, setup, news = engine.bot("comp_agg"), Setup(1, 250.0), engine.macro_commander
    news.risk_multiplier, news.confidence, news.lean, news._since = 0.5, 1.0, 0.5, time.time()
    assert engine._open_position(bot, setup, D("3500"), 1000.0)
    size, stop = bot.portfolio.position_qty, engine.broker.active_stops["comp_agg"].price
    bot.portfolio.reset()
    without = bot.entry_ticket(setup, D("3500"), engine.broker, 1000.0)
    assert (without.qty, size) == (D("10.0000"), D("6.0000"))  # 1 - 0.5 x 0.8, how much this bot listens
    assert without.stop_loss == stop == D("3250.00")


def test_the_news_stop_entries_but_never_a_close(engine):
    news = engine.macro_commander
    for bot in engine.bots:
        assert engine._open_position(bot, setup_for(bot.portfolio_id), D("3500"), 1000.0)
    news.bias, news.confidence, news._since = NOTHING, 1.0, time.time()
    assert all(engine._close_position(bot, 1100.0) for bot in engine.bots)
    assert not any(engine._open_position(bot, setup_for(bot.portfolio_id), D("3500"), 9e5) for bot in engine.bots)
    assert engine.intents["comp_cons"] == "Skipped a signal: the news points the other way" and news.blocked_today == 5


def test_a_story_shows_the_latest_action_of_each_bot(engine):
    engine._open_position(engine.bot("comp_cons"), setup_for("comp_cons"), D("3500"), 1000.0)
    engine._close_position(engine.bot("comp_cons"), 1100.0)
    engine._open_position(engine.bot("comp_orb"), setup_for("comp_orb", -1), D("3500"), 1200.0)
    engine.publish()
    actions = engine.state["events"][0]["actions"]
    assert [a["seat"] for a in actions] == ["comp_orb", "comp_cons"]
    assert actions[0]["action"].startswith("Opened short ") and actions[1]["action"].startswith("Closed long ")


# --- Full articles --------------------------------------------------------------------------------------------------


def test_an_article_is_written_once_and_kept():
    s = story()
    c = commander(s, answers=["word " * 60])
    readers = [threading.Thread(target=c.get_event_article, args=(s.id,)) for _ in range(4)]
    for r in readers:
        r.start()
    for r in readers:
        r.join(5)
    c.client.online = False
    assert c.get_event_article(s.id) == {"ok": True, "article": ("word " * 60).strip()} and len(c.client.asked) == 1
    assert c.get_event_article_progress(s.id) == {"ok": True, "progress": 95, "text": "Half of " * 400}  # what there was meanwhile


def test_an_article_is_written_in_the_language_of_the_page():
    s = story()
    c = commander(s, answers=["word " * 60, "字" * 80, "太短"])
    assert c.get_event_article(s.id)["article"].startswith("word")
    c.speak("zh-Hant")
    assert c.get_event_article_progress(s.id) == {"ok": True, "progress": 0, "text": ""}  # nothing of the English one
    assert c.get_event_article(s.id) == {"ok": True, "article": "字" * 80} and "Traditional Chinese" in c.client.orders[-1]  # Chinese says as much in fewer signs
    c.speak("zh-Hans")
    assert c.get_event_article(s.id)["ok"] is False
    c.speak("en")
    assert c.get_event_article(s.id)["article"].startswith("word") and len(c.client.asked) == 3  # it was kept


def test_an_article_that_cannot_be_written_says_why():
    s = story()
    c = commander(s, answers=["too short"])
    assert c.get_event_article("gone") == {"ok": False, "reason": "this story is gone"} and c.get_event_article_progress("gone")["ok"] is False
    assert c.get_event_article(s.id) == {"ok": False, "reason": "Gemini gave no usable answer"}
    c.client.wait = 100.0
    assert c.get_event_article(s.id) == {"ok": False, "reason": "Gemini quota reached. Try again in about 2 min", "retry_after_sec": 100}
    c.client.online = False
    assert c.get_event_article(s.id) == {"ok": False, "reason": "AI offline"}


def test_an_article_is_made_only_of_what_is_known():
    s = story()
    s.snippet = "The words of the source."
    client = Gemini("word " * 60)
    assert write_article(client, s, "en", "", "", lambda *_: None)
    assert all(part in client.asked[0] for part in (s.source, s.title, *s.told["en"], s.snippet)) and "Never invent" in client.orders[0] and "LANGUAGE" not in client.orders[0]
    assert "MARKET" not in client.asked[0] and "write no section" in client.orders[0]


def test_an_article_is_written_from_the_whole_story_and_the_market():
    s = story()
    c = commander(s, answers=["word " * 60])
    c.collector.material, c.market = lambda _: f"{FACT} " * 30, lambda since: f"ETH/USD is at 1,550.00 ({since == s.ts})."
    assert c.get_event_article(s.id)["ok"] and c.client.asked[0].startswith("MARKET: ETH/USD is at 1,550.00 (True).")
    assert "1.2 billion" in c.client.asked[0] and "two to four sections" in c.client.orders[0]


def test_an_article_in_the_wrong_language_is_translated_and_not_shown_before():
    english, chinese = "> [DOWN WEAK] Money leaves the funds.\n\n- **1.55 billion** dollars left in December.\n- Bitcoin holds 40,800.", "> [DOWN WEAK] 資金流出基金。\n\n- 十二月流出 **15.5 億**美元。\n- 比特幣守住 40,800。"
    assert speaks(chinese, "zh-Hant") and speaks(english, "en") and not speaks(english, "zh-Hant") and not speaks(chinese, "en")
    assert not speaks(english.split("\n")[0] + "\n" + chinese.split("\n", 1)[1], "zh-Hant") and speaks("> [DOWN", "zh-Hant")
    client, seen = Gemini(english, chinese, english, english), []
    assert write_article(client, story(), "zh-Hant", "", "", lambda text, _: seen.append(text)) == chinese
    assert set(seen) == {""} and "Translate" in client.orders[1] and client.asked[0].endswith("不要稱「故事」。")
    assert write_article(client, story(), "zh-Hant", "", "", lambda *_: None) == ""  # one that cannot be had in the right language is none


def test_talk_in_a_forum_never_moves_much():
    posts = "a [Bearish]: down\n" * 4 + "b [Bullish]: up"
    client = Gemini("> [DOWN STRONG] Most posts are bearish, and one names 1,400 as its target.")
    assert write_article(client, Story("S", "forum", "Posts", NOW, posts), "en", posts, "", lambda *_: None).startswith("> [DOWN WEAK] Most posts")
    assert "5 posts by 2 people" in client.asked[0] and '"> [DOWN WEAK] "' in client.orders[0]


def test_the_news_are_asked_for_less_often_without_requests():
    c = commander()
    assert c.digest_interval_sec(300.0) == 300.0
    c.client.wait = 5.0
    assert c.digest_interval_sec(300.0) == macro_commander.SLOW_NEWS_SEC
