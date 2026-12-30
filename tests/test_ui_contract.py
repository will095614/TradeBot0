"""What must hold between the page, its styles and the Python bridge, checked without a browser."""
from __future__ import annotations

from pathlib import Path
import ast
import inspect
import re

import pytest

from src.data.live_engine import LiveArenaEngine
from src.gui.dashboard import LINKS, _ArenaBridgeApi, _build_html_template
from src.intelligence.config_manager import ALLOWED_GEMINI_MODELS, DEFAULT_LOOK, LANGUAGES, SKIES
from src.intelligence.ingestion import FEED_REGISTRY

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "src/gui/assets"
PAGE = {name: (ASSETS / name).read_text(encoding="utf-8") for name in ("index.html", "glass.css", "app.css", "words.js", "glass.js", "picture.js", "chart.js", "daylight.js", "trade.js", "news.js", "app.js")}
SETUP = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "installer/window").glob("setup.*") if p.suffix != ".jpg"}
SCRIPTS = {name: text for name, text in {**PAGE, **SETUP}.items() if name.endswith(".js")}
APP = PAGE["trade.js"] + PAGE["news.js"] + PAGE["app.js"]


def test_page_calls_only_what_the_bridge_offers():
    """And with a number of arguments that the method takes."""
    called = set(re.findall(r"(?:call|aboutKey)\('(\w+)'", APP)) | set(re.findall(r"trade\('(\w+)'", APP))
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


def test_page_is_small_and_written_in_english():
    page = _build_html_template()
    assert page.count("url(data:font/woff2;base64,") == 1 and ".woff2)" not in page  # the font is part of the page
    assert len(page.encode("utf-8")) < 410_000  # no picture and no library slips in
    for name, text in {**PAGE, **SETUP}.items():  # other languages are only in the table of words
        assert name == "words.js" or not re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", text), name


