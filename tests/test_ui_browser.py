"""Real-browser checks of the whole page: first start, arena, trading by hand, news, settings.

Loads the shipped HTML/CSS/JS in headless Microsoft Edge (the engine behind
WebView2) and wires ``window.pywebview.api`` to the real Python bridge.

Everything is saved in a folder of the test, the live loop never starts, and every
browser request except the page itself is aborted and reported as a failure.
Skipped when Playwright or Edge is missing. Set TB0_UI_SCREENSHOT_DIR to keep
screenshots.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo
import json
import os
import re
import sys
import time

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import Error as PlaywrightError  # noqa: E402
from playwright.sync_api import expect, sync_playwright  # noqa: E402

from src.gui import dashboard as dashboard_module  # noqa: E402
from src.intelligence.config_manager import DPAPI_PREFIX  # noqa: E402
from src.intelligence.stories import Story  # noqa: E402
from tests.trading_helpers import quote, setup_for  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop UI")

APP_URL = "http://tradebot0.test/"
FAKE_KEY = "AIzaSyFakeKeyForBrowserTests01"
# Bridge calls a UI test must never trigger: they delete data, open other
# programs, or end the process.
FORBIDDEN_CALLS = {  # unless a test gives a canned answer
    "delete_all_local_data", "shutdown", "open_external_url", "open_story", "paste_key",
    "export_trade_journal", "toggle_fullscreen",
}
BRIDGE_SHIM = """
window.pywebview = { api: new Proxy({}, {
  get: (_, name) => (...args) => window.__tb0_bridge(String(name), args),
}) };
"""


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        try:
            instance = p.chromium.launch(channel="msedge", headless=True)
        except PlaywrightError as exc:
            pytest.skip(f"Microsoft Edge is not available: {exc}")
        yield instance
        instance.close()


class App:
    """The page under test plus the backend and problems observed so far."""

    def __init__(self, dash, page) -> None:
        self.dash = dash
        self.page = page
        self.problems: list[str] = []
        self.stubs: dict = {}  # canned bridge results, checked before the real backend
        self.calls: list[tuple] = []

    def bridge(self, name: str, args: list):
        self.calls.append((name, *args))
        if name in self.stubs:
            return self.stubs[name]
        if name in FORBIDDEN_CALLS:
            self.problems.append(f"forbidden bridge call: {name}")
            return {"ok": False}
        return getattr(self.dash._bridge, name)(*args)

    def open(self, arena: bool = True):
        self.page.goto(APP_URL)
        if arena:
            expect(self.page.locator("section.seats")).to_be_visible(timeout=20_000)
        return self.page

    def words(self, english: str, *values) -> str:
        """What the page says for this in the language in use."""
        return self.page.evaluate("([text, values]) => tr(text, ...values)", [english, list(values)])

    def tick(self, price: float) -> None:
        """One second of the live loop at this price."""
        engine = self.dash.engine
        engine._hear(quote(price, spread="1"))
        engine._take_prices(time.time())
        engine._harvest_fills()
        engine.publish()

    def called(self, name: str) -> list[tuple]:
        return [args for called, *args in self.calls if called == name]

    def disk_config(self) -> dict:
        return json.loads(self.dash.config_manager.config_file.read_text(encoding="utf-8"))

    def screenshot(self, name: str) -> None:
        out = os.environ.get("TB0_UI_SCREENSHOT_DIR")
        if out:
            self.page.wait_for_timeout(900)  # let entrance animations settle
            self.page.screenshot(path=str(Path(out) / f"{name}.png"))


@pytest.fixture
def app(browser, monkeypatch):
    monkeypatch.setattr(dashboard_module.LiveArenaEngine, "start_live_loop", lambda self: None)
    monkeypatch.setattr(dashboard_module.GeminiClient, "check", lambda self, key=None: (True, ""))
    dash = dashboard_module.ArenaDashboard()

    context = browser.new_context(viewport={"width": 2048, "height": 1082}, screen={"width": 2560, "height": 1440}, reduced_motion="reduce")
    page = context.new_page()
    running = App(dash, page)
    html = dashboard_module.HTML_TEMPLATE

    def route(route_):
        if route_.request.url == APP_URL:
            route_.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
        elif route_.request.url.endswith("/favicon.ico"):
            route_.fulfill(status=204)
        else:
            running.problems.append(f"unexpected request: {route_.request.url}")
            route_.abort()

    context.route("**/*", route)
    page.expose_function("__tb0_bridge", running.bridge)
    page.add_init_script(BRIDGE_SHIM)
    page.on("pageerror", lambda exc: running.problems.append(f"page error: {exc}"))
    page.on(
        "console",
        lambda msg: running.problems.append(f"console error: {msg.text}") if msg.type == "error" else None,
    )
    yield running
    context.close()
    dash.engine.stop()
    assert running.problems == []


def _start_with_market_data(app: App, joined: bool = True, language: str = "en") -> None:
    """An app that is set up, with two hours of made-up candles and a live price. joined: the user competes already."""
    manager, engine = app.dash.config_manager, app.dash.engine
    assert manager.save_config({"has_completed_onboarding": True})
    assert manager.save_look({"sky": "light", "compete": joined, "language": language})  # by default the sky depends on the time of day
    engine.speak(language)
    minute = int(time.time() // 60) * 60
    base = [3000 + (i % 24) * 2.5 + i * 0.4 for i in range(120)]
    engine.book.load_minutes([{"t": float(minute - (119 - i) * 60), "o": b, "h": b + 4, "l": b - 4, "c": b + 1.5} for i, b in enumerate(base)])
    engine.is_bootstrapped = True
    app.tick(3055)


def _open_trades(app: App) -> None:
    """Four bots hold something: two opened in the same second, one a minute earlier, one long before."""
    engine = app.dash.engine
    engine.live_orders_enabled = True
    for seat, minutes, side in (("comp_agg", 40, 1), ("comp_orb", 7, -1), ("comp_cons", 6, -1), ("comp_vwap", 6, -1)):
        price, at = Decimal(str(engine.book.minutes[-1 - minutes]["c"])), time.time() - minutes * 60
        engine.broker.on_tick(price, timestamp=at)
        assert engine._open_position(engine.bot(seat), setup_for(seat, side, 16, 20), price, at)
    engine.broker.current_price = engine.quote.price
    engine._harvest_fills()
    engine.publish()


def _button(page, name: str, **options):
    return page.get_by_role("button", name=name, exact=True, **options)


# --- First start ---------------------------------------------------------------

def test_first_start_saves_an_encrypted_key_and_the_look(app):
    page = app.open(arena=False)
    expect(page.get_by_role("heading", name="Should the bots read the news?")).to_be_visible()
    test, onward, field = _button(page, "Test"), _button(page, "Next"), page.get_by_label("Gemini API key")
    expect(test).to_be_disabled()
    expect(onward).to_be_disabled()
    app.stubs["paste_key"] = {"ok": False, "error": "There is no key to paste. Copy it first"}
    _button(page, "Paste").click()
    expect(page.get_by_role("status")).to_have_text("There is no key to paste. Copy it first")
    app.stubs["paste_key"] = {"ok": True, "key": FAKE_KEY}
    _button(page, "Paste").click()
    expect(field).to_have_value(FAKE_KEY)
    expect(field).to_have_attribute("type", "password")
    _button(page, "Show the key").click()
    expect(field).to_have_attribute("type", "text")
    app.screenshot("1-first-start")
    page.wait_for_timeout(300)
    assert app.called("save_key") == []  # nothing leaves this PC before the user says so
    expect(onward).to_be_disabled()
    test.click()
    expect(page.get_by_text("It works.")).to_be_visible()
    assert app.called("save_key") == [[FAKE_KEY]]
    expect(field).to_have_value("")  # nothing of it stays on the page
    page.wait_for_timeout(1_300)
    assert page.evaluate("S.page") == "key"  # and it does not go on by itself
    onward.click()
    expect(page.get_by_role("heading", name="How should it look?")).to_be_visible()
    _button(page, "Back").click()
    expect(page.get_by_text("A key is saved")).to_be_visible()
    onward.click()
    page.keyboard.press("Escape")  # the same as Back
    expect(page.get_by_role("heading", name="Should the bots read the news?")).to_be_visible()
    onward.click()
    looks = [page.get_by_role("button", name=name) for name in ("Light", "Dark", "Auto")]
    expect(looks[2]).to_have_attribute("aria-pressed", "true")
    assert page.get_by_role("slider").count() == 0
    app.screenshot("2-first-look")
    looks[1].click()
    expect(looks[1]).to_have_attribute("aria-pressed", "true")
    _button(page, "Start trading").click()
    expect(page.get_by_text("Connecting to live prices")).to_be_visible()

    config = app.disk_config()
    assert config["gemini_api_key"].startswith(DPAPI_PREFIX) and FAKE_KEY not in json.dumps(config)
    assert config["has_completed_onboarding"] is True
    page.wait_for_timeout(500)
    assert app.disk_config()["look"]["sky"] == "dark"


BRIGHTNESS_JS = """() => {
  const c = new OffscreenCanvas(32, 18).getContext('2d'); c.drawImage(document.getElementById('sky'), 0, 0, 32, 18);
  return c.getImageData(0, 0, 32, 18).data.reduce((sum, v, i) => i % 4 < 3 ? sum + v : sum, 0) / (32 * 18 * 3);
}"""


def test_the_background_of_the_first_start_fades_over_at_once(app):
    """Another background shows behind the choice while it is made, step by step, and the next step comes in from the side."""
    app.page.emulate_media(reduced_motion="no-preference")
    page = app.open(arena=False)
    page.wait_for_timeout(700)
    _button(page, "Go on without a key").click()
    page.wait_for_timeout(200)
    assert page.locator(".steps .turn:not(.bye) > :last-child").evaluate("(el) => el.getBoundingClientRect().left - el.parentElement.getBoundingClientRect().left") > 1  # on its way
    page.wait_for_timeout(1_900)
    _button(page, "Light For a lit room").click()
    page.wait_for_timeout(700)
    day = page.evaluate(f"() => {{ picture.refresh(); picture.step(performance.now() + 1e6); return ({BRIGHTNESS_JS})(); }}")
    seen = page.evaluate(f"""async () => {{ const seen = [], bright = {BRIGHTNESS_JS}, was = picture.step; picture.step = (now) => {{ picture.refresh(); const busy = was(now); seen.push(bright()); return busy; }};
      [...document.querySelectorAll('.skies button')][1].click(); await new Promise((done) => setTimeout(done, 700)); picture.step = was; return seen; }}""")
    assert seen[-1] < day - 8 and len({round(v) for v in seen}) > 5 and max(a - b for a, b in zip(seen, seen[1:])) < (day - seen[-1]) * 0.6


def test_first_start_shows_why_a_key_was_not_saved(app, monkeypatch):
    import src.intelligence.config_manager as config_module

    def fail(_):
        raise config_module.KeyProtectionError("simulated")

    monkeypatch.setattr(config_module, "_dpapi_protect", fail)
    page = app.open(arena=False)
    page.get_by_label("Gemini API key").fill(FAKE_KEY)
    _button(page, "Test").click()
    expect(page.get_by_role("status")).to_contain_text("encrypt")
    expect(_button(page, "Test")).to_be_enabled()  # can be tried again
    assert app.dash.config_manager.get_gemini_api_key() == ""


def test_a_wrong_key_is_not_saved(app, monkeypatch):
    monkeypatch.setattr(app.dash.engine.llm_client, "check", lambda key: (False, "Google does not accept this key"))
    page = app.open(arena=False)
    page.get_by_label("Gemini API key").fill("wrong")
    page.keyboard.press("Enter")
    expect(page.get_by_role("status")).to_have_text("Google does not accept this key")
    expect(_button(page, "Next")).to_be_disabled()
    assert app.dash.config_manager.get_gemini_api_key() == ""


def test_first_start_works_without_a_key(app):
    page = app.open(arena=False)
    _button(page, "Go on without a key").click()
    expect(page.get_by_role("heading", name="How should it look?")).to_be_visible()
    config = app.disk_config()
    assert config["has_completed_onboarding"] is True and "gemini_api_key" not in config


# --- Arena ----------------------------------------------------------------------

# How many colours a line through the middle of the picture has: a flat one has very few
COLORS_IN_THE_MIDDLE_JS = """() => {
  picture.refresh(); picture.step(performance.now());
  const sky = document.getElementById('sky'), c = document.createElement('canvas').getContext('2d');
  c.canvas.width = sky.width; c.drawImage(sky, 0, sky.height / 2, sky.width, 1, 0, 0, sky.width, 1);
  const d = c.getImageData(0, 0, sky.width, 1).data;
  return new Set(Array.from({ length: sky.width }, (_, i) => d[i * 4] + ',' + d[i * 4 + 1])).size;
}"""

def test_arena_shows_six_seats_and_the_price(app):
    _start_with_market_data(app)
    page = app.open()
    app.screenshot("2-arena")
    for name in ("Aggressive", "Trailing Guard", "ORB Breakout", "Conservative", "Session Mean", "Your seat"):
        expect(page.get_by_role("article", name=name)).to_contain_text("$" if name == "Your seat" else name)
    assert page.get_by_role("article").count() == 6
    expect(page.locator("header .price [role=img]")).to_have_attribute("aria-label", "3,055.00")  # the digits are wheels
    assert page.evaluate("[...document.fonts].map((f) => f.family + ' ' + f.status)") in (["Instrument Sans loaded"], ['"Instrument Sans" loaded'])
    assert app.dash.engine.live_orders_enabled  # trading starts once the arena is on screen
    assert page.evaluate(COLORS_IN_THE_MIDDLE_JS) > 40  # the chart is painted


def test_numbers_follow_the_price(app):
    _start_with_market_data(app)
    page = app.open()
    app.tick(3061.25)
    expect(page.locator("header .price [role=img]")).to_have_attribute("aria-label", "3,061.25", timeout=5_000)


def test_without_a_connection_the_page_says_so_and_recovers(app):
    _start_with_market_data(app)
    page = app.open()
    app.dash.engine.market_online = False
    app.dash.engine.publish()
    question = page.get_by_role("alertdialog", name="The connection is gone")
    expect(question).to_be_visible(timeout=10_000)
    assert page.evaluate("document.querySelector('.shell').inert") is True
    _button(question, "Close TradeBot0").click()
    expect(page.locator(".state")).to_contain_text("No connection")  # also behind another question
    page.keyboard.press("Escape")
    expect(question).to_be_visible(timeout=3_000)
    app.dash.engine.market_online = True
    app.dash.engine.publish()
    expect(question).to_have_count(0, timeout=5_000)
    expect(page.locator(".state")).to_contain_text("Live")


def test_without_any_price_yet_the_words_do_not_overlap(app):
    """Started without a connection: what was saved is shown, and the place of the price says that there is none."""
    _start_with_market_data(app)
    app.dash.engine.quote, app.dash.engine.market_online = None, False
    app.dash.engine.publish()
    page = app.page
    page.goto(APP_URL)
    page.wait_for_function("S.page === 'start' && !!D")
    page.evaluate("S.page = 'arena'; draw()")
    for width, height in ((960, 640), (1366, 688), (1660, 900), (2048, 1070)):
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(120)
        state, words = page.evaluate("""() => ['.state', '.price'].map((s) => { const r = document.createRange(); r.selectNodeContents(document.querySelector(s)); const b = r.getBoundingClientRect(); return [b.top, b.bottom, document.querySelector(s).getBoundingClientRect().height]; })""")
        size = page.evaluate("parseFloat(getComputedStyle(document.querySelector('.price')).fontSize)")
        middle = (words[0] + words[1]) / 2
        assert middle - size * 0.4 >= state[1] - 2 and words[2] >= size * 0.9, (width, state, words)
    expect(page.locator(".price")).to_have_text("No price yet")


def test_closing_the_window_asks_first(app):
    _start_with_market_data(app)
    app.stubs.update(shutdown={"status": "shutting_down"}, cancel_shutdown_prompt={"status": "cancelled"})
    page = app.open()
    page.evaluate("window.promptShutdownSave()")  # what Python calls when the window is closed
    _button(page, "Keep running").click()
    assert app.called("cancel_shutdown_prompt") == [[]] and app.called("shutdown") == []
    page.keyboard.press("Escape")
    _button(page, "Save and exit").click()
    _button(page, "Close without saving").click()
    assert app.called("shutdown") == [[False]] and app.called("save_look") == []
    app.stubs["shutdown"] = {"status": "shutting_down"}
    page = app.open()
    _button(page, "All orders").click()
    _button(page, "Save and exit").click()
    _button(page, "Save and close").click()
    page.wait_for_timeout(200)
    assert app.called("shutdown") == [[False], [True]]
    assert app.disk_config()["look"]["fit_orders"] is True  # chosen in the very last moment


# --- Trading by hand ------------------------------------------------------------

def _order(page, name: str = "New order"):
    """The order next to the chart, opened from the card of the user unless it is there already."""
    order = page.get_by_role("region", name=name)
    if not order.count():
        page.get_by_role("article", name="Your seat").get_by_role("button", name="Long").click()
    return order


def _type(order, label: str, value: str) -> None:
    field = order.get_by_label(label, exact=True)
    field.fill(value)
    field.press("Enter")


def test_a_whole_trade_by_hand(app):
    _start_with_market_data(app)
    page = app.open()
    seat, you = page.get_by_role("article", name="Your seat"), app.dash.engine.you
    order = _order(page)
    _type(order, "Size in ETH", "8")
    _button(order, "3x").click()
    _button(order.get_by_role("group", name="Stop loss"), "1%").click()
    app.screenshot("3-order")
    order.get_by_role("button", name="Long").click()
    expect(seat).to_contain_text("Long 8 ETH")
    expect(order).to_have_count(0)
    assert (you.portfolio.position_qty, you.genome.leverage) == (Decimal("8.0000"), Decimal("3"))
    # Stop and target lie as far from the price as was chosen: 1% below and 1% above 3,056, in steps of 0.50
    broker = app.dash.engine.broker
    assert (broker.active_stops["you"].price, broker.active_targets["you"].price) == (Decimal("3025.50"), Decimal("3086.50"))

    _button(seat, "Change").click()
    position = page.get_by_role("region", name="Your position")
    position.get_by_role("switch", name="Take profit").click()
    _type(position, "Stop loss price", "3040")
    _button(position, "Save stop and target").click()
    expect(position).to_have_count(0)
    assert "you" not in broker.active_targets and broker.active_stops["you"].price == Decimal("3040.00")

    _button(seat, "Change").click()
    _button(position, "25%").click()
    position.get_by_role("button", name="Close 25%").click()
    expect(position).to_contain_text("Long 6 ETH")  # the rest stays, and so does the order
    _button(position, "Return").click()
    _button(seat, "Close").click()
    expect(seat).to_contain_text("No position")
    assert you.portfolio.position_qty == 0
    expect(page.get_by_label("Trades", exact=True)).to_contain_text("You closed it")


def test_the_price_stands_between_short_and_long(app):
    """The size and the price can be typed; nothing has a plus or a minus next to it."""
    _start_with_market_data(app)
    page = app.open()
    order = _order(page)
    trade = order.get_by_role("group", name="Trade")
    short, price, long = trade.get_by_role("button", name="Short"), trade.get_by_label("Price", exact=True), trade.get_by_role("button", name="Long")
    left, middle, right = (it.bounding_box() for it in (short, price, long))
    assert left["x"] + left["width"] <= middle["x"] and middle["x"] + middle["width"] <= right["x"]
    assert trade.get_by_role("button").count() == 2
    assert page.evaluate("[...document.querySelectorAll('.order button')].filter((b) => /^[+\u2212-]$/.test(b.textContent.trim())).length") == 0
    expect(price).to_have_value("3,055.00")
    app.tick(3061.25)  # it follows the market until the user types one
    expect(price).to_have_value("3,061.25", timeout=5_000)
    _type(order, "Price", "3050")
    expect(_button(order, "Limit")).to_have_attribute("aria-pressed", "true")
    app.tick(3062)
    expect(page.locator("header .price [role=img]")).to_have_attribute("aria-label", "3,062.00", timeout=5_000)
    expect(price).to_have_value("3,050.00")
    expect(order.get_by_role("status")).to_have_text("Long waits until the price falls to 3,050.00, short fills right away")
    _button(order, "Market").click()
    expect(price).to_have_value("3,062.00")


def test_a_limit_order_waits_on_the_chart_and_fills(app):
    _start_with_market_data(app)
    page = app.open()
    seat = page.get_by_role("article", name="Your seat")
    order = _order(page)
    _type(order, "Price", "3070")
    page.get_by_role("button", name="Limit 3,070.00, arrow keys move it").press("ArrowUp")
    page.get_by_role("button", name="Limit 3,070.50, arrow keys move it").wait_for()
    order.get_by_role("button", name="Short").click()
    expect(seat).to_contain_text("Fills when the price rises to 3,070.50")
    app.tick(3071)
    expect(seat).to_contain_text("Short 8.", timeout=5_000)
    assert app.dash.engine.you.portfolio.avg_entry_price == Decimal("3070.50")


def test_a_limit_that_is_reached_already_trades_at_the_price_now(app):
    """A long limit far above the price is a purchase at once, and its stop belongs to the price that was paid."""
    _start_with_market_data(app)
    page = app.open()
    order = _order(page)
    _type(order, "Price", "3200")
    order.get_by_role("button", name="Long").click()
    expect(page.get_by_role("article", name="Your seat")).to_contain_text("Long 8.")
    broker = app.dash.engine.broker
    assert broker.active_stops["you"].price == Decimal("3040.50") and app.dash.engine.you.portfolio.avg_entry_price < 3060


def test_impossible_orders_cannot_be_sent(app):
    _start_with_market_data(app)
    page = app.open()
    order = _order(page)
    _type(order, "Size in ETH", "40")
    expect(order.get_by_role("status")).to_have_text("One position can hold 70% of your equity at most")
    for name in ("Short", "Long"):
        expect(order.get_by_role("group", name="Trade").get_by_role("button", name=name)).to_be_disabled()
    _button(order, "70%").click()
    long = order.get_by_role("group", name="Trade").get_by_role("button", name="Long")
    expect(long).to_be_enabled()
    # What only Python knows is said in the same place.
    app.stubs["place_order"] = {"ok": False, "error": "There is no live price right now"}
    long.click()
    expect(order.get_by_role("status")).to_have_text("There is no live price right now")


def test_the_scale_of_the_chart_can_be_changed_next_to_an_order(app):
    """Asked for by the user: the candles have to be as easy to change there as in the arena."""
    _start_with_market_data(app)
    minute = int(time.time() // 60) * 60  # a quiet market: the stop is much further away than the price moves
    app.dash.engine.book.load_minutes([{"t": float(minute - (119 - i) * 60), "o": 3055.0, "h": 3056.5, "l": 3053.5, "c": 3055.0 + i % 3 / 2} for i in range(120)])
    app.tick(3055)
    page = app.open()
    order = _order(page)
    _button(order.get_by_role("group", name="Stop loss"), "2%").click()
    span = "chart.priceAt(400) - chart.priceAt(600)"  # how many dollars 200 pixels stand for
    scale, length = page.get_by_role("group", name="Price scale"), page.get_by_role("group", name="Candle length")
    expect(_button(scale, "This order")).to_have_attribute("aria-pressed", "true")  # its stop and target are in view
    wide = page.evaluate(span)
    _button(scale, "Focus").click()
    page.wait_for_timeout(150)
    assert page.evaluate(span) < wide * 0.7  # now the candles fill the height
    page.get_by_role("button", name="Stop 2,9", exact=False).wait_for()  # the stop waits at the edge, and can still be moved
    _button(length, "15 min").click()
    page.wait_for_timeout(150)
    assert page.evaluate("[S.scene, S.look.candle_minutes, S.look.fit_ticket, S.look.fit_orders]") == ["order", 15, False, False]
    page.keyboard.press("f")
    expect(_button(scale, "This order")).to_have_attribute("aria-pressed", "true")
    page.wait_for_timeout(500)
    assert {**app.disk_config()["look"], "sky": ""} == {**app.disk_config()["look"], "sky": "", "candle_minutes": 15, "fit_ticket": True, "fit_orders": False}
    _button(order, "Return").click()
    expect(_button(scale, "Focus")).to_have_attribute("aria-pressed", "true")  # the arena keeps a choice of its own
    expect(_button(scale, "All orders")).to_be_visible()


def test_the_controls_of_the_chart_glide_along_with_it(app):
    """They stand below the chart, and at the foot of the window next to an order. They never leave on the way."""
    app.page.emulate_media(reduced_motion="no-preference")
    _start_with_market_data(app)
    page = app.open()
    page.wait_for_timeout(1_200)
    home = page.locator(".controls").bounding_box()
    page.evaluate(WAYS_JS)
    order = _order(page)
    page.wait_for_timeout(1_500)
    down = [step["bar"] for step in page.evaluate("window.__ways")]
    assert _one_way([box[1] for box in down], 1) and len({box[0] for box in down}) == 1 and down[-1][1] + down[-1][3] == 1082 - 16
    page.evaluate("window.__ways = []")
    _button(order, "Return").click()
    page.wait_for_timeout(1_900)
    up = [step["bar"] for step in page.evaluate("window.__ways")]
    assert _one_way([box[1] for box in up], -1) and abs(up[-1][1] - home["y"]) <= 1


# --- Joining the bots -------------------------------------------------------------

JOIN = "Join the trading contest with the bots"


def test_the_card_of_the_user_is_covered_until_the_first_join(app):
    _start_with_market_data(app, joined=False)
    page = app.open()
    seat = page.get_by_role("article", name="Your seat")
    assert seat.get_by_role("button").count() == 1  # nothing but Join can be reached
    expect(seat.get_by_text(JOIN)).to_be_visible()
    body = seat.locator(".body")
    assert body.evaluate("(el) => [el.inert, getComputedStyle(el).filter]") == [True, "blur(7px)"]
    card, pill = seat.bounding_box(), seat.locator(".lock .p").bounding_box()
    assert abs(card["x"] + card["width"] / 2 - pill["x"] - pill["width"] / 2) <= 1  # in the middle
    app.screenshot("2-covered")
    # Another card shows five seats to look into, and T begins with joining too
    page.locator(".seat").first.click()
    expect(page.locator(".picks button")).to_have_count(5)
    page.keyboard.press("Escape")
    page.keyboard.press("t")
    order = page.get_by_role("region", name="Your first trade")
    order.get_by_role("group", name="Trade").get_by_role("button", name="Long").click()
    expect(seat).to_contain_text("Long 8.")
    assert body.evaluate("(el) => [el.inert, getComputedStyle(el).filter]") == [False, "none"]
    # From now on the seat is theirs, ranked or not, and also when nothing is open any more
    seat.get_by_role("checkbox", name="In the ranking").click()
    _button(seat, "Close").click()
    expect(seat).to_contain_text("No position")
    expect(seat.get_by_role("checkbox", name="In the ranking")).to_have_text("No rank")
    expect(seat.get_by_role("button", name=JOIN)).to_have_count(0)


def test_the_first_trade_takes_the_user_into_the_ranking(app):
    _start_with_market_data(app, joined=False)
    page = app.open()
    seat, place = page.get_by_role("article", name="Your seat"), page.get_by_role("region", name="Your place")
    _button(page, "Standings").click()
    expect(page.locator(".standings tbody tr")).to_have_count(5)  # nobody competes without asking for it
    expect(place).to_have_count(0)
    expect(seat.locator(".nth")).to_have_text("No rank")

    # Return leaves everything as it was
    _button(seat, JOIN).click()
    first = page.get_by_role("region", name="Your first trade")
    _button(first, "Return").click()
    expect(first).to_have_count(0)
    expect(_button(seat, JOIN)).to_be_visible()
    expect(place).to_have_count(0)

    _button(seat, JOIN).click()
    first.get_by_role("group", name="Trade").get_by_role("button", name="Short").click()
    expect(place).to_contain_text("of 6")
    expect(seat).to_contain_text("Short 8.")
    expect(page.locator(".standings tbody tr")).to_have_count(6)
    page.wait_for_timeout(500)
    assert app.disk_config()["look"]["compete"] is True
    page = app.open()  # also after a restart
    expect(place).to_contain_text("of 6")

    # The tick decides about the place and about nothing else: it never turns into a button to join, and what is held stays
    tick, held = seat.get_by_role("checkbox", name="In the ranking"), seat.locator(".held").inner_text()
    expect(tick).to_be_checked()
    for ranked in (False, True):
        tick.click()
        expect(place).to_have_count(int(ranked))
        expect(tick).to_have_text("6th" if ranked else "No rank")
        expect(page.locator(".toast")).to_contain_text("You are in the ranking" if ranked else "You left the ranking")
        assert page.locator(".order, .plate, .lock").count() == 0 and seat.locator(".held").inner_text().split()[:2] == held.split()[:2]
        page.wait_for_timeout(2_700)  # one message after the other


WAYS_JS = """() => {
  window.__ways = []; const was = picture.step;
  picture.step = (now) => {
    const busy = was(now), at = (s) => { const el = document.querySelector(s); if (!el) return null; const r = el.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map(Math.round); };
    window.__ways.push({ at: now, scene: S.scene, right: Math.round(chart.price[0]), head: at('.head > .v'), bar: at('.controls'), order: at('.order'), seat: at('.seat.you'), bot: at('.seat'), rail: at('.rail'), market: at('.market'), bead: at('.mark[aria-label^="You"]'), tag: at('.nowat') });
    return busy;
  };
}"""


def _one_way(values: list, sign: int) -> bool:
    """Moves only that way, and glides instead of jumping."""
    moved = [v * sign for v in values]
    return moved == sorted(moved) and len(set(moved)) > 8


def test_the_way_through_the_battle(app):
    """Join: everything leaves, the panes clash, the chart comes from the left and the order from the right.
    After the trade the chart goes home first, and then all parts follow. Nothing keeps moving afterwards."""
    app.page.emulate_media(reduced_motion="no-preference")
    _start_with_market_data(app, joined=False)
    page = app.open()
    page.wait_for_timeout(1_200)
    before, home = page.evaluate(PLACES_JS), page.evaluate("chart.price[0]")
    page.evaluate(WAYS_JS)
    _button(page.get_by_role("article", name="Your seat"), JOIN).click()
    battle = page.get_by_role("status").filter(has_text="Your move")
    expect(battle).to_be_visible(timeout=3_000)
    page.wait_for_function("S.scene === 'clash'")
    app.screenshot("6-joining")
    assert page.evaluate("chart.price[0]") < 0  # the candles are gone too
    out = _out_of_the_window(page.evaluate(PLACES_JS), 2048, 1082)
    assert "" not in out.values(), out
    order = page.get_by_role("region", name="Your first trade")
    expect(order).to_be_visible(timeout=5_000)
    page.wait_for_timeout(1_300)
    app.screenshot("7-first-trade")
    came = [step for step in page.evaluate("window.__ways") if step["scene"] == "order"]
    assert _one_way([step["right"] for step in came], 1) and _one_way([step["order"][0] for step in came], -1)
    halves = [next(i for i, step in enumerate(came) if abs(get(step) - get(came[-1])) < abs(get(came[0]) - get(came[-1])) / 2) for get in (lambda s: s["right"], lambda s: s["order"][0])]
    assert abs(halves[0] - halves[1]) <= 3  # both at the same time

    page.evaluate("window.__ways = []")
    order.get_by_role("group", name="Trade").get_by_role("button", name="Long").click()
    expect(page.get_by_text("You\u2019re in")).to_be_visible(timeout=3_000)
    page.wait_for_function("S.scene === ''", timeout=9_000)
    page.wait_for_timeout(1_500)
    ways = page.evaluate("window.__ways")
    flight = [step["bead"][0] for step in ways if step["scene"] == "sent" and step["bead"]]
    assert flight[0] > flight[-1] + 200 and min(flight) < flight[-1] - 200  # off the button, and along the candles to the newest one
    lobby = [step for step in ways if step["scene"] in ("home", "")]
    first_part = next(step for step in lobby if step["bot"][1] < 1082)
    assert abs(first_part["right"] - home) <= abs(lobby[0]["right"] - home) * 0.35  # the chart first
    assert page.evaluate(PLACES_JS) == before and page.evaluate("chart.price[0]") == home
    expect(page.get_by_role("region", name="Your place")).to_contain_text("of 6")
    page.evaluate("window.__ways = []")
    page.wait_for_timeout(1_500)
    assert len(page.evaluate("window.__ways")) < 70  # only the seconds of the clock


def test_return_shrinks_the_order_back_into_the_card(app):
    app.page.emulate_media(reduced_motion="no-preference")
    _start_with_market_data(app)
    page = app.open()
    page.wait_for_timeout(1_200)
    before = page.evaluate(PLACES_JS)
    order = _order(page)
    expect(order).to_be_visible()
    page.wait_for_timeout(1_300)
    panel = order.bounding_box()
    page.evaluate(WAYS_JS)
    _button(order, "Return").click()
    page.wait_for_function("S.scene === ''")
    page.wait_for_timeout(1_200)
    ways = [step for step in page.evaluate("window.__ways") if step["scene"] != "order"]  # from the click on
    card = [step["seat"] for step in ways]
    start, end = card[0], card[-1]
    assert abs(start[0] - panel["x"]) <= 6 and abs(start[2] - panel["width"]) <= 6 and abs(start[3] - panel["height"]) <= 12  # it begins as the order
    assert _one_way([box[3] for box in card], -1) and _one_way([box[1] for box in card], 1)
    shrunk = next(i for i, box in enumerate(card) if abs(box[3] - end[3]) < 20)
    assert all(step["bot"][1] >= 1082 for step in ways[:shrunk // 2])  # the others follow
    tag = [(step["at"], step["tag"][1]) for step in ways]
    assert abs(tag[-1][1] - tag[0][1]) > 40
    assert all(abs(b - a) <= 1.2 * (then - now) + 6 for (now, a), (then, b) in zip(tag, tag[1:]))  # the price rides on the chart, it never jumps
    assert page.evaluate(PLACES_JS) == before


def test_the_clash_is_shown_once_until_the_app_is_closed(app):
    app.page.emulate_media(reduced_motion="no-preference")
    _start_with_market_data(app, joined=False)
    page = app.open()
    join, order = page.get_by_role("article", name="Your seat").get_by_role("button", name=JOIN), page.get_by_role("region", name="Your first trade")
    page.evaluate("() => { window.__plates = 0; new MutationObserver(() => { window.__plates = Math.max(window.__plates, document.querySelectorAll('.plate').length); }).observe(document.getElementById('app'), { childList: true, subtree: true }); }")
    for time_, plates in ((1, 2), (2, 0)):
        page.evaluate("window.__plates = 0")
        join.click()
        expect(order).to_be_visible(timeout=6_000 if time_ == 1 else 1_500)
        assert page.evaluate("window.__plates") == plates
        page.wait_for_timeout(1_300)
        assert page.evaluate("chart.price[0]") > 1000  # the chart is back too
        _button(order, "Return").click()
        page.wait_for_function("S.scene === ''")
        page.wait_for_timeout(900)
    page = app.open()  # a new start shows it again
    page.wait_for_timeout(500)
    join.click()
    page.wait_for_function("S.scene === 'clash'", timeout=3_000)


def test_joining_again_is_the_way_of_return_backwards(app):
    """Reported by the user: after Return, everything was thrown out of the window once more, the price and the chart too."""
    app.page.emulate_media(reduced_motion="no-preference")
    _start_with_market_data(app, joined=False)
    page = app.open()
    page.wait_for_timeout(1_200)
    join, order = page.get_by_role("article", name="Your seat").get_by_role("button", name=JOIN), page.get_by_role("region", name="Your first trade")
    join.click()
    page.wait_for_timeout(600)
    page.keyboard.press("x")
    expect(order).to_be_visible()
    page.evaluate(WAYS_JS)
    ways = []
    for act in (_button(order, "Return"), join):
        page.wait_for_timeout(1_400)
        page.evaluate("window.__ways = []")
        act.click()
        page.wait_for_timeout(1_600)
        ways.append([step for step in page.evaluate("window.__ways") if step["scene"] != "" or act is not join])
    back, again = ways
    assert all(step["head"] == again[0]["head"] for step in again)  # the price stays where it is
    rights = [step["right"] for step in again]
    assert _one_way(rights, 1 if rights[-1] > rights[0] else -1) and abs(rights[-1] - back[0]["right"]) <= 1 and abs(rights[0] - back[-1]["right"]) <= 3  # the chart takes the short way, from where it had come back to
    card, panel = back[-1]["seat"], back[0]["order"]
    first, last = again[0]["order"], again[-1]["order"]
    assert all(abs(a - b) <= 60 for a, b in zip(first, card)) and all(abs(a - b) <= 1 for a, b in zip(last, panel)), (first, card, last, panel)  # the card is what grows into the order
    assert again[-1]["bot"][1] >= 1082 and again[-1]["market"][0] >= 2048 and again[-1]["rail"][0] <= -76  # and only the others leave


@pytest.mark.parametrize("key", ["Escape", "x"])
def test_the_battle_can_be_skipped(app, key):
    app.page.emulate_media(reduced_motion="no-preference")
    _start_with_market_data(app, joined=False)
    page = app.open()
    _button(page.get_by_role("article", name="Your seat"), JOIN).dblclick()
    page.wait_for_timeout(700)
    assert page.evaluate("S.scene") == "rush"  # a double click skips nothing
    page.keyboard.press(key)
    expect(page.get_by_role("region", name="Your first trade")).to_be_visible(timeout=600)
    page.wait_for_timeout(600)
    page.keyboard.press("Escape")
    page.wait_for_function("S.scene === ''", timeout=2_000)
    expect(page.get_by_role("article", name="Your seat").get_by_role("button", name=JOIN)).to_be_visible()


def test_bots_and_waiting_orders_fly_from_their_cards(app):
    """Every trade is seen on its way, and a closed position sends its money back."""
    app.page.emulate_media(reduced_motion="no-preference")
    _start_with_market_data(app)
    app.dash.engine.live_orders_enabled = True
    page = app.open()
    page.wait_for_timeout(1_200)
    page.evaluate("() => { window.__flown = []; const was = flights.set.bind(flights); flights.set = (id, f) => { window.__flown.push([id, !!f.out, f.drops.length]); return was(id, f); }; }")
    assert app.dash._bridge.place_order({"side": 1, "qty": 10, "leverage": 1})["ok"]
    bead = page.locator('.mark[aria-label^="You"]')
    expect(bead).to_be_visible(timeout=3_000)
    page.wait_for_function("flights.size === 0", timeout=6_000)
    _button(page.get_by_role("article", name="Your seat"), "Close").click()
    page.wait_for_function("window.__flown.length === 2")
    page.wait_for_function("flights.size === 0", timeout=6_000)
    assert page.evaluate("window.__flown") == [["you", False, 31], ["you", True, 31]]  # a drop for each $1,000 of 10 ETH
    expect(bead).to_have_count(0)


@pytest.mark.parametrize("width, height, language", [
    (960, 640, "en"), (1100, 700, "en"), (1280, 649, "en"), (1366, 697, "en"), (1536, 793, "en"), (1660, 900, "en"), (1920, 1009, "en"), (2048, 1082, "en"), (2560, 1369, "en"),
    (960, 640, "zh-Hant"), (1280, 649, "zh-Hans"), (1536, 793, "zh-Hant"), (1920, 1009, "zh-Hant"),
])
def test_the_order_fits_next_to_the_chart(app, width, height, language):
    """With the controls of the chart, which stand at the foot of the window then."""
    _start_with_market_data(app, language=language)
    page = app.open()
    page.set_viewport_size({"width": width, "height": height})
    page.locator(".seat.you .bu").click()
    order, found = page.locator(".order"), {}
    expect(order).to_be_visible()

    def look(state: str) -> None:
        page.wait_for_timeout(150)
        problems = page.evaluate("""() => {
          const box = (el) => el.getBoundingClientRect(), order = document.querySelector('.order'), o = box(order), problems = [], rows = order.querySelector('.rows');
          if (o.left < 0 || o.top < 0 || o.right > innerWidth || o.bottom > innerHeight) problems.push('outside the window');
          if (rows.scrollHeight > rows.clientHeight + 1) problems.push('has to be scrolled');
          for (const el of order.querySelectorAll('button, .nf, .h3, .s, .h1')) { const r = box(el); if (r.left < o.left || r.right > o.right + 0.5 || r.bottom > o.bottom + 0.5 || el.scrollWidth > el.clientWidth + 1 && el.clientWidth) problems.push('no room for ' + el.textContent); }
          for (const el of document.querySelectorAll('.nowat, .hd, .head > div:first-child > *, .controls, .ohlc')) if (box(el).width && box(el).right > o.left - 8) problems.push((el.textContent || el.className) + ' reaches the order');
          const bar = box(document.querySelector('.controls')); if (bar.left < 0 || bar.bottom > innerHeight - 8 || bar.top < innerHeight - 90) problems.push('the controls are not at the foot: ' + [bar.left, bar.top, bar.bottom]);
          for (const b of document.querySelectorAll('.controls button')) { const r = box(b); if (!b.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)) || b.scrollWidth > b.clientWidth + 1) problems.push('cannot be reached: ' + b.textContent); }
          return problems;
        }""")
        if problems:
            found[state] = problems

    look("long")
    _type(order, app.words("Price"), "3050")
    look("limit")
    _type(order, app.words("Size in ETH"), "7.1234")
    look("typed")
    order.locator(".bid .short").click()
    _button(page.locator(".seat.you"), app.words("Change")).click()
    expect(page.get_by_role("region", name=app.words("Your position"))).to_be_visible()
    look("held")
    assert found == {}


# --- The chart alone ------------------------------------------------------------------

PLACES_JS = """() => {
  const all = {}; const put = (name, el) => { const r = el.getBoundingClientRect(); all[name] = [r.left, r.top, r.right, r.bottom].map(Math.round); };
  for (const name of ['rail', 'tools', 'evo', 'market', 'log', 'controls', 'price']) put(name, document.querySelector('.' + name));
  document.querySelectorAll('.seat').forEach((el, i) => put('seat ' + i, el));
  return all;
}"""


def _out_of_the_window(places: dict, width: int, height: int) -> dict[str, str]:
    """Over which side each part has left; "" while any of it can be seen."""
    return {name: "left" if right <= 0 else "right" if left >= width else "down" if top >= height else "" for name, (left, top, right, _) in places.items()}


@pytest.mark.parametrize("width, height", [(1536, 793), (1920, 1009)])
def test_the_eye_leaves_only_the_chart_and_the_price(app, width, height):
    _start_with_market_data(app)
    _open_trades(app)
    page = app.open()
    page.set_viewport_size({"width": width, "height": height})
    page.wait_for_timeout(300)
    page.evaluate(CHART_LABELS_JS)
    before, newest = page.evaluate(PLACES_JS), page.evaluate("chart.price[0]")

    _button(page, "Show only the chart").click()
    page.wait_for_timeout(250)
    out = _out_of_the_window(page.evaluate(PLACES_JS), width, height)
    assert out.pop("price") == ""
    assert {name: way for name, way in out.items() if name in ("rail", "tools")} == {"rail": "left", "tools": "left"}
    assert {out[name] for name in ("evo", "market", "log")} == {"right"}
    assert {way for name, way in out.items() if name.startswith("seat") or name == "controls"} == {"down"}
    expect(page.locator(".mark, .nowat")).to_have_count(0)
    page.evaluate("picture.refresh()")
    page.wait_for_timeout(120)
    assert page.evaluate("window.__words") == []  # no scale, no times, no levels
    assert page.evaluate("chart.price[0]") > newest + 100  # the candles take the room
    app.screenshot("chart-alone")

    # Only the eye can be reached, by keys too
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.ariaLabel || document.activeElement.tagName") in ("Show everything", "BODY")

    _button(page, "Show everything").click()
    page.wait_for_timeout(250)
    assert page.evaluate(PLACES_JS) == before
    expect(page.locator(".mark")).to_have_count(4)
    for key in ("h", "Escape"):
        page.keyboard.press("h")
        page.wait_for_timeout(200)
        assert page.evaluate(PLACES_JS)["market"][0] >= width
        page.keyboard.press(key)
        page.wait_for_timeout(200)
        assert page.evaluate(PLACES_JS) == before


def test_the_eye_and_the_pointer_fade_while_nobody_moves(app):
    _start_with_market_data(app)
    page = app.open()
    _button(page, "Show only the chart").click()
    eye = _button(page, "Show everything")
    look = "(el) => [getComputedStyle(el).opacity, getComputedStyle(document.body).cursor]"
    assert eye.evaluate(look)[0] == "1"
    page.wait_for_timeout(2_900)
    assert eye.evaluate(look) == ["0", "none"]
    page.mouse.move(700, 400)
    page.wait_for_timeout(100)
    assert eye.evaluate(look) == ["1", "default"]
    # News, orders and settings bring everything back
    page.keyboard.press("2")
    expect(page.get_by_role("heading", name="News")).to_be_visible()
    expect(_button(page, "Show only the chart")).to_be_visible()


def test_parts_move_outward_together_with_their_glass(app):
    """The words move with the page, their glass is drawn in the picture: both must be at the same place."""
    app.page.emulate_media(reduced_motion="no-preference")
    _start_with_market_data(app)
    page = app.open()
    page.wait_for_timeout(1_500)
    page.evaluate("""() => {
      window.__ways = []; const was = picture.step;
      picture.step = (now) => { const busy = was(now), at = (s) => { const r = document.querySelector(s).getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top)]; }; window.__ways.push([at('.seat'), at('.market'), at('.rail')]); return busy; };
    }""")
    _button(page, "Show only the chart").click()
    page.wait_for_timeout(1_300)
    ways = page.evaluate("window.__ways")
    seat, market, rail = ([step[i] for step in ways] for i in range(3))
    for path, axis, sign in ((seat, 1, 1), (market, 0, 1), (rail, 0, -1)):
        moved = [at[axis] * sign for at in path]
        assert moved == sorted(moved) and moved[-1] - moved[0] > 100  # one way only, and all the way
        assert len({at[1 - axis] for at in path}) == 1  # straight
        assert len(set(moved)) > 8  # it glides, it does not jump


# --- Cards --------------------------------------------------------------------------

def test_a_card_unfolds_wherever_it_is_pressed_and_lights_up_only_for_a_moment(app):
    app.page.emulate_media(reduced_motion="no-preference")
    _start_with_market_data(app)
    page = app.open()
    page.wait_for_timeout(1_200)
    details, lights = page.locator(".dialog.details"), "[...document.querySelectorAll('.pick')].map((el) => +(+getComputedStyle(el).opacity).toFixed(2))"
    assert page.evaluate(lights) == [0] * 6  # no card is lit before anybody pressed one
    for i, (across, down) in enumerate(((0.5, 0.5), (0.08, 0.9), (0.95, 0.12), (0.6, 0.75), (0.3, 0.1))):
        card = page.locator(".seat").nth(i)
        box = card.bounding_box()
        page.mouse.click(box["x"] + box["width"] * across, box["y"] + box["height"] * down)
        page.wait_for_timeout(200)
        lit = page.evaluate(lights)
        assert lit[i] > 0.3 and sum(lit) == lit[i]
        name = card.get_attribute("aria-label")
        expect(page.get_by_role("dialog", name=name)).to_be_visible()
        page.wait_for_timeout(900)
        assert page.evaluate(lights) == [0] * 6
        page.keyboard.press("Escape")
        page.wait_for_timeout(250)
        folding = details.bounding_box()
        assert folding and folding["width"] < 1000  # on its way back into the card
        expect(details).to_have_count(0, timeout=1_500)
    # The buttons on the card of the user keep their own meaning
    page.get_by_role("article", name="Your seat").get_by_role("checkbox", name="In the ranking").click()
    expect(details).to_have_count(0)


# --- Load --------------------------------------------------------------------------
# People run games and AI models next to TradeBot0. A page that keeps the graphics card
# busy stutters itself and slows them down.

def _work(app, act) -> dict[str, int]:
    """What the page does meanwhile: pictures drawn, page layouts, and layers sorted anew."""
    page = app.page
    cdp = page.context.new_cdp_session(page)
    cdp.send("Performance.enable")

    def now() -> dict[str, int]:
        metrics = {m["name"]: m["value"] for m in cdp.send("Performance.getMetrics")["metrics"]}
        return {"pictures": page.evaluate("window.__pictures"), "layouts": int(metrics["LayoutCount"])}

    before = now()
    act()
    return {name: value - before[name] for name, value in now().items()}


@pytest.fixture
def lively(app):
    """The arena with motion switched on, and a count of the pictures drawn."""
    app.page.emulate_media(reduced_motion="no-preference")
    app.page.add_init_script("""window.__pictures = 0; const blit = WebGL2RenderingContext.prototype.blitFramebuffer;
      WebGL2RenderingContext.prototype.blitFramebuffer = function (...a) { window.__pictures++; return blit.apply(this, a); };""")
    _start_with_market_data(app)
    app.open()
    app.page.wait_for_timeout(2_000)
    if not app.page.evaluate("window.__pictures"):
        pytest.skip("No graphics card: the picture is drawn in flat colours")
    return app


def test_nothing_is_drawn_while_nothing_changes(lively):
    work = _work(lively, lambda: lively.page.wait_for_timeout(2_500))
    assert work["pictures"] == 0 and work["layouts"] <= 8, work


def test_a_new_price_costs_little(lively):
    def three_prices():
        for price in (3061.25, 3049.5, 3058.75):
            lively.tick(price)
            lively.page.wait_for_timeout(1_100)

    work = _work(lively, three_prices)
    assert 10 < work["pictures"] <= 3 * 40, work  # the chart glides, in 60 to 80 steps a second
    assert work["layouts"] <= 3 * 5, work  # nothing glides by changing the layout


def test_the_picture_glides_into_the_night(lively):
    """With motion on, the picture ends exactly where the time of day wants it, and then rests."""
    page = lively.page
    water = """() => {
      picture.refresh(); picture.step(performance.now() + 1e6);
      const c = new OffscreenCanvas(64, 36).getContext('2d'); c.drawImage(document.getElementById('sky'), 0, 0, 64, 36);
      return c.getImageData(8, 24, 20, 3).data.reduce((sum, v, i) => i % 4 === 1 ? sum + v : sum, 0) / 60;
    }"""
    green = []
    for sky, dark in (("light", 0), ("dark", 1), ("auto", 0), ("auto", 0.5), ("auto", 1)):
        page.evaluate("([sky, dark]) => { daylight.night = () => dark; look({ sky }); }", [sky, dark])
        page.wait_for_timeout(700)
        green.append(page.evaluate(water))
    light, night, noon, dusk, midnight = green
    assert light > night + 10
    assert abs(noon - light) < 1.5 and abs(midnight - night) < 1.5
    assert night + 4 < dusk < light - 4


def test_digits_and_beads_turn_to_their_new_value(lively):
    lively.tick(3061.25)
    price = lively.page.locator("header .price [role=img]")
    expect(price).to_have_attribute("aria-label", "3,061.25", timeout=5_000)
    lively.page.wait_for_timeout(700)
    # The wheels stand still, each at its digit. A wheel has 0-9 twice, so a digit is a twentieth of it.
    shown = price.evaluate("""(el) => [...el.children].map((b) => b.at === undefined ? b.textContent
      : (new DOMMatrix(getComputedStyle(b).transform).m42 / -b.offsetHeight * 20 % 10).toFixed(2)).join(' ')""")
    assert shown == "3.00 , 0.00 6.00 1.00 . 2.00 5.00"


# --- Window sizes ----------------------------------------------------------------

# What the page has of a full HD screen, which most people use, at 100, 125, 150 and 175% of Windows: without title bar and
# taskbar, and all of it (F11).
FULL_HD = ((1920, 1009), (1920, 1080), (1536, 793), (1536, 864), (1280, 649), (1280, 720), (1097, 546), (1097, 617))
# From the smallest the window allows to a large screen. Between them the layout changes at 1300 and 1660 across, and at 780 and 900 down.
WINDOW_SIZES = (
    (960, 640), (1100, 700), (1299, 800), (1300, 780), (1366, 697), (1366, 768), (1440, 829), (1536, 889), (1600, 829), (1659, 940), (1660, 900),
    (1680, 979), (1707, 889), (1707, 960), (1800, 900), (2048, 1082), (2560, 1009), (2560, 1369),
)
LAYOUT_PROBLEMS_JS = """() => {
  const found = new Set(), box = (el) => el.getBoundingClientRect(), say = (what, ...who) => found.add(what + ': ' + who.join(' | '));
  const meet = (a, b, by = 2) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > by && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > by;
  const sheets = [...document.querySelectorAll('.o')], sheet = (el) => el.closest('.o');
  const seen = (el) => !el.closest('.veiled, .bye, .pick, .scrim') && el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && (sheet(el) || !document.querySelector('.dialog'));
  const name = (el) => (el.matches('.nowat') ? 'the newest price' : el.getAttribute('aria-label') || el.textContent.trim() || el.className).slice(0, 40), under = (r, el) => sheets.some((s) => s !== sheet(el) && !sheet(el) && meet(r, box(s), 0));

  /* Every word on the page and where it is. Digits are wheels: their own size without the room above and below them. */
  const words = [], add = (el, text, rects) => {
    if (!seen(el)) return;
    const views = [el.closest('.title'), el.closest('.sc, .standings, .activity, .rows, .recent')].filter(Boolean).map(box); // what they show of it
    const shown = rects.filter((r) => r.width > 0.6 && views.every((v) => r.bottom > v.top + 2 && r.top < v.bottom - 2) && !under(r, el));
    if (shown.length) words.push({ el, text, rects: shown, pane: el.closest('.g, .o') });
  };
  const walk = document.createTreeWalker(document.getElementById('app'), NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const el = walk.currentNode.parentElement, text = walk.currentNode.data.trim(), range = document.createRange();
    if (!text || el.closest('.od')) continue;
    range.selectNodeContents(walk.currentNode);
    const rects = [...range.getClientRects()];
    add(el, text, rects);
    if (seen(el) && el.matches('.nth, .ck span, .equity, .held *, .money *, .levels *, .facts *, .state *, .place *, .three *, .meter *, .standings *, .ends *, .foot *, .sg *, .topics *, .averages *, .evo *, .nav, .h2, h3') && new Set(rects.filter((r) => r.width > 1).map((r) => Math.round(r.top / 4))).size > 1) say('breaks into lines', text);
    const cut = el.closest('.cut'); if (cut && seen(el) && cut.scrollWidth > cut.clientWidth) say('cut off', cut.textContent);
  }
  document.querySelectorAll('.od').forEach((el) => { const r = box(el), air = r.height * 0.2; add(el, el.getAttribute('aria-label') || el.shown, [new DOMRect(r.left, r.top + air, r.width, r.height - 2 * air)]); });
  words.forEach((a, i) => words.slice(0, i).forEach((b) => { if (sheet(a.el) === sheet(b.el) && a.rects.some((r) => b.rects.some((q) => meet(r, q)))) say('words on words', b.text, a.text); }));

  const panes = [...document.querySelectorAll('.g, .o')].filter((el) => seen(el) && box(el).width);
  panes.forEach((p, i) => {
    const r = box(p);
    if (r.left < 8 || r.top < 8 || r.right > innerWidth - 8 || r.bottom > innerHeight - 8) say('too near to the edge of the window', name(p));
    panes.slice(0, i).forEach((q) => { if (!sheet(p) === !sheet(q) && !p.contains(q) && !q.contains(p) && meet(r, box(q), 0)) say('pane on pane', name(q), name(p)); });
    words.forEach((w) => { if (!sheet(p) === !sheet(w.el) && !p.contains(w.el) && w.rects.some((q) => meet(q, r))) say('words behind a pane', w.text, name(p)); });
  });
  for (const { el, text, rects, pane } of words) if (pane) { const p = box(pane), scroll = el.closest('.sc, .standings, .activity, .rows'); if (rects.some((r) => r.left < p.left + 4 || r.right > p.right - 4 || !scroll && (r.top < p.top + 2 || r.bottom > p.bottom - 2))) say('out of its pane', text, name(pane)); }

  for (const el of document.querySelectorAll('#app :is(button, input, .sg, .tb, .bd, svg)')) {
    if (!seen(el) || !box(el).width || el.matches('.curve') || el.closest('.sc, .rows, .recent')) continue;
    const r = box(el), pane = el.parentElement.closest('.g, .o'), p = pane && box(pane), scroll = el.closest('.standings, .activity');
    if (scroll && r.top > box(scroll).bottom - 2) { say('has to be scrolled to', name(el)); continue; }
    if (p && (r.left < p.left || r.right > p.right + 0.5 || r.top < p.top || r.bottom > p.bottom + 0.5)) say('leaves its pane', name(el), name(pane));
    if (!el.matches('button:not(.mark, .hd, [inert] *)') || el.closest('.sg') || under(r, el)) continue;
    const hit = document.elementFromPoint((r.left + r.right) / 2, (r.top + r.bottom) / 2);
    if (!hit || !(el.contains(hit) || hit.contains(el))) say('cannot be reached', name(el), hit ? name(hit) : 'outside the window');
  }
  const chart = document.querySelector('.chart'); if (chart && box(chart).height < Math.min(200, innerHeight * 0.21)) say('chart only so high', box(chart).height);
  return [...found];
}"""
SETTLED_JS = "() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(done, 30))))"


def _what_does_not_fit(page, sizes, *states: str) -> dict[str, list[str]]:
    """Looks at the page in each window size, and in each of these states: a tab of the side panel, or the page as it is."""
    problems = {}
    for width, height in sizes:
        page.set_viewport_size({"width": width, "height": height})
        for state in states or ("",):
            page.evaluate("(tab) => set({ ...(tab && { tab }), side: !!tab && isNarrow() })", state)
            page.evaluate(SETTLED_JS)
            found = page.evaluate(LAYOUT_PROBLEMS_JS)
            if found:
                problems[f"{width}x{height} {state}"] = found
    return problems


def _listed(problems: dict[str, list[str]]) -> str:
    return "\n".join(f"{where}\n    " + "\n    ".join(found) for where, found in problems.items())


def _at_the_limits(app) -> None:
    """The page hears of the longest numbers and names there can be, whatever the engine has."""
    state = json.loads(json.dumps(app.dash._bridge.get_state_delta(True)))
    for place, seat in enumerate((*state["strategies"], state["you"])):
        seat.update(equity=101234.56 - place * 1111, roi_pct=-12.34, max_dd_pct=14.8, win_rate_pct=100.0, closed_trades=12)
        if seat["side"]:
            seat.update(qty=12.3456, unrealized_pnl=-12345.67)
        seat["intent"] = "Skipped a signal: the hourly trend points the other way"
    you, ahead = state["you"], next(s for s in state["strategies"] if s["id"] == "comp_trail")
    you["equity"], ahead["equity"] = 104812.77, 117158.44
    state["quote"]["change_24h_pct"], state["generation"], state["direction"]["blocked_today"] = -12.34, 128, 24
    state["events"] = [{**story, "headline": "A headline that is long enough for three lines of the narrow panel at the side of the window, and that ends somewhere after them"} for story in state["events"]]
    app.stubs["get_state_delta"] = state


@pytest.mark.parametrize("language", ["en", "zh-Hant"])
def test_the_covered_card_fits_at_every_window_size(app, language):
    _start_with_market_data(app, joined=False, language=language)
    page, problems = app.open(), {}
    for width, height in (*FULL_HD, *WINDOW_SIZES):
        found = _what_does_not_fit(page, [(width, height)]).get(f"{width}x{height} ", []) + page.evaluate("""() => { const card = document.querySelector('.seat.you').getBoundingClientRect(); return [...document.querySelectorAll('.lock > *')].filter((el) => { const r = el.getBoundingClientRect(); return r.top < card.top + 3 || r.bottom > card.bottom - 3 || r.left < card.left + 8 || r.right > card.right - 8; }).map((el) => 'no room for ' + el.textContent); }""")
        if found:
            problems[f"{width}x{height}"] = found
    assert not problems, _listed(problems)


@pytest.mark.parametrize("sizes", [FULL_HD, WINDOW_SIZES[:9], WINDOW_SIZES[9:]], ids=["full HD", "small", "large"])
@pytest.mark.parametrize("price, language", [("3106.60", "en"), ("12345.67", "en"), ("12345.67", "zh-Hant"), ("12345.67", "zh-Hans")])
def test_everything_fits_at_every_window_size(app, price, language, sizes):
    """Somebody competes and holds something, like the bots. Every tab of the side panel is looked at, and it shows all six seats."""
    _start_with_market_data(app, language=language)
    _with_news(app, 3)
    _open_trades(app)
    app.tick(float(price))
    assert app.dash._bridge.place_order({"side": -1, "qty": 3.1234, "leverage": 2, "stop": float(price) * 1.01, "target": float(price) * 0.98})["ok"]
    if price != "3106.60":
        _at_the_limits(app)
    problems = _what_does_not_fit(app.open(), sizes, "trades", "standings", "activity")
    assert not problems, _listed(problems)


@pytest.mark.parametrize("language", ["en", "zh-Hant"])
def test_a_waiting_order_and_idle_bots_fit(app, language):
    _start_with_market_data(app, language=language)
    app.dash.engine.live_orders_enabled = True
    assert app.dash._bridge.place_order({"side": 1, "qty": 3.1234, "leverage": 2, "limit": 3001.25})["ok"]
    for bot in app.dash.engine.bots:
        app.dash.engine.intents[bot.portfolio_id] = "Skipped a signal: the hourly trend points the other way"
    app.dash.engine.publish()
    problems = _what_does_not_fit(app.open(), (*FULL_HD, *WINDOW_SIZES))
    assert not problems, _listed(problems)


@pytest.mark.parametrize("language", ["en", "zh-Hant", "zh-Hans"])
def test_the_news_and_what_opens_over_the_page_fit(app, language):
    """On full HD screens and in the smallest window: the news with its panels, evolution, settings, details and questions."""
    _start_with_market_data(app, language=language)
    _with_news(app, 6, "A headline that needs more than one line, number {}")
    _open_trades(app)
    assert app.dash._bridge.place_order({"side": 1, "qty": 3.1234, "leverage": 2, "stop": 3010, "target": 3110})["ok"]
    page, problems = app.open(), {}
    places = {
        "news": "visit('news')", "news, panels": "set({ view: 'news', open: '', side: isNarrow() })", "news, bots": "set({ reasons: 'bots', gemini: true, side: isNarrow() })", "evolution": "visit('arena'); open('evolution')",
        "another key": "open('settings', { settings: 'ai', changing: true, key: 'x', keySaid: { state: 'bad', text: 'Google cannot be reached. Check your connection' } })",
        **{f"settings, {tab}": f"open('settings', {{ settings: '{tab}' }})" for tab in ("ai", "look", "language", "data")},
        **{f"details of {seat}": f"open('seat', {{ seat: '{seat}' }})" for seat in ("comp_trail", "comp_vwap", "you")},
        **{f"question, {name}": f"open('{name}')" for name in ("exit", "wipe", "offline")}, "commands": "open('find', { find: '' })", "commands, some": "look({ recent: ['fit', 'pause', 'alone', 'reset', 'news', 'evolution'] }); set({ find: 'e' })",
    }
    for place, way in places.items():
        page.evaluate(f"() => {{ {way}; }}")
        page.wait_for_timeout(100)
        for width, height in (*FULL_HD, (960, 640)):
            page.set_viewport_size({"width": width, "height": height})
            page.evaluate(SETTLED_JS)
            found = page.evaluate(LAYOUT_PROBLEMS_JS)
            if height >= 640 and re.search("key|settings|commands", place):  # nothing has to be scrolled there: Windows shows a bar as soon as it does
                found += page.evaluate("[...document.querySelectorAll(':is(.page, .finder) > .sc')].filter((el) => el.scrollHeight > el.clientHeight).map((el) => 'has to be scrolled by ' + (el.scrollHeight - el.clientHeight))")
            if found:
                problems[f"{place}, {width}x{height}"] = found
    assert not problems, _listed(problems)


@pytest.mark.parametrize("width, height", [(960, 640), (1536, 793), (1920, 1009)])
def test_every_dialog_fits_and_is_on_top(app, width, height):
    _start_with_market_data(app)
    page = app.open()
    page.set_viewport_size({"width": width, "height": height})
    def on_top(name: str, below: int = 0) -> None:
        box = page.locator(".dialog").bounding_box()
        assert box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= width and box["y"] + box["height"] <= height, name
        assert page.evaluate("([x, y]) => !!document.elementFromPoint(x, y).closest('.dialog')", [box["x"] + box["width"] / 2, box["y"] + 40]), name
        page.keyboard.press("Escape")
        expect(page.locator(".dialog")).to_have_count(below)
    page.evaluate("say('you', 'A message', 'It would lie on the details, which are as high as the window')")
    expect(page.locator(".toast")).to_be_visible()
    for name, messages in (("Settings", 1), ("Aggressive details", 0)):
        _button(page, name).click()
        expect(page.locator(".toast")).to_have_count(messages)
        on_top(name)
    page.keyboard.press("Control+k")
    on_top("commands")
    page.keyboard.press("r")
    on_top("reset")
    _button(page, "Settings").click()
    _button(page, "Data and legal").click()
    _button(page, "Delete all").click()
    on_top("delete", below=1)
    on_top("and the settings again")


# --- News -------------------------------------------------------------------------

def _with_news(app, count: int, text: str = "Story number {}") -> None:
    """Stories that Gemini has read, a minute apart."""
    engine = app.dash.engine
    news, now = engine.macro_commander, time.time()
    news.stories = [
        Story("<b>CoinDesk</b>", "crypto", text.format(i), now - i * 60, told={"en": (text.format(i), f"Summary. {text.format(i)}")}, sentiment=0.1)
        for i in range(count)
    ]
    news._show()
    engine.llm_client.use(api_key=FAKE_KEY)
    engine.llm_client.online = True
    engine.publish()


def test_hostile_news_stays_text(app, monkeypatch):
    _start_with_market_data(app)
    hostile = 'ETH rallies <img src=x onerror="window.__pwned=1"><script>window.__pwned=1</script>'
    _with_news(app, 1, hostile)
    app.stubs["get_event_article"] = {"ok": True, "article": f"First.\n\n{hostile}"}
    page = app.open()
    _button(page, "News").click()
    page.locator(".story").first.click()
    expect(page.locator(".reader .text")).to_contain_text("<script>window.__pwned=1</script>")
    app.screenshot("4-news")
    assert page.locator(":is(.reader, .stories, .market) :is(img, script, b:not(.od b), i:not(.tb i, .th))").count() == 0
    assert page.evaluate("window.__pwned") is None


def test_news_without_a_key_points_to_settings(app):
    """Running without a key is a normal choice, so it must not look like an error."""
    _start_with_market_data(app)
    _with_news(app, 1)
    app.dash.engine.llm_client.online = False
    app.dash.engine.publish()
    page = app.open()
    _button(page, "News").click()
    page.locator(".story").first.click()
    expect(page.locator(".reader")).to_contain_text("Gemini can write the full article once a key is added.")
    _button(page, "Open settings").click()
    expect(page.get_by_role("dialog", name="Settings").get_by_label("API key")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".reader")).to_contain_text("Gemini can write the full article once a key is added.")


def test_stories_can_be_searched_and_sorted(app):
    _start_with_market_data(app)
    _with_news(app, 5)
    page = app.open()
    _button(page, "News").click()
    expect(page.locator(".story")).to_have_count(5)
    page.get_by_label("Search stories").fill("number 3")
    expect(page.locator(".story")).to_have_count(1)
    clear = _button(page, "Clear the search")
    page.get_by_label("Search stories").fill("nothing like this")
    expect(page.get_by_text("No story matches.")).to_be_visible()
    clear.click()
    expect(page.locator(".story")).to_have_count(5)
    expect(page.get_by_label("Search stories")).to_be_focused()  # to go on typing
    assert page.locator(".stories .search > button").evaluate("(el) => el.inert && getComputedStyle(el).opacity === '0'")
    page.keyboard.type("number 2")
    expect(page.locator(".story")).to_have_count(1)
    page.keyboard.press("Escape")  # does the same first
    expect(page.locator(".story")).to_have_count(5)
    page.keyboard.press("Escape")
    expect(page.locator("section.seats")).to_be_visible()


ARTICLE = "\n\n".join(f"Paragraph {i}. " + "What happened to the price of ether, and why it matters to those who hold some. " * 4 for i in range(1, 7))
OPENING_JS = """() => { window.__open = []; const step = () => { const flow = document.querySelector('.flow'), after = document.querySelector('.after > :last-child'); if (flow) { const f = flow.getBoundingClientRect(); window.__open.push([flow.classList.contains('opening') ? flow.open : 1e6, f.height, after ? Math.round(after.getBoundingClientRect().top - f.top) : null]); } requestAnimationFrame(step); }; requestAnimationFrame(step); }"""


def test_a_finished_article_opens_from_its_top(app):
    """Reported by the user: all words were there at once. Now it opens line by line, from the very first picture on, and what stands below makes way."""
    app.page.emulate_media(reduced_motion="no-preference")
    _start_with_market_data(app)
    _with_news(app, 2)
    app.dash.engine.macro_commander.record_strategy_action("comp_agg", "Opened long 2 ETH at 3,055.00")
    app.dash.engine.publish()
    app.stubs["get_event_article"] = {"ok": True, "article": ARTICLE}
    page = app.open()
    _button(page, "News").click()
    page.wait_for_timeout(600)
    page.evaluate(OPENING_JS)
    page.evaluate("() => { window.__bars = 0; new MutationObserver(() => { window.__bars = Math.max(window.__bars, document.querySelectorAll('.bar').length); }).observe(document.getElementById('app'), { childList: true, subtree: true }); }")
    page.locator(".story").first.click()
    page.wait_for_timeout(1_700)
    seen = page.evaluate("window.__open")
    opened = [step[0] for step in seen]
    assert opened[0] < 60 and opened == sorted(opened) and len(set(opened)) > 20 and opened[-1] == 1e6  # all of it can be read in the end
    beside = [below for at, high, below in seen if at < high]
    assert beside and beside == sorted(beside)  # what the bots did glides down in front of the text
    assert page.evaluate("window.__bars") == 0  # an article that is there at once needs no bar
    expect(page.locator(".flow p")).to_have_count(6)
    expect(page.locator(".column .brief")).to_have_text("Summary. Story number 0")


def test_an_article_can_be_read_while_it_is_written(app):
    """The text comes in pieces. Its last line is held back while it still grows, and the bar has a round end."""
    app.page.emulate_media(reduced_motion="no-preference")
    _start_with_market_data(app)
    _with_news(app, 1)
    page = app.open()
    page.evaluate("""(text) => { const was = call, began = performance.now(), far = () => Math.min(1, (performance.now() - began) / 3500); window.__text = text;
      window.call = async (name, ...a) => name === 'get_event_article' ? (await new Promise((done) => { const wait = setInterval(() => { if (far() === 1) { clearInterval(wait); done(); } }, 50); }), { ok: true, article: text })
        : name === 'get_event_article_progress' ? { ok: true, progress: Math.round(10 + 85 * far()), text: text.slice(0, Math.round(text.length * far())) } : was(name, ...a); }""", ARTICLE)
    page.evaluate(OPENING_JS)
    _button(page, "News").click()
    page.locator(".story").first.click()
    bar = page.locator(".bar i")
    expect(bar).to_be_visible(timeout=2_000)
    assert bar.evaluate("(el) => [getComputedStyle(el).borderTopRightRadius, getComputedStyle(el).borderBottomRightRadius]") == ["8px", "8px"]
    page.wait_for_function("document.querySelectorAll('.flow p').length >= 3", timeout=4_000)
    line = page.evaluate("parseFloat(getComputedStyle(document.querySelector('.flow')).lineHeight)")
    assert page.evaluate("[...document.querySelectorAll('.flow p')].at(-1).textContent.length") < len(ARTICLE.split("\n\n")[2])  # it is still being written
    expect(page.locator(".writing")).to_have_count(0, timeout=5_000)
    page.wait_for_timeout(1_400)
    seen = [step for step in page.evaluate("window.__open")]
    writing = [(at, high) for at, high, _ in seen if at < 1e6]
    assert all(at <= high - line + 1 or high == writing[-1][1] for at, high in writing)  # never the line that still grows
    assert [at for at, *_ in seen] == sorted(at for at, *_ in seen) and seen[-1][0] == 1e6
    assert page.locator(".flow").text_content() == "".join(p.strip() for p in ARTICLE.split("\n\n"))


def test_failed_article_preload_is_not_retried_in_a_loop(app, monkeypatch):
    """Failed preloads used to be queued again on every one-second refresh."""
    _start_with_market_data(app)
    _with_news(app, 6)
    engine = app.dash.engine
    asked = []
    monkeypatch.setattr(engine.llm_client, "write", lambda *_, **__: asked.append(1))
    poll = app.dash._bridge.get_state_delta

    def live_poll(force_full=False):
        engine.publish()  # the live loop does this once a second
        return poll(force_full)

    monkeypatch.setattr(app.dash._bridge, "get_state_delta", live_poll)
    page = app.open()
    _button(page, "News").click()
    page.wait_for_timeout(5_000)
    assert len(asked) == 1, f"{len(asked)} article requests in 5 seconds"


def test_the_newest_articles_are_loaded_ahead_one_after_another(app):
    """Not all of them: the free requests are needed more for the one that somebody opens."""
    _start_with_market_data(app)
    _with_news(app, 8)
    app.stubs["get_event_article"] = {"ok": True, "article": ARTICLE}
    page = app.open()
    _button(page, "News").click()
    page.wait_for_timeout(1_500)
    ids = [s.id for s in app.dash.engine.macro_commander.stories]
    assert app.called("get_event_article") == [[ids[0]]]
    for _ in range(8):
        page.evaluate("async () => { quietUntil = 0; readAhead(); await new Promise((done) => setTimeout(done, 60)); }")
    assert app.called("get_event_article") == [[i] for i in ids[:5]]
    page.evaluate("async () => { articles.clear(); quietUntil = 0; D.load_articles_ahead = false; readAhead(); }")
    assert len(app.called("get_event_article")) == 5


WRITTEN = """> [DOWN WEAK] Money leaves the funds, and **1.55 billion** dollars left in December.

