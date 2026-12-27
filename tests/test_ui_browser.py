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
    "delete_all_local_data", "shutdown", "open_external_url",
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
            expect(self.page.get_by_label("Seats")).to_be_visible(timeout=20_000)
        return self.page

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

    context = browser.new_context(viewport={"width": 2048, "height": 1082}, reduced_motion="reduce")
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


def _start_with_market_data(app: App, joined: bool = True) -> None:
    """An app that is set up, with two hours of made-up candles and a live price. joined: the user competes already."""
    manager, engine = app.dash.config_manager, app.dash.engine
    assert manager.save_config({"has_completed_onboarding": True})
    assert manager.save_look({"sky": "light", "compete": joined})  # by default the sky depends on the time of day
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
    save = _button(page, "Check and save")
    expect(save).to_be_disabled()
    page.get_by_label("Gemini API key").fill(FAKE_KEY)
    app.screenshot("1-first-start")
    save.click()
    expect(page.get_by_role("heading", name="How should it look?")).to_be_visible()  # it goes on by itself
    _button(page, "Back").click()
    expect(page.get_by_text("It works.")).to_be_visible()
    _button(page, "Continue").click()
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


def test_a_pasted_key_is_checked_at_once_and_the_first_start_goes_on(app):
    app.page.emulate_media(reduced_motion="no-preference")
    page = app.open(arena=False)
    field = page.get_by_label("Gemini API key")
    paste = """(el, text) => { el.focus(); el.value = text; el.dispatchEvent(new InputEvent('input', { inputType: 'insertFromPaste', bubbles: true })); }"""
    field.evaluate(paste, "my secret password, which is no key")
    page.wait_for_timeout(200)
    assert app.called("save_key") == []  # only what looks like a key leaves this PC without a click
    field.evaluate(paste, FAKE_KEY)
    expect(page.get_by_text("It works.")).to_be_visible(timeout=1_000)
    expect(page.get_by_role("heading", name="How should it look?")).to_be_visible(timeout=2_000)
    assert app.called("save_key") == [[FAKE_KEY]] and app.dash.config_manager.get_gemini_api_key() == FAKE_KEY


def test_first_start_shows_why_a_key_was_not_saved(app, monkeypatch):
    import src.intelligence.config_manager as config_module

    def fail(_):
        raise config_module.KeyProtectionError("simulated")

    monkeypatch.setattr(config_module, "_dpapi_protect", fail)
    page = app.open(arena=False)
    page.get_by_label("Gemini API key").fill(FAKE_KEY)
    _button(page, "Check and save").click()
    expect(page.get_by_role("status")).to_contain_text("encrypt")
    expect(_button(page, "Check and save")).to_be_enabled()  # can be tried again
    assert app.dash.config_manager.get_gemini_api_key() == ""


def test_a_wrong_key_is_not_saved(app, monkeypatch):
    monkeypatch.setattr(app.dash.engine.llm_client, "check", lambda key: (False, "Google does not accept this key"))
    page = app.open(arena=False)
    page.get_by_label("Gemini API key").fill("wrong")
    _button(page, "Check and save").click()
    expect(page.get_by_role("status")).to_have_text("Google does not accept this key")
    assert app.dash.config_manager.get_gemini_api_key() == ""


def test_first_start_works_without_a_key(app):
    page = app.open(arena=False)
    _button(page, "Go on without a key").click()
    expect(page.get_by_role("heading", name="How should it look?")).to_be_visible()
    config = app.disk_config()
    assert config["has_completed_onboarding"] is True and config["gemini_api_key"] == ""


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
    app.dash.engine.market_online = True
    app.dash.engine.publish()
    expect(question).to_have_count(0, timeout=5_000)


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
    # Who leaves with an open position keeps it in hand, and is covered again once it is closed
    seat.get_by_role("checkbox", name="Compete").click()
    _button(seat, "Close").click()
    expect(seat.get_by_role("button", name=JOIN)).to_be_visible()

def test_the_first_trade_takes_the_user_into_the_ranking(app):
    _start_with_market_data(app, joined=False)
    page = app.open()
    seat, place = page.get_by_role("article", name="Your seat"), page.get_by_role("region", name="Your place")
    _button(page, "Standings").click()
    expect(page.locator(".standings tbody tr")).to_have_count(5)  # nobody competes without asking for it
    expect(place).to_have_count(0)
    expect(seat.locator(".nth")).to_have_text("")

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
    seat.get_by_role("checkbox", name="Compete").click()
    expect(place).to_have_count(0)

    # Who holds something already is in at once, and finds the position next to the chart
    _button(seat, "Join").click()
    expect(place).to_contain_text("of 6")
    _button(page.get_by_role("region", name="Your position"), "Return").click()
    expect(page.locator(".order")).to_have_count(0)
    expect(place).to_contain_text("of 6")


