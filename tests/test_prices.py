"""Live prices, the stream, past candles, and what is made of them. No test leaves this PC."""
from decimal import Decimal as D
import json
import threading
import time

import pytest
from websockets.sync.server import serve

from src import paths
from src.data import history, quotes, ws_feed
from src.data.candles import CHART_CANDLES, KEPT_MINUTES, CandleBook
from src.data.quotes import QuoteCascade, valid_quote
from src.data.ws_feed import StreamingCryptoFeed
from trading_helpers import DAY, made_up_market, rows

BINANCE = {"lastPrice": "3550.254", "bidPrice": "3550.10", "askPrice": "3550.40", "highPrice": "3600", "lowPrice": "3500", "priceChangePercent": "-1.25"}
KRAKEN = {"error": [], "result": {"XETHZUSD": {"c": ["3550.25", "1"], "b": ["3550.10"], "a": ["3550.40"], "h": ["3590", "3600"], "l": ["3510", "3500"], "o": "3500.00"}}}
COINBASE = {"price": "3550.25", "bid": "3550.10", "ask": "3550.40"}
COINBASE_DAY = {"open": "3500.00", "high": "3600", "low": "3500"}


@pytest.fixture
def exchanges(monkeypatch):
    """The three exchanges, each with an answer of its own. An answer of None: it is down."""
    monkeypatch.delenv(paths.OFFLINE_ENV)
    answers, asked = {}, []

    def get(self, url):
        asked.append(next(name for name in ("binance", "kraken", "coinbase") if name in url))
        answer = answers.get(url.rsplit("/", 1)[-1] if url.rsplit("/", 1)[-1] in answers else asked[-1])
        if answer is None:
            raise ConnectionError("down")
        return answer

    monkeypatch.setattr(QuoteCascade, "_get", get)
    return answers, asked


# --- Quotes -----------------------------------------------------------------------------


@pytest.mark.parametrize("answers, source, change", [
    ({"binance": BINANCE}, "Binance", "-1.25"), ({"kraken": KRAKEN}, "Kraken", "1.44"),
    ({"coinbase": COINBASE, "stats": COINBASE_DAY}, "Coinbase", "1.44"), ({"coinbase": COINBASE}, "Coinbase", "0"),
])
def test_every_exchange_tells_the_same_things(exchanges, answers, source, change):
    exchanges[0].update(answers)
    if source == "Coinbase" and "stats" not in answers:
        exchanges[0]["stats"] = None
    q = QuoteCascade().fetch()
    assert (q.source, q.price, q.bid, q.ask, q.change_24h_pct) == (source, D("3550.25"), D("3550.10"), D("3550.40"), D(change))
    assert (q.high_24h, q.low_24h) == ((D("3600"), D("3500")) if len(answers) > 1 or source != "Coinbase" else (D("3550.25"),) * 2)


def test_the_exchange_that_answered_is_asked_first_and_the_others_get_a_rest(exchanges, monkeypatch):
    answers, asked = exchanges
    clock = [1000.0]
    monkeypatch.setattr(quotes.time, "time", lambda: clock[0])
    answers["kraken"] = KRAKEN
    cascade = QuoteCascade()
    assert cascade.fetch().source == "Kraken" and asked == ["binance", "kraken"]
    assert cascade.fetch().source == "Kraken" and asked[2:] == ["kraken"]
    answers.update(kraken=None, binance=BINANCE)
    assert cascade.fetch() is None and asked[3:] == ["kraken", "coinbase"]  # Binance rests for a few more seconds
    clock[0] += quotes.REST_SEC + 1
    assert cascade.fetch().source == "Binance"


def test_nothing_is_asked_when_offline_or_stopped(exchanges, monkeypatch):
    exchanges[0]["binance"] = BINANCE
    assert QuoteCascade().fetch(stopped=lambda: True) is None
    monkeypatch.setenv(paths.OFFLINE_ENV, "1")
    assert QuoteCascade().fetch() is None and exchanges[1] == []