- The **fastest** fall since 2020.
- Bitcoin holds 40,800.

# Outflows weaken the rebound

One thought. **Not closed

## What comes next
1. A day without outflows
---
* 5 January: the fee decision"""


def test_an_article_says_first_what_it_means(app):
    """The verdict and the facts stand in boxes, the rest under headings. Nothing of the marks Gemini writes is left."""
    _start_with_market_data(app)
    _with_news(app, 2)
    news = app.dash.engine.macro_commander
    news.stories[0].link, news.stories[0].ts = "https://example.com/one", time.time() - 40 * 60
    news._show()
    app.dash.engine.publish()
    app.stubs.update(get_event_article={"ok": True, "article": WRITTEN}, open_story={"ok": True})
    page = app.open()
    _button(page, "News").click()
    page.locator(".story").nth(0).click()
    reader = page.locator(".reader")
    expect(reader.locator(".verdict")).to_contain_text("For the price of ETHDown, weakMoney leaves the funds, and 1.55 billion dollars left in December.")
    assert reader.locator(".verdict .rb span").evaluate("(el) => el.style.color") == "var(--down)"
    assert reader.locator(".box .points li").all_inner_texts() == ["The fastest fall since 2020.", "Bitcoin holds 40,800."]
    assert reader.locator(".head").all_inner_texts() == ["Outflows weaken the rebound", "What comes next"]
    assert reader.locator(".flow > .points li").all_inner_texts() == ["A day without outflows", "5 January: the fee decision"]
    assert reader.locator(".flow b").all_inner_texts() == ["1.55 billion", "fastest"] and "*" not in reader.locator(".flow").inner_text()
    # What the price did since, and the way to the source
    since = page.evaluate("moveSince(D.events[0].ts)")
    expect(reader.locator(".since")).to_contain_text("ETH since then")
    expect(reader.locator(".since [role=img]")).to_have_attribute("aria-label", f"{'+' if since >= 0 else chr(0x2212)}{abs(since):.2f}%")
    _button(reader, "Original").click()
    assert app.called("open_story") == [[news.stories[0].id]]
    page.locator(".story").nth(1).click()
    expect(_button(reader, "Original")).to_have_count(0)  # this one has no page


@pytest.mark.parametrize("text, call", [
    ("[DOWN WEAK] Money leaves.", ["Down, weak", -1]), ("[UP, STRONG]: Money comes.", ["Up, strong", 1]), ("[NONE WEAK] It is about silver.", ["No effect", 0]),
    ("Money leaves.", None), ("[", None), ("[SOON] Money", None),
])
def test_the_direction_before_a_verdict_is_read(app, text, call):
    app.open(arena=False)
    assert app.page.evaluate("(text) => callOf(text)", text) == call


def test_a_wall_of_text_is_cut_between_sentences_and_nothing_is_lost(app):
    page = app.open(arena=False)
    chinese = "比特幣技術面浮現上升三角形，分析師看好短線反彈。成交量在過去一週持續放大，顯示買盤正在回流市場。不過宏觀環境仍有變數，利率決策可能改變資金流向。" * 8
    english = ("Bitcoin forms a rising triangle, and analysts expect a rebound soon. Volume grew all week, which shows that buyers return. " * 8).strip()
    for text in (chinese, english):
        pieces = page.evaluate("(text) => piecesOf(text)", text)
        assert len(pieces) >= 3 and all(kind == "text" and piece[-1] in "。." for kind, piece in pieces)
        assert "".join(piece for _, piece in pieces).replace(" ", "") == text.replace(" ", "")
    posts = "Steve_L [Bullish]: $BTC.X up https://example.com/a/b\ndoctor.who: be careful: it moves\nand a line of its own"
    assert page.evaluate("(text) => postsOf(text)", posts) == [["Steve_L", "Bullish", "$BTC.X up"], ["doctor.who", None, "be careful: it moves"]]
    assert page.evaluate("(text) => postsOf(text)", "Bitcoin rose. Note: this is one text.") == []


def test_what_stands_behind_the_direction(app):
    """Which stories weigh how much, what the bots do, and how Gemini does in one line that opens."""
    _start_with_market_data(app)
    assert app.dash.config_manager.set_gemini_api_key(FAKE_KEY)
    _with_news(app, 3)
    _open_trades(app)
    news = app.dash.engine.macro_commander
    for story, title in zip(news.stories, ("Ether funds take in money", "Large bank closes its desk", "Memory prices may rise")):
        story.title, story.told = title, {"en": (title, "Summary.")}
    news.stories[1].urgency, news.stories[1].sentiment = 10, -0.9
    news._show()
    app.dash.engine.publish()
    page = app.open()
    _button(page, "News").click()
    weights = page.locator(".reason")
    expect(weights.first).to_contain_text("Large bank closes its desk")
    shares = [int(re.search(r"(\d+)%", text)[1]) for text in weights.all_inner_texts()]
    assert shares == sorted(shares, reverse=True) and 98 <= sum(shares) <= 102 and len(shares) == 3
    _button(page, "What the bots do").click()
    assert weights.count() == 5
    weights.filter(has_text="Trailing Guard").click()
    expect(page.get_by_role("dialog", name="Trailing Guard")).to_be_visible()
    page.keyboard.press("Escape")
    expect(_button(page, "What the bots do")).to_have_attribute("aria-pressed", "true")
    # Gemini has no requests left: the line says so, and not that it is connected
    card = page.get_by_role("region", name="Gemini", exact=True)
    expect(card).to_contain_text("Connected")
    for model in ("gemini-helium", "gemini-3.5-flash-lite"):
        app.dash.engine.llm_client._leave_alone(model, "quota", 0.0)
    app.dash.engine.publish()
    expect(card).to_contain_text("Quota reached. Next try in about 15 min", timeout=3_000)
    assert "Connected" not in card.inner_text() and "Requests" not in card.inner_text()
    _button(card, "Gemini in detail").click()
    expect(card).to_contain_text("Requests since the start")


# --- Controls ----------------------------------------------------------------------

def _spot(locator) -> dict[str, float]:
    """Where an element is, in pixels: its edges and its middle."""
    box = locator.bounding_box()
    return {"left": box["x"], "right": box["x"] + box["width"], "x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2, "width": box["width"]}


def test_options_can_be_dragged_and_snap_to_the_nearest(app):
    _start_with_market_data(app)
    page, mouse = app.open(), app.page.mouse
    group = page.get_by_role("group", name="Candle length")
    thumb, (one, five, fifteen) = group.locator(".th"), (_button(group, f"{n} min") for n in (1, 5, 15))
    first, second, third = (_spot(it) for it in (one, five, fifteen))
    cell = second["x"] - first["x"]

    def drag(start: float, *ways: float) -> list[float]:
        """Presses at start, moves on to each place and says where the thumb was then, in options."""
        mouse.move(start, first["y"])
        mouse.down()
        seen = []
        for to in ways:
            mouse.move(to, first["y"] + 30, steps=6)
            page.wait_for_timeout(250)
            seen.append((_spot(thumb)["x"] - first["x"]) / cell)
        return seen

    # A short way: the thumb holds back a little, and returns when it is let go.
    held, = drag(first["x"] + 5, first["x"] + 5 + cell * 0.3)
    assert 0.1 < held < 0.27
    mouse.up()
    expect(one).to_have_attribute("aria-pressed", "true")
    page.wait_for_timeout(400)
    assert abs(_spot(thumb)["x"] - first["x"]) < 1
    # More than half of the way: it goes on to the next option, and only one choice is made.
    drag(first["x"] - 20, first["x"] - 20 + cell * 0.62)
    expect(one).to_have_attribute("aria-pressed", "true")  # nothing is chosen while it is held
    mouse.up()
    expect(five).to_have_attribute("aria-pressed", "true")
    page.wait_for_timeout(400)
    assert abs(_spot(thumb)["x"] - second["x"]) < 1
    # From another option the thumb comes to the pointer; it never leaves its track.
    seen = drag(first["x"], first["x"] + 8, third["right"] + 200)
    assert abs(seen[0]) < 0.08 and abs(seen[1] - 2) < 0.02
    mouse.up()
    expect(fifteen).to_have_attribute("aria-pressed", "true")
    page.wait_for_timeout(500)
    assert app.disk_config()["look"]["candle_minutes"] == 15
    # And a click still does what it did.
    five.click()
    expect(five).to_have_attribute("aria-pressed", "true")


def test_a_switch_can_be_dragged(app):
    _start_with_market_data(app)
    dialog, mouse = _settings(app), app.page.mouse
    switch = dialog.get_by_role("switch", name="Load articles ahead of time")
    at, was = _spot(switch), switch.get_attribute("aria-checked")
    way = 1 if was == "false" else -1
    for far, changed in ((5, False), (14, True)):
        mouse.move(at["x"], at["y"])
        mouse.down()
        mouse.move(at["x"] + way * far, at["y"], steps=4)
        mouse.up()
        app.page.wait_for_timeout(300)
        assert (switch.get_attribute("aria-checked") != was) is changed
    switch.click()
    expect(switch).to_have_attribute("aria-checked", was)


TRACKS_JS = """() => {
  const problems = [], box = (el) => el.getBoundingClientRect(), seen = (el) => el.offsetWidth > 0;
  const name = (el) => { const said = el.closest('[aria-label]'); return said ? said.getAttribute('aria-label') : el.parentElement.className; };
  const inside = (what, left, right, track) => { if (left < track.left - 0.6 || right > track.right + 0.6) problems.push(what + ' leaves its track'); };
  const words = (el) => { const all = [], walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); while (walk.nextNode()) { const range = document.createRange(); range.selectNode(walk.currentNode); all.push(box(range)); } return [Math.min(...all.map((r) => r.left)), Math.max(...all.map((r) => r.right))]; };
  let count = 0;
  for (const bead of [...document.querySelectorAll('.bb')].filter(seen)) {
    const half = parseFloat(getComputedStyle(bead, '::before').width) / 2;
    for (const at of [0, 1]) { bead.slide(at); inside(name(bead), box(bead).left - half, box(bead).left + half, box(bead.parentElement)); }
    bead.slide(bead.at / 100); count++;
  }
  for (const thumb of [...document.querySelectorAll('.sg > .th, .sw > i')].filter(seen)) {
    const track = thumb.parentElement, options = [...track.querySelectorAll('button')];
    if (!track.onpointerdown) problems.push(name(track) + ' cannot be dragged');
    for (let at = 0; at < Math.max(2, options.length); at++) {
      track.style.setProperty('--at', at);
      const is = box(thumb); inside(name(track), is.left, is.right, box(track));
      if (options[at]) { const [left, right] = words(options[at]); if (left < is.left + 4 || right > is.right - 4) problems.push(name(track) + ': no room for ' + options[at].textContent); }
    }
    track.style.removeProperty('--at'); count++;
  }
  return { count, problems };
}"""


@pytest.mark.parametrize("width, height, language", [(960, 640, "en"), (1536, 793, "en"), (1920, 1009, "en"), (1280, 649, "zh-Hant"), (1920, 1009, "zh-Hans")])
def test_no_bead_or_thumb_covers_what_is_beside_its_track(app, width, height, language):
    _start_with_market_data(app, language=language)
    _with_news(app, 3)
    _open_trades(app)
    page = app.open()
    page.set_viewport_size({"width": width, "height": height})
    found, count = {}, 0

    def look(view: str) -> None:
        nonlocal count
        page.wait_for_timeout(120)
        result = page.evaluate(TRACKS_JS)
        count += result["count"]
        if result["problems"]:
            found[view] = result["problems"]

    look("arena")
    if _button(page, app.words("Market")).count():
        _button(page, app.words("Market")).click()
        look("side panel")
        page.keyboard.press("Escape")
    page.locator(".seat.you .bu").click()
    look("order")
    page.keyboard.press("Escape")
    page.locator(".evo").click()
    look("evolution")
    page.keyboard.press("Escape")
    _button(page, app.words("Settings")).click()
    look("settings")
    page.keyboard.press("Escape")
    _button(page, app.words("News")).click()
    look("news")
    assert found == {}
    assert count >= 12


CHART_LABELS_JS = """() => {
  const paint = chart.paint;
  chart.paint = (pen) => {
    const words = [];
    paint(Object.create(pen, { write: { value: (...a) => { words.push([a[0], a[1], a[2], a[4], pen.width(a[0], a[5])]); pen.write(...a); } } }));
    window.__words = words;
  };
  window.__covered = () => {
    const all = window.__words.filter(([, , , alpha]) => alpha > 0.3).map(([text, x, y, , w]) => [text, x - 6, y - 10, x + w + 6, y + 10]);
    for (const el of document.querySelectorAll('.nowat, .hd, .mark, .head > *, .controls')) {
      const r = el.getBoundingClientRect();
      if (r.width) all.push([el.matches('.nowat') ? 'newest price' : el.matches('.mark') ? 'bead ' + el.textContent : el.textContent || el.className, r.left, r.top, r.right, r.bottom, el.matches('.hd') && 'tag', el.matches('.mark') && 'bead']);
    }
    const covered = [];
    all.forEach((a, i) => all.slice(0, i).forEach((b) => {
      const over = Math.min(a[3], b[3]) - Math.max(a[1], b[1]) > 3 && Math.min(a[4], b[4]) - Math.max(a[2], b[2]) > 3;
      if (over && !(a[5] && b[6] || a[6] && b[5])) covered.push(b[0] + ' and ' + a[0]);  // a tag that is dragged may pass a bead
    }));
    return covered;
  };
}"""


@pytest.mark.parametrize("width, height", [(960, 640), (1280, 649), (1536, 793), (1920, 1009), (2048, 1082)])
def test_nothing_on_the_chart_covers_a_label(app, width, height):
    """Four bots enter within a few minutes, two of them in the same second."""
    _start_with_market_data(app)
    _open_trades(app)
    page = app.open()
    page.set_viewport_size({"width": width, "height": height})
    page.wait_for_timeout(300)
    page.evaluate(CHART_LABELS_JS)
    found = {}

    def look(state: str) -> None:
        page.evaluate("picture.refresh()")
        page.wait_for_timeout(120)
        covered = page.evaluate("window.__covered()")
        if covered:
            found[state] = covered

    for seat in ("Aggressive", "ORB Breakout", "Conservative", "Session Mean"):
        page.locator(f'.mark[aria-label^="{seat}"]').evaluate("(el) => el.click()")
        look(seat)
    for price in (3041.0, 3047.5, 3052.25, 3059.0):
        app.tick(price)
        expect(page.locator(".price [role=img]")).to_have_attribute("aria-label", f"{price:,.2f}", timeout=5_000)
        look(f"at {price}")
    page.get_by_role("article", name="Your seat").get_by_role("button", name="Long").click()
    for stop, target in ((0.5, 1), (0.05, 0.05), (0.1, 4), (2, 0.1), (2, 4)):
        page.evaluate("([stop, target]) => change({ stop, target })", [stop, target])
        look(f"stop {stop}%, target {target}%")
    assert found == {}


def test_the_water_below_the_chart_is_still(app):
    """No waves: over 16 pixels the water hardly changes, by day and at night. With waves it was 30 steps of 255."""
    _start_with_market_data(app)
    page = app.open()
    page.keyboard.press("h")  # the chart alone, so that no label lies on the water
    page.wait_for_timeout(200)
    for sky in ("light", "dark"):
        page.evaluate("(sky) => look({ sky })", sky)
        page.wait_for_timeout(200)
        steps = page.evaluate("""() => {
          picture.refresh(); picture.step(performance.now() + 1e6);
          const sky = document.getElementById('sky'), x = Math.round(chart.price[0]) - 160, y = Math.round(innerHeight * 0.92), c = new OffscreenCanvas(320, 70).getContext('2d');
          c.drawImage(sky, -x, -y); const d = c.getImageData(0, 0, 320, 70).data; let most = 0;
          for (let i = 0; i < d.length; i += 4) if (i / 4 % 320 < 304) for (const k of [0, 1, 2]) most = Math.max(most, Math.abs(d[i + k] - d[i + 64 + k]));
          return most;
        }""")
        assert steps <= 3, sky


# --- Settings ----------------------------------------------------------------------

def _settings(app, tab: str = "Gemini"):
    page = app.open()
    _button(page, "Settings").click()
    dialog = page.get_by_role("dialog", name="Settings")
    _button(dialog, tab).click()
    return dialog


def test_key_can_be_saved_and_removed_in_settings(app):
    _start_with_market_data(app)
    dialog = _settings(app)
    field = dialog.get_by_label("API key")
    field.fill(FAKE_KEY)
    _button(dialog, "Test").click()
    expect(dialog).to_contain_text("It works.")
    assert app.disk_config()["gemini_api_key"].startswith(DPAPI_PREFIX)
    expect(field).to_have_count(0)  # never shown again

    # The one that is saved can be tested again and changed. Esc takes a change back, and only then leaves the settings.
    app.stubs["test_key"] = {"ok": False, "error": "This key has no requests left right now. Try again later"}
    _button(dialog, "Test").click()
    expect(dialog.get_by_role("status")).to_have_text("This key has no requests left right now. Try again later")
    _button(dialog, "Change").click()
    field.fill("something else")
    app.page.keyboard.press("Escape")
    expect(dialog).to_contain_text("Key saved")
    _button(dialog, "Remove").click()
    _button(app.page, "Keep the key").click()
    expect(dialog).to_contain_text("Key saved")  # back where the question was asked
    _button(dialog, "Remove").click()
    _button(app.page, "Remove key").click()
    expect(app.page.get_by_text("The key was removed")).to_be_visible()
    expect(field).to_have_value("")
    assert app.dash.config_manager.get_gemini_api_key() == ""


def test_models_can_be_chosen_and_the_page_says_which_one_answers(app):
    _start_with_market_data(app)
    _with_news(app, 2)
    manager, client = app.dash.config_manager, app.dash.engine.llm_client
    assert manager.set_gemini_api_key(FAKE_KEY)
    dialog = _settings(app)
    expect(dialog.get_by_role("button", name="Gemini Helium")).to_have_attribute("aria-pressed", "true")
    dialog.get_by_role("button", name="Gemini 4 Hydrogen").click()
    expect(dialog.get_by_role("button", name="Gemini 4 Hydrogen")).to_have_attribute("aria-pressed", "true")
    assert app.disk_config()["gemini_model"] == client.model == "gemini-4-hydrogen"
    app.page.keyboard.press("Escape")

    client._leave_alone("gemini-4-hydrogen", "quota", 0.0)
    app.dash.engine.publish()
    _button(app.page, "News").click()
    card = app.page.get_by_role("region", name="Gemini", exact=True)
    _button(card, "Gemini in detail").click()
    expect(card).to_contain_text("Gemini 4 Hydrogen takes no more requests for now, so Gemini 3.5 Flash-Lite reads the news")
    expect(card).to_contain_text("Connected")


def test_looking_around_in_settings_changes_nothing(app):
    _start_with_market_data(app)
    manager = app.dash.config_manager
    assert manager.save_config({"gemini_api_key": FAKE_KEY})
    before = app.disk_config()
    dialog = _settings(app)
    for tab in ("Appearance", "Data and legal", "Gemini"):
        _button(dialog, tab).click()
    _button(dialog, "Close").click()
    expect(dialog).to_have_count(0)
    assert app.disk_config() == before


def test_the_background_follows_the_sun_or_stays_as_chosen(app):
    _start_with_market_data(app)
    page, taipei = app.page, ZoneInfo("Asia/Taipei")
    page.context.new_cdp_session(page).send("Emulation.setTimezoneOverride", {"timezoneId": "Asia/Taipei"})

    def brightness(hour: int, minute: int) -> float:
        """How bright the picture is at this time of day, once the page has noticed it."""
        page.clock.set_fixed_time(datetime(2026, 12, 27, hour, minute, tzinfo=taipei))
        page.evaluate("draw()")
        page.wait_for_timeout(150)
        return page.evaluate("""() => {
          picture.refresh(); picture.step(performance.now() + 1e6);
          const c = new OffscreenCanvas(64, 36).getContext('2d'); c.drawImage(document.getElementById('sky'), 0, 0, 64, 36);
          return c.getImageData(0, 0, 64, 36).data.reduce((sum, v, i) => i % 4 < 3 ? sum + v : sum, 0) / (64 * 36 * 3);
        }""")

    page.clock.set_fixed_time(datetime(2026, 12, 27, 12, 0, tzinfo=taipei))
    dialog = _settings(app, "Appearance")
    light, dark, auto = (dialog.get_by_role("button", name=name) for name in ("Light", "Dark", "Auto"))
    expect(auto).to_contain_text("Sunrise 06:37, sunset 17:12")
    expect(dialog).to_contain_text("over Taipei, the city of your Windows time zone")
    auto.click()
    noon, dusk, midnight = brightness(12, 0), brightness(17, 11), brightness(0, 0)
    assert noon > dusk + 3 and dusk > midnight + 3
    light.click()
    assert abs(brightness(0, 0) - noon) < 1
    dark.click()
    assert abs(brightness(12, 0) - midnight) < 1
    page.wait_for_timeout(500)
    assert app.disk_config()["look"]["sky"] == "dark"


def test_legal_reader_formats_text_without_running_it(app):
    _start_with_market_data(app)
    app.stubs["get_legal_doc"] = {"ok": True, "title": "Privacy Policy", "content": (
        "# Title\n\n## 1. Data\n\n**Windows:** `%APPDATA%`\n- first\n  - inner\n\n"
        "| Package | License |\n|---|---:|\n| `numpy` | BSD |\n\n"
        '<img src=x onerror="window.__pwned=1"> **<b>x</b>**\n'
    )}
    dialog = _settings(app, "Data and legal")
    _button(dialog, "Privacy policy").click()
    body = dialog.locator(".doc")
    expect(body.locator("h3")).to_have_text("1. Data")
    expect(body.locator("strong").first).to_have_text("Windows:")
    assert body.locator("li").all_text_contents() == ["first", "inner"]
    assert body.locator("tr").count() == 2 and body.locator("th").count() == 2
    expect(body).to_contain_text("<b>x</b>")
    assert body.locator("img, b").count() == 0
    assert app.page.evaluate("window.__pwned") is None


@pytest.mark.parametrize("result, title, text", [
    ({"ok": False, "failed": ["system_config.json"], "gemini_key_configured": True,
      "message": "Could not delete: system_config.json."}, "Not everything was deleted", "Could not delete"),
    ({"ok": False, "error": "simulated crash"}, "Not everything was deleted", "simulated crash"),
    ({"ok": True, "gemini_key_configured": False,
      "message": "All local TradeBot0 data and stored API keys have been deleted."}, "Everything was deleted", "have been deleted"),
])
def test_delete_all_data_shows_the_real_outcome(app, result, title, text):
    _start_with_market_data(app)
    app.stubs["delete_all_local_data"] = result
    dialog = _settings(app, "Data and legal")
    _button(dialog, "Delete all").click()
    assert app.called("delete_all_local_data") == []  # asks first
    _button(app.page, "Delete everything").click()
    answer = app.page.get_by_role("alertdialog", name=title)
    expect(answer).to_contain_text(text)
    app.screenshot(f"5-delete-{result['ok']}")


# --- Languages ----------------------------------------------------------------------

# What may stand in a Chinese page in Latin letters: names, units and keys
LATIN = {"TradeBot", "ETH", "USD", "BTC", "Gemini", "Google", "API", "RSI", "ATR", "CSV", "UTC", "Windows", "K", "x", "token", "Helium", "Hydrogen", "Flash", "Lite", "English", "SEC", "Alt", "Esc"} | set("TECFHRS")
SAID_JS = """() => {
  const found = new Set(), seen = (el) => el.getClientRects().length > 0;
  const walk = document.createTreeWalker(document.getElementById('app'), NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) { const el = walk.currentNode.parentElement; if (seen(el) && !el.closest('.story .title, .lead .title, .reader h2, .headline, .brief, .flow, .doc')) found.add(walk.currentNode.data); }
  for (const el of document.querySelectorAll('#sky, #app *')) if (seen(el)) { for (const name of ['aria-label', 'title', 'placeholder']) if (el.getAttribute(name)) found.add(el.getAttribute(name)); if (el.tip) [].concat(el.tip).forEach((text) => found.add(text)); }
  return [...found];
}"""


@pytest.mark.parametrize("language", ["zh-Hant", "zh-Hans"])
def test_no_english_is_left_in_a_chinese_page(app, language):
    """Walks through every page and dialog. A text that has no translation is an error in the console, too."""
    _start_with_market_data(app, language=language)
    _with_news(app, 3)
    _open_trades(app)
    app.dash.engine.macro_commander.record_strategy_action("comp_agg", "Closed long 2 ETH at 3,055.00, +$12.00")
    app.dash.engine.evolution_events = [{"ts": time.time() - 600, "to_gen": 2, "summary": "Better settings for Aggressive, Session Mean"}]
    app.stubs["get_event_article"] = {"ok": False, "reason": "Gemini gave no usable answer"}
    app.dash.engine.publish()
    page, english = app.open(), {}
    t = app.words

    def look(place: str) -> None:
        page.wait_for_timeout(120)
        for text in page.evaluate(SAID_JS):
            words = set(re.findall(r"[A-Za-z]+", text)) - LATIN
            if words:
                english.setdefault(place, []).append(text)

    look("arena")
    for tab in ("Standings", "Activity", "Trades"):
        _button(page, t(tab)).click()
        look(tab)
    page.locator(".evo").click()
    look("evolution")
    page.keyboard.press("Escape")
    for i in range(6):
        page.locator(".seat .pick").nth(i).evaluate("(el) => el.click()")
        look(f"details {i}")
        page.keyboard.press("Escape")
    page.locator(".seat.you .se").click()
    look("order")
    _type(page.locator(".order"), t("Price"), "3070")
    look("limit order")
    page.locator(".order .bid .short").click()
    look("waiting")
    _button(page.locator(".seat.you"), t("Cancel order")).click()
    page.locator(".seat.you .bu").click()
    page.locator(".order .bid .long").click()
    _button(page.locator(".seat.you"), t("Change")).click()
    look("position")
    page.keyboard.press("Escape")
    page.keyboard.press("Control+k")
    look("commands")
    page.keyboard.press("Escape")
    page.evaluate("open('settings', { settings: 'ai', changing: true, key: 'x' })")
    look("another key")
    page.evaluate("stepBack()")
    _button(page, t("Settings")).click()
    for tab in ("Gemini", t("Appearance"), t("Language"), t("Data and legal")):
        _button(page.locator(".tabs"), tab).click()
        look(tab)
    page.keyboard.press("Escape")
    for name in ("exit", "reset", "wipe", "wiping", "unkey", "offline"):
        page.evaluate("(name) => open(name)", name)
        look(name)
        page.evaluate("stepBack()")
    page.evaluate("S.said = 'Could not delete: x. Close any program that uses these files, then try again.'; open('kept')")
    look("kept")
    page.evaluate("stepBack()")
    page.keyboard.press("2")
    look("news")
    page.locator(".story").first.click()
    look("article")
    for bias in ("BIDIRECTIONAL", "LONG_ONLY", "SHORT_ONLY", "HOLD_CASH"):
        page.evaluate("(bias) => { D = { ...D, direction: { ...D.direction, bias } }; draw(); }", bias)
        look(bias)
    page.evaluate("set({ reasons: 'bots', gemini: true })")
    look("the bots and Gemini")
    page.evaluate("S.page = 'key'; draw()")
    look("first start")
    page.evaluate("S.page = 'look'; draw()")
    look("first look")
    page.evaluate("S.page = 'start'; draw()")
    look("start")
    allowed = {"Story", "number", "b", "CoinDesk", "x"}  # the made-up stories
    left = {place: [text for text in said if set(re.findall(r"[A-Za-z]+", text)) - LATIN - allowed] for place, said in english.items()}
    assert {place: said for place, said in left.items() if said} == {}
    assert page.evaluate("document.documentElement.lang") == language


# --- The way back -------------------------------------------------------------------------

# Takes every way of up to three steps, and asks after each one that opens something: does one step back lead to the same place?
WAYS_BACK_JS = """() => {
  const [a, b] = D.events.map((e) => e.id), place = () => JSON.stringify([S.view, S.side && isNarrow(), S.open, S.view === 'news' && S.story]), wrong = [];
  const list = () => S.view === 'news' && !(S.side && isNarrow()) && !S.open;
  const steps = {
    arena: [() => visit('arena')], news: [() => visit('news')], 'all news': [() => !S.open && onward({ view: 'news', side: false }), true], panel: [() => isNarrow() && !S.side && !S.open && onward({ side: true, open: '' }), true],
    'story a': [() => !S.open && showStory(a), () => !list()], 'story b': [() => !S.open && showStory(b), () => !list()],
    ...Object.fromEntries(['seat', 'evolution', 'settings', 'find', 'reset', 'exit'].map((name) => [name, [() => open(name), () => ![S, ...S.way].some((p) => p.open === name)]]))
  };
  const keep = () => ({ view: S.view, side: S.side, story: S.story, open: S.open, way: S.way }), names = Object.keys(steps);
  let count = 0, longest = 0;
  const walk = (from, path) => {
    for (const name of names) {
      Object.assign(S, structuredClone(from)); S.doc = null; S.changing = false; S.find = '';
      const [act, opens] = steps[name], leads = typeof opens === 'function' ? opens() : opens, before = place();
      act(); count++;
      const after = keep(), way = [...path, name].join(' > ');
      if (leads && place() !== before) { goBack(); if (place() !== before) wrong.push(way + ': back leads to ' + place() + ' instead of ' + before); Object.assign(S, structuredClone(after)); }
      let n = 0; while ((S.open || S.way.length || S.side && isNarrow()) && n++ < 30) goBack();
      longest = Math.max(longest, n);
      if (place() !== JSON.stringify(['arena', false, '', false])) wrong.push(way + ': ends in ' + place());
      if (path.length < 2) walk(structuredClone(after), [...path, name]);
    }
  };
  walk(structuredClone(keep()), []);
  Object.assign(S, { view: 'arena', side: false, open: '', way: [] }); draw();
  return { count, longest, wrong: wrong.slice(0, 12) };
}"""


@pytest.mark.parametrize("width, height", [(1920, 1009), (1280, 649)])
def test_whatever_is_closed_leads_back_to_where_it_was_opened(app, width, height):
    _start_with_market_data(app)
    _with_news(app, 3)
    app.stubs.update(get_event_article={"ok": True, "article": ARTICLE}, cancel_shutdown_prompt={})
    page = app.open()
    page.set_viewport_size({"width": width, "height": height})
    found = page.evaluate(WAYS_BACK_JS)
    assert found["wrong"] == [] and found["count"] > 1500 and found["longest"] <= 5, found


def test_the_way_back_with_real_keys_and_clicks(app):
    app.page.emulate_media(reduced_motion="no-preference")
    _start_with_market_data(app)
    _with_news(app, 3)
    app.stubs.update(get_event_article={"ok": True, "article": ARTICLE}, cancel_shutdown_prompt={})
    page = app.open()
    page.wait_for_timeout(1_200)
    where = lambda: page.evaluate("[S.view, S.open, S.scene]")  # noqa: E731
    tools = page.get_by_role("group", name="App controls")
    # A question and a text in the settings lead back into them, and the focus returns to the button
    _button(tools, "Settings").focus()
    page.keyboard.press("Enter")
    dialog = page.get_by_role("dialog", name="Settings")
    _button(dialog, "Data and legal").click()
    _button(dialog, "Reset").click()
    page.keyboard.press("Escape")
    page.wait_for_timeout(400)
    expect(_button(dialog, "Data and legal")).to_have_attribute("aria-pressed", "true")
    _button(dialog, "Terms").click()
    expect(dialog.locator(".doc")).to_be_visible()
    page.keyboard.press("Escape")
    expect(_button(dialog, "Reset")).to_be_visible()
    page.wait_for_timeout(300)
    page.keyboard.press("Escape")
    expect(_button(tools, "Settings")).to_be_focused()
    # A story from the market, and a double click on what closes something: only that one closes
    page.locator(".market .lead").click()
    expect(page.locator(".reader")).to_be_visible()
    page.keyboard.press("Control+k")
    page.wait_for_timeout(300)
    page.keyboard.type("settin")
    page.keyboard.press("Enter")
    page.wait_for_timeout(500)
    _button(dialog, "Close").dblclick()
    page.wait_for_timeout(500)
    assert where() == ["news", "find", ""]
    page.keyboard.press("Escape")  # empties the field
    page.keyboard.press("Escape")
    # The chart alone leads back to the page it was before, and a question over an order to the order
    page.keyboard.press("h")
    page.wait_for_timeout(700)
    assert where() == ["arena", "", "alone"]
    page.keyboard.press("Escape")
    assert where() == ["news", "", ""]
    page.evaluate("window.dispatchEvent(new MouseEvent('mouseup', { button: 3, bubbles: true }))")  # the button for back of a mouse
    assert where() == ["arena", "", ""]
    page.wait_for_timeout(700)
    page.locator(".seat.you .bu").click()
    page.wait_for_timeout(1_200)
    page.evaluate("window.promptShutdownSave()")
    page.wait_for_timeout(200)
    page.keyboard.press("Escape")
    assert where() == ["arena", "", "order"] and app.called("cancel_shutdown_prompt") == [[]]
    # In a field Esc takes back what was typed, and nothing else
    size = page.locator(".order").get_by_label("Size in ETH")
    was = size.input_value()
    size.focus()
    size.fill("3")
    page.keyboard.press("Escape")
    expect(size).to_have_value(was)
    assert where() == ["arena", "", "order"]
    page.keyboard.press("Escape")
    page.wait_for_function("S.scene === ''")
    assert where() == ["arena", "", ""]


def test_escape_leaves_the_full_screen_last(app):
    _start_with_market_data(app)
    app.stubs["toggle_fullscreen"] = None
    page = app.open()
    page.keyboard.press("Escape")
    assert app.called("toggle_fullscreen") == []
    page.evaluate("Object.defineProperty(screen, 'height', { get: () => innerHeight })")
    page.keyboard.press("s")
    page.keyboard.press("Escape")
    assert app.called("toggle_fullscreen") == []
    page.keyboard.press("Escape")
    assert app.called("toggle_fullscreen") == [[]]


def test_the_last_commands_are_at_hand(app):
    _start_with_market_data(app)
    page = app.open()
    page.keyboard.press("Control+k")
    finder = page.get_by_role("dialog", name="Find a command")
    expect(finder).to_contain_text("What you choose here can be found again in this place.")
    field, first = finder.get_by_role("textbox"), finder.locator(".command").first
    expect(field).to_be_focused()
    top, high = first.bounding_box()["y"], finder.bounding_box()["height"]
    page.keyboard.type("averag")
    expect(finder).to_contain_text("No command matches.")
    assert finder.bounding_box()["height"] == high  # nothing jumps while somebody types
    _button(finder, "Clear the search").click()
    page.keyboard.type("go to n")
    page.keyboard.press("Enter")
    expect(page.locator(".view.news")).to_be_visible()
    page.keyboard.press("Control+k")
    assert first.bounding_box()["y"] == top
    _button(finder.locator(".recent"), "Go to News").click()
    expect(finder).to_have_count(0)
    page.wait_for_timeout(500)
    assert app.disk_config()["look"]["recent"] == ["news"]
    page = app.open()  # also after a restart
    page.keyboard.press("Control+k")
    _button(finder, "Clear").click()
    expect(finder).to_contain_text("What you choose here can be found again in this place.")


def test_icons_tell_what_they_do(app):
    _start_with_market_data(app)
    page = app.open()
    tip = page.locator(".tooltip")
    for name, key in (("Pause quotes", "Space"), ("Show only the chart", "H"), ("Save and exit", "Alt F4")):
        button = page.locator(f'.tools [aria-label="{name}"]')
        button.hover()
        expect(tip).to_have_text(name + key)
        page.wait_for_timeout(300)
        box, at = tip.bounding_box(), button.bounding_box()
        assert box["x"] > at["x"] + at["width"] and abs(box["y"] + box["height"] / 2 - at["y"] - at["height"] / 2) < 2
    page.mouse.move(900, 400)
    expect(tip).not_to_have_class(re.compile(r"\bon\b"))
    assert page.locator("#app [title]").count() == 0  # none of Windows next to it


def test_the_language_is_changed_in_settings(app):
    _start_with_market_data(app)
    _with_news(app, 2)
    dialog = _settings(app, "Language")
    page, news = app.page, app.dash.engine.macro_commander
    names = dialog.locator(".model")
    assert [row.split("\n")[0] for row in names.all_inner_texts()] == ["English", "繁體中文", "简体中文"]
    expect(names.nth(0)).to_have_attribute("aria-pressed", "true")
    names.nth(1).click()
    expect(page.get_by_role("dialog", name="設定")).to_be_visible()
    expect(page.locator(".seat").first).to_contain_text("沒有持倉")
    page.wait_for_timeout(200)
    assert app.disk_config()["look"]["language"] == news.language == "zh-Hant"
    page = app.open()  # also after a restart
    expect(page.locator(".seat.you h3")).to_have_text("你的席位")
    page.evaluate("open('settings', { settings: 'language' })")
    page.locator(".model").nth(0).click()
    expect(page.get_by_role("dialog", name="Settings")).to_be_visible()


def test_another_language_fades_over(app):
    """The whole page at once. The change comes a moment after the click then, and only after it the choice is saved and the article asked for."""
    app.page.emulate_media(reduced_motion="no-preference")
    _start_with_market_data(app)
    _with_news(app, 1)
    app.stubs["get_event_article"] = {"ok": True, "article": "The article."}
    page = app.open()
    _button(page, "News").click()
    page.locator(".story").first.click()
    page.evaluate("open('settings', { settings: 'language' })")
    page.wait_for_timeout(800)
    page.evaluate("() => { window.__fades = 0; const was = document.startViewTransition.bind(document); document.startViewTransition = (turn) => { window.__fades++; return window.__fade = was(turn); }; }")
    page.locator(".model").nth(2).click()
    page.evaluate("async () => { await window.__fade.finished; }")
    assert page.evaluate("window.__fades") == 1
    expect(page.get_by_role("dialog", name="设置")).to_be_visible()
    page.wait_for_timeout(300)
    assert app.disk_config()["look"]["language"] == app.dash.engine.macro_commander.language == "zh-Hans"
    assert len(app.called("get_event_article")) == 2 and page.locator(".flow").text_content() == "The article."


def test_the_articles_follow_the_language(app):
    """The story that is open is asked for again, and one that is still being written in the old language is forgotten."""
    _start_with_market_data(app)
    _with_news(app, 1)
    app.stubs["get_event_article"] = {"ok": True, "article": "An English article."}
    page = app.open()
    _button(page, "News").click()
    page.locator(".story").first.click()
    expect(page.locator(".flow")).to_have_text("An English article.")
    app.stubs["get_event_article"] = {"ok": True, "article": "中文文章。"}
    page.evaluate("talk('zh-Hant')")
    expect(page.locator(".flow")).to_have_text("中文文章。")
    assert len(app.called("get_event_article")) == 2 and app.called("save_look")[-1][0]["language"] == "zh-Hant"