@pytest.mark.parametrize("scripts, styles", [
    (("glass.js", "trade.js", "news.js", "app.js"), ("glass.css", "app.css")),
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
    for scripts in (("words.js", "glass.js", "picture.js", "chart.js", "daylight.js", "trade.js", "news.js", "app.js"), ("words.js", "glass.js", "picture.js", "setup.js")):
        names = [n for s in scripts for n in re.findall(r"^(?:async )?(?:const|let|function) (\w+)", SCRIPTS[s], re.M)]
        assert len(names) == len(set(names)), {n for n in names if names.count(n) > 1}


def test_page_and_settings_file_agree_on_the_choices():
    default = re.search(r"look: \{(.+?)\}", APP)[1]
    assert set(re.findall(r"(\w+):", default)) == set(DEFAULT_LOOK)
    models = re.search(r"const MODELS = (.+?);\n", APP, re.S)[1]
    assert all(model in models for model in ALLOWED_GEMINI_MODELS) and all(f"'{sky}'" in APP for sky in SKIES)


def test_the_page_knows_the_links_it_may_open():
    assert set(re.search(r"LINKS = \{(.+?)\}", APP)[1].split("'")[1::2]) == LINKS


# --- Languages ---------------------------------------------------------------------------------------


def rows_of(name: str) -> dict[str, list[str]]:
    """A table of words.js: English -> [Traditional Chinese, Simplified Chinese]."""
    table = re.search(rf"const {name} = `\n(.+?)\n`;", PAGE["words.js"], re.S)[1]
    lines = [line.replace("\\$", "$").replace("\\u00a0", "\u00a0") for line in table.split("\n") if line]
    rows = [line.split(" | ") for line in lines]
    assert all(len(row) == 3 and all(row) for row in rows), [row for row in rows if len(row) != 3]
    assert len({row[0] for row in rows}) == len(rows), "twice in the table"
    return {row[0]: row[1:] for row in rows}


WORDS, PYTHON_WORDS = rows_of("WORDS"), rows_of("PYTHON_WORDS")


def pattern_of(row: str) -> re.Pattern[str]:
    """What a line of the table finds, as in words.js: anything can stand where it has {0}."""
    return re.compile("(.+?)".join(re.escape(part) for part in re.split(r"\{\d\}", row)))


def heard(text: str) -> bool:
    """Whether the page finds this text of Python in its table."""
    return text in PYTHON_WORDS or text in WORDS or any(pattern_of(row).fullmatch(text) for row in PYTHON_WORDS if "{" in row)


def test_the_page_and_the_settings_know_the_same_languages():
    assert tuple(re.findall(r"\['([\w-]+)', '", re.search(r"const LANGUAGES = \[(.+)\];", PAGE["words.js"])[1])) == LANGUAGES


def test_translations_are_complete_and_in_their_own_script():
    """Big5 has only signs of Traditional, GB 2312 only of Simplified Chinese. Every {0} has to be in both."""
    for english, (traditional, simplified) in {**WORDS, **PYTHON_WORDS}.items():
        for text, signs in ((traditional, "big5"), (simplified, "gb2312")):
            assert not [c for c in text if c > "\u2e80" and not c.encode(signs, "ignore")], text
        places = [set(re.findall(r"\{\d\}", text)) for text in (english, traditional, simplified)]
        assert places[1] == places[2] and (places[0] == places[1] or english == "{0} of {1}"), english  # there Chinese uses the bare number


def literals(text: str) -> set[str]:
    """The strings in a piece of JavaScript, except those that something is compared with."""
    text = re.sub(r"[=!]== '(?:[^'\\\n]|\\.)*'", "", text)
    return {bytes(s, "ascii").decode("unicode_escape") for s in re.findall(r"'((?:[^'\\\n]|\\.)*)'", text)}


def test_everything_the_page_says_is_in_the_table():
    """tr() is given English. What it is given by name instead of as a text is checked in the browser, where a missing line is an error."""
    said = set()
    for script in ("chart.js", "trade.js", "news.js", "app.js", "setup.js"):
        text = SCRIPTS[script]
        for start in (m.end() for m in re.finditer(r"\btr\(", text)):
            depth, end = 1, start
            while depth and not (depth == 1 and text[end] == ","):  # the first argument
                if text[end] == "'":
                    end = re.compile(r"'(?:[^'\\]|\\.)*'").match(text, end).end() - 1
                depth += (text[end] in "([{") - (text[end] in ")]}")
                end += 1
            said |= literals(text[start:end - 1])
    said.discard("{1} ")  # goes on with one of four words
    assert len(said) > 260 and said <= set(WORDS), said - set(WORDS)


def texts(node: ast.AST) -> list[str]:
    """What an expression can say, with 7 for every number or name that is put in. None of it for anything but texts."""
    if isinstance(node, ast.Constant):
        return [node.value] if isinstance(node.value, str) else []
    if isinstance(node, (ast.IfExp, ast.BoolOp)):
        return [text for part in ([node.body, node.orelse] if isinstance(node, ast.IfExp) else node.values) for text in texts(part)]
    if isinstance(node, ast.Dict):
        return [text for value in node.values for text in texts(value)]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get":  # one out of a dictionary, or the default
        return texts(node.func.value) + [text for argument in node.args[1:] for text in texts(argument)]
    if known := next((words for name, words in {"_way(": ["long", "short"], "position_side": ["long", "short"], "COIN": ["ETH"]}.items() if name in ast.unparse(node)), None) if not isinstance(node, ast.JoinedStr) else None:
        return known
    if isinstance(node, ast.JoinedStr):
        said = [""]
        for part in node.values:
            inside = texts(part.value) if isinstance(part, ast.FormattedValue) else texts(part)
            said = [before + text for before in said for text in inside or ["7"]]
        return said
    return []


MODULES = ("arena/manual_seat", "data/live_engine", "data/live_strategy_runner", "intelligence/macro_commander", "intelligence/config_manager", "gui/dashboard", "intelligence/gemini_client")
TREES = {name: ast.parse((ROOT / "src" / f"{name}.py").read_text(encoding="utf-8")) for name in MODULES}


def python_says() -> set[str]:
    """Every text of Python that reaches the page, as far as it can be read from its code."""
    said: list[str] = []
    for node in (node for tree in TREES.values() for node in ast.walk(tree)):
        if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) in ("OrderRefused", "record_strategy_action"):
            said += texts(node.args[-1])
        elif isinstance(node, ast.Dict):
            said += [text for key, value in zip(node.keys, node.values) if isinstance(key, ast.Constant) and key.value in ("error", "reason", "message", "summary") for text in texts(value)]
        elif isinstance(node, ast.Assign) and re.search(r"objection|intents", ast.unparse(node.targets[0])):
            said += texts(node.value)
        elif isinstance(node, ast.FunctionDef) and node.name in ("_trend_objection", "check"):
            said += [text for step in ast.walk(node) if isinstance(step, ast.Return) for part in (step.value.elts[1:] if isinstance(step.value, ast.Tuple) else [step.value]) for text in texts(part)]
    engine = LiveArenaEngine()  # what the bots wait for is put together from too many pieces to be read here
    said += [*engine.intents.values(), *(engine._waiting_text(bot.portfolio_id) for bot in engine.bots), "Watches $3,000 to $3,100 every 15 min", "Waits for a stretch from $3,000"]
    engine.stop()
    wrong, marks = ("Unknown ", "Could not delete"), ("", "AI offline")  # mistakes of a programmer, and what test_dashboard.py checks; marks for the page
    return {text for text in said if text not in marks and not text.startswith(wrong)}


def test_everything_python_tells_the_page_is_in_the_table():
    said = python_says()
    assert len(said) > 45 and [text for text in said if not heard(text)] == []


def test_nothing_in_the_tables_is_left_over():
    page = set().union(*(literals(text) for name, text in SCRIPTS.items() if name != "words.js"))
    assert set(WORDS) - page - {f"{{1}} {act} {way} {{0}}" for act in ("opened", "closed") for way in ("long", "short")} == set()
    pieces = {node.value for name in ("arena/manual_seat", "data/live_strategy_runner") for node in ast.walk(TREES[name]) if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    places = {city.replace("_", " ") for city in re.findall(r"([A-Z][\w-]+) -?[\d.]+ -?[\d.]+", PAGE["daylight.js"])}
    system = {"Permission denied", "No space left on device"}  # what Windows answers
    lost = {"Could not delete: x. Close any program that uses these files, then try again.", "Could not delete: x. Your saved API key may still be on this PC. Close any program that uses these files, then try again."}
    known = python_says() | page | pieces | places | system | lost | {e["name"] for e in FEED_REGISTRY}
    assert [row for row in PYTHON_WORDS if not any(pattern_of(row).fullmatch(text) for text in known)] == []


@pytest.mark.parametrize("name", ["PRIVACY", "TERMS"])
@pytest.mark.parametrize("language", ["zh-Hant", "zh-Hans"])
def test_translated_documents_say_the_same(name, language):
    """The same headings, points and addresses in the same order, and a word about which version counts."""
    original, translated = ((ROOT / path).read_text(encoding="utf-8") for path in (f"{name}.md", f"translations/{name}.{language}.md"))
    shape = lambda text: [re.match(r"(?:#+|\s*-|\*\*)?", line)[0] for line in text.split("\n")]  # noqa: E731
    addresses = lambda text: re.findall(r"(?:https|wss)://[\w./-]+\w|`[^`]+`|2026-\d\d-\d\d", text)  # noqa: E731
    note = next(line for line in translated.split("\n") if f"{name}.md" in line)
    rest = translated.replace(note + "\n\n", "", 1)
    assert [mark for mark in shape(rest) if mark] == [mark for mark in shape(original) if mark]
    assert addresses(rest) == addresses(original) and original.count("**") == rest.count("**")
    assert not [c for c in translated if c > "\u2e80" and not c.encode("big5" if language == "zh-Hant" else "gb2312", "ignore")]