@pytest.mark.parametrize("price", [None, "", "0", "-5", "NaN", "Infinity", "abc", [1]])
def test_a_quote_without_a_price_is_none(price):
    assert valid_quote("Test", price) is None


def test_odd_details_never_reach_the_simulated_exchange():
    q = valid_quote("Test", "3000", bid="NaN", ask="-1", high="abc", low=None, change="inf")
    assert {q.price, q.bid, q.ask, q.high_24h, q.low_24h} == {D("3000.00")} and q.change_24h_pct == 0
    crossed = valid_quote("Test", "3000", bid="3010", ask="2990")
    assert crossed.bid == crossed.ask == D("3000.00")
    assert q.is_fresh(q.timestamp + 5) and not q.is_fresh(q.timestamp + 5.1)


# --- The stream ------------------------------------------------------------------------------


@pytest.fixture
def stream(monkeypatch):
    """A server like that of Binance. script(connection, number) says what it does with each visitor."""
    monkeypatch.delenv(paths.OFFLINE_ENV)
    monkeypatch.setattr(ws_feed, "FIRST_WAIT", 0.05)
    servers, feeds = [], []

    def begin(script):
        visits = []
        server = serve(lambda c: (visits.append(1), script(c, len(visits))), "127.0.0.1", 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        heard = []
        feed = StreamingCryptoFeed(heard.append, urls=(f"ws://127.0.0.1:{server.socket.getsockname()[1]}",))
        feeds.append(feed)
        feed.start()
        return feed, heard

    yield begin
    for feed in feeds:
        feed.stop()
    for server in servers:
        server.shutdown()


def _until(condition, seconds=5.0):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "it never happened"
        time.sleep(0.01)


def test_the_stream_hands_on_prices_and_survives_nonsense(stream):
    def script(connection, _):
        for message in ("not json", "[]", json.dumps({"c": "0"}), json.dumps({"c": "3000.10", "b": "3000", "a": "3000.20", "P": "2.5"})):
            connection.send(message)
        time.sleep(2)

    feed, heard = stream(script)
    _until(lambda: heard)
    assert heard[0].price == D("3000.10") and heard[0].change_24h_pct == D("2.50") and feed.is_fresh()
    feed.stop()
    assert not feed.is_fresh()


def test_the_stream_connects_again_by_itself(stream):
    def script(connection, number):
        connection.send(json.dumps({"c": str(3000 + number)}))  # and then it hangs up

    feed, heard = stream(script)
    _until(lambda: len(heard) >= 3)
    assert [q.price for q in heard[:3]] == [D("3001"), D("3002"), D("3003")] and feed.reconnects >= 2


def test_stopping_does_not_wait_for_a_silent_server(stream):
    feed, _ = stream(lambda connection, _: time.sleep(3))
    time.sleep(0.2)
    began = time.monotonic()
    feed.stop()
    assert time.monotonic() - began < 2.6


# --- Past candles ----------------------------------------------------------------------------------


class _Exchange:
    """Answers like the three public candle endpoints, from one list of closes."""

    def __init__(self, count, minutes=15):
        self.step = minutes * 60
        self.end = int(time.time() // self.step) * self.step + self.step
        self.candles = [(self.end - (count - i) * self.step, 100 + i, 103 + i, 99 + i, 101 + i) for i in range(count)]
        self.requests = []

    def get(self, _self, url, params, timeout):
        self.requests.append((url, params))
        if "binance" in url:
            fits = [c for c in self.candles if c[0] * 1000 <= params.get("endTime", 1e18)][-params["limit"]:]
            body = [[t * 1000, str(o), str(h), str(low), str(c), "5"] for t, o, h, low, c in fits]
        elif "kraken" in url:
            body = {"error": [], "result": {"XETHZUSD": [[t, str(o), str(h), str(low), str(c), "0", "5", 1] for t, o, h, low, c in self.candles[-720:]], "last": 1}}
        else:
            fits = [c for c in self.candles if params["start"] <= c[0] <= params["end"]]
            body = [[t, low, h, o, c, 5] for t, o, h, low, c in reversed(fits)]
        return _Response(body)


class _Response:
    def __init__(self, body):
        self.body = body

    __enter__ = lambda self: self  # noqa: E731
    __exit__ = lambda self, *_: None  # noqa: E731
    raise_for_status = lambda self: None  # noqa: E731
    json = lambda self: self.body  # noqa: E731


@pytest.mark.parametrize("down, asked", [((), "binance"), (("binance",), "kraken"), (("binance", "kraken"), "coinbase")])
def test_every_exchange_yields_the_same_candles(monkeypatch, down, asked):
    monkeypatch.delenv(paths.OFFLINE_ENV)
    exchange = _Exchange(480)

    def get(session, url, params, timeout):
        if any(name in url for name in down):
            raise ConnectionError("down")
        return exchange.get(session, url, params, timeout)

    monkeypatch.setattr(history.requests.Session, "get", get)
    found = history.fetch_candles(minutes=15, days=5)
    assert asked in exchange.requests[0][0]
    expected = [{"t": float(t), "o": float(o), "h": float(h), "l": float(low), "c": float(c)} for t, o, h, low, c in exchange.candles]
    assert found == expected[-len(found):] and len(found) >= 479


def test_long_histories_come_in_pages_without_gaps_or_repeats(monkeypatch):
    monkeypatch.delenv(paths.OFFLINE_ENV)
    exchange = _Exchange(95 * 96 + 50)
    monkeypatch.setattr(history.requests.Session, "get", lambda *args, **more: exchange.get(*args, **more))
    found = history.fetch_candles(minutes=15, days=95)
    assert len(found) == 95 * 96 and len(exchange.requests) == 10
    assert all(b["t"] - a["t"] == 900 for a, b in zip(found, found[1:]))


def test_without_any_exchange_there_are_no_candles(monkeypatch):
    assert history.fetch_candles(1, 1) == []
    monkeypatch.delenv(paths.OFFLINE_ENV)
    monkeypatch.setattr(history.requests.Session, "get", lambda *a, **k: _Response([]))
    assert history.fetch_candles(1, 1) == []


def test_impossible_candles_are_left_out():
    good = [100.0, 1.0, 2.0, 0.5, 1.5]
    assert history.clean([[200.0, 1, 1, 1, 0], good, [300.0, float("nan"), 1, 1, 1], good, [50.0, 3.0, 1.0, 9.0, 2.0]]) == [
        {"t": 50.0, "o": 3.0, "h": 9.0, "l": 1.0, "c": 2.0}, {"t": 100.0, "o": 1.0, "h": 2.0, "l": 0.5, "c": 1.5},
    ]


# --- Live candles --------------------------------------------------------------------------------------


def _minutes(count, start=DAY, price=3000.0):
    return rows([price + i % 7 for i in range(count)], start, step=60)


def test_every_chart_is_full_after_the_start():
    book = CandleBook()
    book.load_minutes(_minutes(1440))
    assert book.load_quarters(made_up_market(days=3)[:2 * 96], DAY + 2 * 86400) is True
    quarters = [r for r in made_up_market(days=3)]
    book = CandleBook()
    start = quarters[-1]["t"] + 900 - 86400
    book.load_minutes(_minutes(1440, start))
    assert [len(c) for c in book.charts().values()] == [CHART_CANDLES, CHART_CANDLES, 96]
    book.load_quarters(quarters, start + 86400)
    chart = book.charts()["candles_15m"]
    assert len(chart) > 150  # the minutes cover a day; what lies before comes from the closed candles
    assert all(b["t"] - a["t"] == 900 for a, b in zip(chart, chart[1:]))


def test_a_second_grows_the_running_candle_and_never_an_old_one():
    book = CandleBook()
    book.tick(DAY, 3000, 3010, 2990, 3005)
    book.tick(DAY + 30, 3005, 3020, 3000, 3015)
    assert book.minutes == [{"t": DAY, "o": 3000, "h": 3020, "l": 2990, "c": 3015}]
    book.tick(DAY + 60, 3015, 3016, 3014, 3016)
    book.tick(DAY + 59, 1, 9999, 1, 1)  # too late
    book.tick(DAY + 61, float("nan"), 1, 1, 1)
    assert [m["c"] for m in book.minutes] == [3015, 3016] and len(book.fives) == len(book.quarters) == 1
    assert (book.quarters[0]["h"], book.quarters[0]["l"]) == (3020, 2990)


def test_the_running_day_is_kept_and_no_more():
    book = CandleBook()
    book.load_minutes(_minutes(KEPT_MINUTES + 200))
    assert len(book.minutes) == KEPT_MINUTES


def test_what_was_heard_while_loading_stays_on_top():
    book = CandleBook()
    book.tick(DAY + 60 * 9 + 30, 3000, 3100, 3000, 3050)
    book.load_minutes(_minutes(10))
    assert len(book.minutes) == 10 and (book.minutes[-1]["h"], book.minutes[-1]["c"]) == (3100, 3050)


def _quarter_book():
    book = CandleBook()
    book.load_quarters(rows([3000.0] * 5, DAY), DAY + 5 * 900)
    return book


def test_fifteen_whole_minutes_become_one_closed_candle():
    book = _quarter_book()
    gaps = [book.tick(DAY + 4500 + i * 60, 3000 + i, 3002 + i, 2998 + i, 3000 + i) for i in range(16)]
    assert not any(gaps) and len(book.closed) == 6
    assert book.closed[-1] == {"t": DAY + 4500, "o": 3000, "h": 3016, "l": 2998, "c": 3014}


@pytest.mark.parametrize("minutes", [[0, 1, 2, 9, 10, 11, 12, 13, 14, 15], [0, 40]])
def test_a_gap_is_fetched_and_not_guessed(minutes):
    """After a pause or a lost connection the candle would mislead the bots."""
    book = _quarter_book()
    gaps = [book.tick(DAY + 4500 + i * 60, 3000, 3001, 2999, 3000) for i in minutes]
    assert gaps == [False] * (len(minutes) - 1) + [True] and len(book.closed) == 5
    assert book.load_quarters(rows([3000.0] * 9, DAY), DAY + 4500 + minutes[-1] * 60) is True


def test_closed_candles_are_merged_and_the_running_one_left_out():
    book = _quarter_book()
    fresh = [{"t": DAY + i * 900, "o": 5.0, "h": 9.0, "l": 4.0, "c": 5.0 + i} for i in range(3, 9)]
    assert book.load_quarters(fresh, DAY + 8 * 900 + 60) is True
    assert [c["c"] for c in book.closed] == [3000.0] * 3 + [8.0, 9.0, 10.0, 11.0, 12.0]
    assert book.load_quarters([], DAY + 11 * 900) is False  # the newest are missing


def test_the_measures_of_the_market():
    book = CandleBook()
    book.load_minutes(rows([3000.0 + 5 * i for i in range(60)], DAY, step=60, wick=0.0))
    assert book.rsi == 100.0 and book.swing == pytest.approx(5.0, abs=0.2)
    book.load_minutes([])
    book.minutes = []
    book.load_minutes(rows([3000.0] * 60, DAY, step=60, wick=0.0))
    assert book.rsi == 50.0 and book.swing == pytest.approx(0.0, abs=1e-6)
    book.load_quarters(rows([3000.0 + 5 * i for i in range(30)], DAY), DAY + 30 * 900)
    assert book.straightness == pytest.approx(1.0)
    assert _quarter_book().straightness is None  # not enough candles yet
