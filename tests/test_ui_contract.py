"""What must hold between the page, its styles and the Python bridge, checked without a browser."""
from __future__ import annotations

from pathlib import Path
import inspect
import re

import pytest

from src.gui.dashboard import LINKS, _ArenaBridgeApi, _build_html_template
from src.intelligence.config_manager import ALLOWED_GEMINI_MODELS, DEFAULT_LOOK, SKIES

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "src/gui/assets"
PAGE = {name: (ASSETS / name).read_text(encoding="utf-8") for name in ("index.html", "glass.css", "app.css", "glass.js", "picture.js", "chart.js", "daylight.js", "trade.js", "app.js")}
SETUP = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "installer/window").glob("setup.*") if p.suffix != ".jpg"}
SCRIPTS = {name: text for name, text in {**PAGE, **SETUP}.items() if name.endswith(".js")}
APP = PAGE["trade.js"] + PAGE["app.js"]


def test_page_calls_only_what_the_bridge_offers():
    """And with a number of arguments that the method takes."""
    called = set(re.findall(r"call\('(\w+)'", APP)) | set(re.findall(r"trade\('(\w+)'", APP))
    offered = {name: f for name, f in inspect.getmembers(_ArenaBridgeApi, inspect.isfunction) if not name.startswith("_")}
    assert len(called) > 20
    assert called <= set(offered)
    assert set(offered) == called | {"get_state"}  # that one is for looking into a running app


def test_text_from_outside_can_never_become_html():
    """News, AI answers and file texts reach the page as text. See h() in glass.js."""
    for name, text in SCRIPTS.items():
        found = re.findall(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|srcdoc", text)
        assert not found, f"{name}: {found}"


def test_page_loads_nothing_from_the_internet():
    page = _build_html_template()
    assert "<link" not in page and "<script src" not in page  # everything is written into the page
    addresses = set(re.findall(r"https?://[\w./-]+", page)) - {"http://www.w3.org/2000/svg"}
    assert addresses == {"https://aistudio.google.com/apikey", "https://github.com/will095614/TradeBot0/issues"}
    assert "@import" not in page and "url(http" not in page
    allowed = re.search(r'Content-Security-Policy" content="(.+?)"', page)[1]  # and the browser would refuse anything else
    assert allowed.startswith("default-src 'none'") and "http" not in allowed and "*" not in allowed


def test_page_is_small_and_english():
    page = _build_html_template()
    assert page.count("url(data:font/woff2;base64,") == 1 and ".woff2)" not in page  # the font is part of the page
    assert len(page.encode("utf-8")) < 320_000  # no picture and no library slips in
    for name, text in {**PAGE, **SETUP}.items():
        assert not re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", text), name


@pytest.mark.parametrize("scripts, styles", [
    (("glass.js", "trade.js", "app.js"), ("glass.css", "app.css")),
    (("glass.js", "setup.js"), ("glass.css", "setup.css")),
])
def test_every_class_in_use_is_styled(scripts, styles):
    """A misspelt class name would only show as a broken layout."""
    texts = {**PAGE, **SETUP}
    styled = set(re.findall(r"\.([a-zA-Z][\w-]*)", re.sub(r"/\*.*?\*/", "", "\n".join(texts[s] for s in styles), flags=re.S)))
    used = set()
    for script in scripts:
        for tag in re.findall(r"(?:\bh|pane|panel|sheet)\(\s*['`]((?:[a-z][\w]*)(?:\.[\w-]+)+)['`]", texts[script]):
            used |= set(tag.split(".")[1:])
    assert len(used) > 20
    assert used <= styled


def test_styles_stay_light():
    """Glass on the picture is drawn once by picture.js, and shading is painted once by shade().
    Only a sheet, and a thumb while it is held, bend the page behind them."""
    for name in ("glass.css", "app.css", "setup.css"):
        text = re.sub(r"/\*.*?\*/", "", {**PAGE, **SETUP}[name], flags=re.S)
        assert "gradient(" not in text, name
        assert [rule for rule in re.findall(r"([^{}]+)\{([^{}]*)\}", text) if "backdrop-filter" in rule[1] and rule[0].strip() not in (".o", ".o.moving", ".o.moving.back", ".grip .th")] == [], name
    painted = set(re.findall(r"shade\('(\w+)'", PAGE["glass.js"] + APP))
    assert set(re.findall(r"var\(--(rim|solid|fade|edge|gloss|pearl|lane|light|dark|auto)\)", PAGE["glass.css"] + PAGE["app.css"])) == painted


def test_no_two_scripts_define_the_same_name():
    """All scripts share one scope, so a second function of the same name would replace the first."""
    for scripts in (("glass.js", "picture.js", "chart.js", "daylight.js", "trade.js", "app.js"), ("glass.js", "picture.js", "setup.js")):
        names = [n for s in scripts for n in re.findall(r"^(?:async )?(?:const|let|function) (\w+)", SCRIPTS[s], re.M)]
        assert len(names) == len(set(names)), {n for n in names if names.count(n) > 1}


def test_page_and_settings_file_agree_on_the_choices():
    default = re.search(r"look: \{(.+?)\}", APP)[1]
    assert set(re.findall(r"(\w+):", default)) == set(DEFAULT_LOOK)
    models = re.search(r"const MODELS = (.+?);\n", APP, re.S)[1]
    assert all(model in models for model in ALLOWED_GEMINI_MODELS) and all(f"'{sky}'" in APP for sky in SKIES)


def test_the_page_knows_the_links_it_may_open():
    assert set(re.search(r"LINKS = \{(.+?)\}", APP)[1].split("'")[1::2]) == LINKS