WAYS_JS = """() => {
  window.__ways = []; const was = picture.step;
  picture.step = (now) => {
    const busy = was(now), at = (s) => { const el = document.querySelector(s); if (!el) return null; const r = el.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map(Math.round); };
    window.__ways.push({ at: now, scene: S.scene, right: Math.round(chart.price[0]), order: at('.order'), seat: at('.seat.you'), bot: at('.seat'), rail: at('.rail'), market: at('.market'), bead: at('.mark[aria-label^="You"]'), tag: at('.nowat') });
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
    page.wait_for_timeout(900)
    panel = order.bounding_box()
    page.evaluate(WAYS_JS)
    _button(order, "Return").click()
    page.wait_for_function("S.scene === ''")
    page.wait_for_timeout(1_200)
    ways = page.evaluate("window.__ways")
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


@pytest.mark.parametrize("width, height", [(960, 640), (1100, 700), (1366, 688), (1536, 784), (2048, 1070), (2560, 1360)])
def test_the_order_fits_next_to_the_chart(app, width, height):
    _start_with_market_data(app)
    page = app.open()
    page.set_viewport_size({"width": width, "height": height})
    order, found = _order(page), {}
    expect(order).to_be_visible()

    def look(state: str) -> None:
        page.wait_for_timeout(150)
        problems = page.evaluate("""() => {
          const box = (el) => el.getBoundingClientRect(), order = document.querySelector('.order'), o = box(order), problems = [], rows = order.querySelector('.rows');
          if (o.left < 0 || o.top < 0 || o.right > innerWidth || o.bottom > innerHeight) problems.push('outside the window');
          if (rows.scrollHeight > rows.clientHeight + 1) problems.push('has to be scrolled');
          for (const el of order.querySelectorAll('button, .nf, .h3, .s, .h1')) { const r = box(el); if (r.left < o.left || r.right > o.right + 0.5 || r.bottom > o.bottom + 0.5 || el.scrollWidth > el.clientWidth + 1 && el.clientWidth) problems.push('no room for ' + el.textContent); }
          for (const el of document.querySelectorAll('.nowat, .hd, .head > div:first-child > *')) if (box(el).width && box(el).right > o.left - 8) problems.push((el.textContent || el.className) + ' reaches the order');
          return problems;
        }""")
        if problems:
            found[state] = problems

    look("long")
    _type(order, "Price", "3050")
    look("limit")
    _type(order, "Size in ETH", "7.1234")
    look("typed")
    order.get_by_role("group", name="Trade").get_by_role("button", name="Short").click()
    _button(page.get_by_role("article", name="Your seat"), "Change").click()
    expect(page.get_by_role("region", name="Your position")).to_be_visible()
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


@pytest.mark.parametrize("width, height", [(1366, 768), (2048, 1070)])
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
    page.get_by_role("article", name="Your seat").get_by_role("checkbox", name="Compete").click()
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

# From the smallest the window allows to a large screen; 1366x688 is a small laptop
# without title bar and taskbar, 2048x1070 a 2560 pixel screen at 125%.
WINDOW_SIZES = ((960, 640), (1100, 700), (1239, 800), (1280, 640), (1366, 688), (1366, 720), (1536, 784), (1560, 900), (1660, 900), (1707, 930), (1920, 1000), (2048, 1070), (2560, 1360))
LAYOUT_PROBLEMS_JS = """() => {
  const seen = (el) => el.offsetParent !== null && getComputedStyle(el).visibility !== 'hidden', box = (el) => el.getBoundingClientRect(), problems = [];
  const name = (el) => el.getAttribute('aria-label') || el.textContent.trim().slice(0, 30);
  const buttons = [...document.querySelectorAll('.shell button:not(.pick, .mark, .hd, [inert] *)')].filter(seen);
  for (const b of buttons) {
    const r = box(b), scrolls = b.closest('.sc');
    if (!scrolls && (r.left < 0 || r.top < 0 || r.right > innerWidth || r.bottom > innerHeight)) problems.push('outside the window: ' + name(b));
    if (!scrolls) { const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); if (!hit || !(b.contains(hit) || hit.contains(b))) problems.push('covered: ' + name(b)); }
  }
  for (const seat of document.querySelectorAll('.seat')) for (const el of seat.querySelectorAll('.body > div, .body > div > *')) if (seen(el) && box(el).height && (box(el).bottom > box(seat).bottom + 1 || box(el).right > box(seat).right + 1)) problems.push('off its card: ' + name(seat) + ', ' + name(el));
  for (const name of document.querySelectorAll('.seat .top h3')) if (seen(name) && name.scrollWidth > name.clientWidth) problems.push('name cut off: ' + name.textContent);
  const [head, chart] = ['.quote, .head > div', '.chart'].map((s) => box(document.querySelector(s)));
  const place = document.querySelector('.place'); if (place && seen(place) && box(place).left < head.right) problems.push('place over the price');
  if (chart.height < 150) problems.push('chart only ' + chart.height + ' high');
  return problems;
}"""


def test_the_covered_card_fits_at_every_window_size(app):
    _start_with_market_data(app, joined=False)
    page, problems = app.open(), {}
    for width, height in WINDOW_SIZES:
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(120)
        found = page.evaluate(LAYOUT_PROBLEMS_JS) + page.evaluate("""() => { const card = document.querySelector('.seat.you').getBoundingClientRect(); return [...document.querySelectorAll('.lock > *')].filter((el) => { const r = el.getBoundingClientRect(); return r.top < card.top + 3 || r.bottom > card.bottom - 3 || r.left < card.left + 8 || r.right > card.right - 8; }).map((el) => 'no room for ' + el.textContent); }""")
        if found:
            problems[f"{width}x{height}"] = found
    assert problems == {}


@pytest.mark.parametrize("price", ["3106.60", "12345.67"])
def test_everything_fits_at_every_window_size(app, price):
    _start_with_market_data(app)
    app.dash.engine.live_orders_enabled = True
    app.tick(float(price))
    assert app.dash._bridge.place_order({"side": -1, "qty": 3.1234, "leverage": 2, "stop": float(price) * 1.01, "target": float(price) * 0.98})["ok"]
    page = app.open()
    problems = {}
    for width, height in WINDOW_SIZES:
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(120)
        found = page.evaluate(LAYOUT_PROBLEMS_JS)
        if found:
            problems[f"{width}x{height}"] = found
    assert problems == {}


@pytest.mark.parametrize("width, height", [(960, 640), (2048, 1070)])
def test_every_dialog_fits_and_is_on_top(app, width, height):
    _start_with_market_data(app)
    page = app.open()
    page.set_viewport_size({"width": width, "height": height})
    def on_top(name: str) -> None:
        box = page.locator(".dialog").bounding_box()
        assert box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= width and box["y"] + box["height"] <= height, name
        assert page.evaluate("([x, y]) => !!document.elementFromPoint(x, y).closest('.dialog')", [box["x"] + box["width"] / 2, box["y"] + 40]), name
        page.keyboard.press("Escape")
        expect(page.locator(".dialog")).to_have_count(0)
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
    on_top("delete")


# --- News -------------------------------------------------------------------------

def _with_news(app, count: int, text: str = "Story number {}") -> None:
    """Stories that Gemini has read, a minute apart."""
    engine = app.dash.engine
    news, now = engine.macro_commander, time.time()
    news.stories = [
        Story("<b>CoinDesk</b>", "crypto", text.format(i), now - i * 60, headline=text.format(i), summary=f"Summary. {text.format(i)}", sentiment=0.1)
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


def test_stories_can_be_searched_and_sorted(app):
    _start_with_market_data(app)
    _with_news(app, 5)
    page = app.open()
    _button(page, "News").click()
    expect(page.locator(".story")).to_have_count(5)
    page.get_by_label("Search stories").fill("number 3")
    expect(page.locator(".story")).to_have_count(1)
    page.get_by_label("Search stories").fill("nothing like this")
    expect(page.get_by_text("No story matches.")).to_be_visible()


def test_failed_article_preload_is_not_retried_in_a_loop(app, monkeypatch):
    """Failed preloads used to be queued again on every one-second refresh."""
    _start_with_market_data(app)
    _with_news(app, 6)
    engine = app.dash.engine
    engine.preload_intel_articles = True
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
    assert 1 <= len(asked) <= 6, f"{len(asked)} article requests for 6 stories in 5 seconds"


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


@pytest.mark.parametrize("width, height", [(960, 640), (1366, 688), (2048, 1070)])
def test_no_bead_or_thumb_covers_what_is_beside_its_track(app, width, height):
    _start_with_market_data(app)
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
    if _button(page, "Market").count():
        _button(page, "Market").click()
        look("side panel")
        page.keyboard.press("Escape")
    page.get_by_role("article", name="Your seat").get_by_role("button", name="Long").click()
    look("order")
    page.keyboard.press("Escape")
    page.locator(".evo").click()
    look("evolution")
    page.keyboard.press("Escape")
    _button(page, "Settings").click()
    look("settings")
    page.keyboard.press("Escape")
    _button(page, "News").click()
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


@pytest.mark.parametrize("width, height", [(960, 640), (2048, 1070)])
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
        page.locator(f'.mark[title^="{seat}"]').evaluate("(el) => el.click()")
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
    dialog.get_by_label("API key").fill(FAKE_KEY)
    _button(dialog, "Check and save").click()
    expect(dialog).to_contain_text("It works.")
    assert app.disk_config()["gemini_api_key"].startswith(DPAPI_PREFIX)
    expect(dialog.get_by_label("API key")).to_have_value("")  # never shown again

    _button(dialog, "Data and legal").click()
    _button(dialog, "Remove").click()
    _button(app.page, "Remove key").click()
    expect(app.page.get_by_text("The key was removed")).to_be_visible()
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
