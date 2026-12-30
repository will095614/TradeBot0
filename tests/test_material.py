"""What an article is written from: the words of a page, the posts of a forum and the price since then."""
from types import SimpleNamespace
import json
import time

import pytest

from src.intelligence import material
from src.intelligence.material import MOST, PAGE_BYTES, Posts, clean_text, market_line, move_since, read_page, readable, safe_link

FACT = "The fund took in 1.2 billion dollars on Monday, the most since March, according to the issuer."
REST = "".join(f"<p>Paragraph {i}: {FACT}</p>" for i in range(1, 13))


# --- A page -------------------------------------------------------------------------------------


def test_the_paragraphs_of_a_page_are_found_and_its_menus_and_notices_are_not():
    menu = f"<nav><ul><li>Markets and prices and everything else you never wanted to know</li></ul></nav><script>var a = '<p>{FACT}</p>'</script>"
    notice = "<p>Subscribe to our newsletter for more stories like this one.</p><p>Short</p><figure><p>A caption that is long enough to be taken for a paragraph</p></figure>"
    read = readable(f"<html>{menu}<article><header><p>By a person who has written many other stories</p></header><h2>Inflows rise</h2><p>{FACT}</p>{REST}{notice}</article></html>")
    assert read.startswith(f"Inflows rise\n{FACT}\nParagraph 1: ") and read.endswith(f"Paragraph 12: {FACT}")


def test_teasers_of_other_stories_are_not_the_article():
    teasers = "<article><p>Another story that has nothing to do with this one at all</p></article>"
    assert "Paragraph 12" in readable(f"{teasers}<div>{REST}</div>{teasers}")


def test_a_careless_page_is_read_as_well():
    """Paragraphs that never end, words with links and signs in them, and a menu that was left open inside of another part."""
    read = readable(f"<div><nav><ul><li>Menu</div><p>First <b>bold</b> &amp; plain, and it goes on for long enough<br>on two lines<p>{FACT}")
    assert read == f"First bold & plain, and it goes on for long enough on two lines\n{FACT}"


def test_the_text_for_search_engines_counts_when_the_page_has_none():
    long = f"{FACT} " * 2000
    page = '<script type="application/ld+json">' + json.dumps({"articleBody": f'He said "yes".\n{long}'}) + "</script>"
    assert readable(page).startswith('He said "yes". The fund') and len(readable(page)) == MOST
    for nothing in ("<div id=root></div>", '<script>{"articleBody": "never ends</script>', "", "<", "<p", "</p></p>"):
        assert readable(nothing) == ""


def test_a_hostile_page_does_not_take_long():
    began = time.perf_counter()
    for unit in ("<svg ", "<p>", "<li><nav>", "</p>", "<div></p>", '"articleBody": "', "<!--", "<!", "<script>", "<a b=\"", "<a '>\"", "&#", "<", "<script "):
        readable(unit * 20_000)
        clean_text(unit * 20_000)
    assert time.perf_counter() - began < 5  # the parser of Python takes minutes for the first of them


def test_only_pages_on_the_web_are_opened():
    for good in ("https://example.com/a-b?c=1&d=2", "https://news.example.co.uk"):
        assert safe_link(f" {good}\n") == good
    for bad in ("", None, "http://example.com/a", "https://192.168.0.1/admin", "https://localhost/x", "https://router.local/x", "https://nas.lan", "file:///etc/hosts", "https://a.com@10.0.0.1/", "https://a.com:8080/", "https://a.com\\@b.com/", "javascript:alert(1)"):
        assert safe_link(bad) == "", bad


