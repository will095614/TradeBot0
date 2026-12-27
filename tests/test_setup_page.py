"""The setup window's page in a headless browser: every control works by a click and by a drag, and shows what it is set to.

The window itself, with the installer behind it, is tested in test_installer.py."""
import base64
import json
from pathlib import Path
import sys

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

from tests.test_ui_browser import TRACKS_JS, _spot, browser  # noqa: E402, F401

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop UI")

ROOT = Path(__file__).resolve().parents[1]
KINDS = {"html": "text/html", "js": "text/javascript", "css": "text/css", "woff2": "font/woff2"}
FACTS = {
    "mode": "install", "terms": "0", "dir": r"C:\Users\me\AppData\Local\Programs\TradeBot0", "from": "", "to": "9.9.9",
    "data": "1", "oldRemover": "", "size": "70 MB", "termsText": "# Terms",
}
SHIM = """window.SETUP = %s; window.__said = [];
Object.defineProperty(window, 'chrome', { value: { webview: { postMessage: (said) => window.__said.push(said), addEventListener() {} } } });"""


@pytest.fixture
def setup_page(browser):  # noqa: F811
    """Opens the page as SetupWindow.cs does, with these facts."""
    problems, pages = [], []

    def serve(route) -> None:
        name = route.request.url.split("/")[-1]
        found = next((p for p in (ROOT / "installer/window" / name, ROOT / "src/gui/assets" / name) if name and p.is_file()), None)
        if found:
            route.fulfill(status=200, content_type=KINDS.get(found.suffix[1:], "application/octet-stream"), body=found.read_bytes())
        else:
            route.fulfill(status=204)

    def open_page(**facts):
        page = browser.new_context(viewport={"width": 940, "height": 580}, device_scale_factor=2, reduced_motion="reduce").new_page()
        pages.append(page)
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.on("console", lambda said: problems.append(said.text) if said.type == "error" else None)
        page.route("**/*", serve)
        page.add_init_script(SHIM % json.dumps({**FACTS, **facts}))
        page.goto("https://setup.tradebot0/setup.html")
        for _ in range(200):  # the page forbids eval, which wait_for_function needs
            if "ready" in page.evaluate("window.__said"):
                return page
            page.wait_for_timeout(50)
        raise AssertionError("The page never became ready")

    yield open_page
    for page in pages:
        page.context.close()
    assert problems == []


@pytest.mark.parametrize("mode, count", [("install", 2), ("remove", 1)])
def test_no_thumb_leaves_its_track(setup_page, mode, count):
    found = setup_page(mode=mode).evaluate(TRACKS_JS)
    assert found["problems"] == []
    assert found["count"] >= count


def test_controls_can_be_dragged_and_clicked(setup_page):
    page = setup_page(mode="install")
    mouse = page.mouse
    saved = page.get_by_role("group", name="Saved data")
    keep, delete = (saved.get_by_role("button", name=name) for name in ("Keep", "Delete"))

    def drag(start: dict, way: float) -> None:
        mouse.move(start["x"], start["y"])
        mouse.down()
        mouse.move(start["x"] + way, start["y"], steps=5)
        mouse.up()

    cell = _spot(delete)["x"] - _spot(keep)["x"]
    drag(_spot(keep), cell * 0.35)  # nothing is deleted by a slip of the hand
    expect(keep).to_have_attribute("aria-pressed", "true")
    drag(_spot(keep), cell * 0.7)
    expect(delete).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_text("Key, settings, portfolios and history are deleted")).to_be_visible()
    keep.click()
    expect(keep).to_have_attribute("aria-pressed", "true")

    shortcut = page.get_by_role("switch", name="Desktop shortcut")
    was = shortcut.get_attribute("aria-checked")
    drag(_spot(shortcut), -16 if was == "true" else 16)
    expect(shortcut).not_to_have_attribute("aria-checked", was)
    shortcut.click()
    expect(shortcut).to_have_attribute("aria-checked", was)


SPREAD_JS = """async (png) => {
  const image = new Image(); image.src = 'data:image/png;base64,' + png; await image.decode();
  const c = new OffscreenCanvas(image.width, image.height).getContext('2d'); c.drawImage(image, 0, 0);
  const edge = Math.round(image.width * 0.14), d = c.getImageData(edge, edge, image.width - 2 * edge, image.height - 2 * edge).data;
  const light = []; for (let i = 0; i < d.length; i += 4) light.push(d[i] + d[i + 1] + d[i + 2]);
  return (Math.max(...light) - Math.min(...light)) / 3;
}"""


def test_an_empty_box_shows_no_trace_of_its_check(setup_page):
    """Reported by the user: the end of the check stayed visible in the corner of the empty box."""
    page = setup_page(mode="install")
    reader = page.context.new_page()  # this one may read pictures, the setup page forbids it
    box = page.get_by_role("checkbox")

    def spread() -> float:
        """How much the inside of the box varies in brightness, from 0 to 255."""
        page.mouse.move(5, 300)
        page.wait_for_timeout(150)
        return reader.evaluate(SPREAD_JS, base64.b64encode(box.locator("svg").screenshot()).decode())

    empty = spread()
    box.click()
    checked = spread()
    box.click()
    again = spread()
    assert max(empty, again) < 5, (empty, again)
    assert checked > 60


def test_a_ring_at_zero_shows_nothing(setup_page):
    """The steps that have not begun: the round ends of a line without length would leave a dot."""
    seen = setup_page(mode="install").evaluate("""() => [0, 0.4].map((share) => {
      const box = document.createElement('div'); document.body.append(box);
      render(box, h('svg', null, h('circle', { r: 8, ring: share })));
      return getComputedStyle(box.querySelector('circle')).visibility;
    })""")
    assert seen == ["hidden", "visible"]