@pytest.fixture
def web(monkeypatch):
    """Pages by their address: text, bytes, or (status, address) that points on."""
    pages, asked = {}, []

    def get(url, headers, **_):
        asked.append((url, headers["User-Agent"]))
        page = pages[url]
        to = page[1] if isinstance(page, tuple) else ""
        body = b"" if to else page if isinstance(page, bytes) else page.encode()
        answer = SimpleNamespace(is_redirect=bool(to), headers={"Location": to, "Content-Type": "text/html"}, raise_for_status=lambda: None, iter_content=lambda n: (body[i:i + n] for i in range(0, len(body), n)))
        return Opened(answer)

    class Opened:
        def __init__(self, answer):
            self.answer = answer

        def __enter__(self):
            return self.answer

        def __exit__(self, *_):
            return False

    monkeypatch.setattr(material.requests, "get", get)
    return pages, asked


def test_a_page_may_point_on_but_never_into_the_network_at_home(web):
    pages, asked = web
    pages.update({"https://a.example/1": (302, "/2"), "https://a.example/2": (301, "https://b.example/3"), "https://b.example/3": f"<p>{FACT}</p>"})
    assert read_page("https://a.example/1", "agent") == FACT and [url for url, _ in asked] == list(pages) and asked[0][1] == "agent"
    asked.clear()
    pages["https://a.example/1"] = (302, "https://192.168.0.1/admin")
    assert read_page("https://a.example/1", "agent") == "" and len(asked) == 1
    pages["https://a.example/1"] = (302, "https://a.example/1")  # in circles
    assert read_page("https://a.example/1", "agent") == "" and len(asked) == 1 + material.HOPS
    assert read_page("http://a.example/1", "agent") == ""


def test_pages_are_read_in_their_own_signs_and_not_without_end(web):
    pages, asked = web
    words = "以太幣基金連續第五天流入資金，本週總額創下夏季以來新高，現貨市場的成交量也隨之放大，兩家大型發行商同一天調降了費用。"
    pages.update({"https://a.example/1": f'<meta charset="big5"><p>{words}</p>'.encode("big5"), "https://a.example/2": f'<meta charset="made-up"><p>{words}</p>', "https://a.example/3": f"<p>{FACT}</p>" + "x" * (3 * PAGE_BYTES)})
    assert read_page("https://a.example/1", "a") == read_page("https://a.example/2", "a") == words
    assert read_page("https://a.example/3", "a") == FACT


# --- A forum and the market ------------------------------------------------------------------------


def test_posts_are_counted():
    some = Posts("ann [Bullish]: $BTC.X up, $ETH.X too\nbob [Bearish]: $btc.x down\nann: nothing to say\nnot a post")
    assert (some.facts, some.call) == ("3 posts by 2 people; marked bullish 1, marked bearish 1, the others unmarked.", "NONE")
    bears = "a [Bearish]: down\n" * 4
    assert Posts(bears + "b [Bullish]: up").call == "DOWN WEAK" and Posts(bears + "b [Bullish]: up\n" * 3).call == "NONE"
    assert Posts("b [Bullish]: up\n" * 5).call == "UP WEAK" and Posts("").call == "NONE"


def test_the_market_since_a_story_in_one_line():
    minutes = [{"t": 6000.0 + i * 60, "c": 100.0 + i} for i in range(60)]
    charts = [minutes, [{"t": i * 900.0, "c": 50.0} for i in range(10)]]
    assert move_since(charts, 6030.0, 110.0) == pytest.approx(10.0)
    assert move_since(charts, 1000.0, 110.0) == pytest.approx(120.0)  # too long ago for short candles
    assert move_since(charts, -5.0, 110.0) is None and move_since(charts, 99999.0, 110.0) is None and move_since([], 0.0, 1.0) is None
    assert market_line(charts, 110.0, 1.5, 90.0, 1200.0, 6030.0, 6030.0 + 3600) == (
        "ETH/USD is at 110.00: +1.50% in 24 hours (from 90.00 to 1,200.00), +10.00% in the last hour, +10.00% since this story was published.")
    assert market_line([], 110.0, 1.5, 90.0, 120.0, 0.0, 0.0) == "ETH/USD is at 110.00: +1.50% in 24 hours (from 90.00 to 120.00)." and market_line(charts, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0) == ""
