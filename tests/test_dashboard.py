"""What the page can call, and how the app is left and emptied. No window is opened."""
from decimal import Decimal as D
from types import SimpleNamespace
import csv
import json
import logging
import threading
import time

import pytest
from webview.util import parse_file_type

from src import paths
from src.arena.order import OrderSide
from src.data.live_engine import LiveArenaEngine
from src.gui import dashboard as module
from src.gui.dashboard import HTML_TEMPLATE, ArenaDashboard
from src.intelligence.config_manager import ALLOWED_GEMINI_MODELS
from src.intelligence.stories import Story
from test_ui_contract import heard
from trading_helpers import open_all

KEY = "FakeKeyForDashboardTests"


class Window:
    """Stands in for pywebview's window."""

    def __init__(self):
        self.destroyed, self.scripts, self.chosen = threading.Event(), [], None

    def destroy(self):
        self.destroyed.set()

    def evaluate_js(self, script):
        self.scripts.append(script)

    def create_file_dialog(self, *_, file_types=(), **__):
        self.kinds = [parse_file_type(kind) for kind in file_types]  # as pywebview reads them
        return self.chosen


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(LiveArenaEngine, "start_live_loop", lambda self: setattr(self, "started", True))
    app = ArenaDashboard()
    app.window = Window()
    yield app
    app.engine.stop()


@pytest.fixture
def api(app):
    return app._bridge


@pytest.fixture
def trading(app):
    """An arena that trades."""
    app.engine.is_bootstrapped = app.engine.market_online = app.engine.live_orders_enabled = True
    app.engine.broker.on_tick(D("3000"), timestamp=time.time())
    return app.engine


# --- The page -----------------------------------------------------------------------------


def test_the_page_is_one_text_without_anything_from_elsewhere():
    assert 'src="' not in HTML_TEMPLATE and 'rel="stylesheet"' not in HTML_TEMPLATE and "url(data:font/woff2;base64," in HTML_TEMPLATE
    assert HTML_TEMPLATE.count("<script>") >= 5 and "window.promptShutdownSave" in HTML_TEMPLATE


def test_every_call_answers_with_something_the_page_can_read(api, trading):
    for answer in (
        api.get_state(), api.get_state_delta(), api.get_state_delta(True), api.start_live_trading(), api.toggle_pause(), api.toggle_pause(), api.toggle_auto_evolve(),
        api.set_evolve_interval(3600), api.reset_arena(), api.get_setup_status(), api.save_look({"averages": False}), api.place_order({"side": 1, "qty": 1}),
        api.move_levels(2900, None), api.close_position(50), api.close_position(), api.cancel_order(), api.place_order({"side": 1, "qty": 0}),
        api.get_event_article("x"), api.get_event_article_progress("x"), api.get_legal_doc("terms"), api.get_legal_doc("../secrets"),
    ):
        assert json.loads(json.dumps(answer, allow_nan=False)) == answer
    assert api.get_state()["evolution"]["interval_sec"] == 3600


def test_orders_answer_with_the_new_state_or_the_reason(api, trading):
    done = api.place_order({"side": -1, "qty": 2, "stop": 3100})
    assert done["ok"] and done["state"]["you"]["side"] == -1
    assert api.place_order({"side": 1, "qty": 1}) == {"ok": False, "error": "Close your position first"}


def test_only_known_links_are_opened(api, monkeypatch):
    opened = []
    monkeypatch.setattr(module.webbrowser, "open", lambda url: opened.append(url) or True)
    for url in ("https://example.com", "file:///C:/Windows", "javascript:alert(1)", "https://aistudio.google.com/apikey?x", ""):
        assert api.open_external_url(url) == {"ok": False}
    assert api.open_external_url("https://aistudio.google.com/apikey") == {"ok": True} and len(opened) == 1


def test_only_the_page_of_a_known_story_is_opened(app, api, monkeypatch):
    opened = []
    monkeypatch.setattr(module.webbrowser, "open", lambda url: opened.append(url) or True)
    news = app.engine.macro_commander
    news.stories = [Story("Outlet", "crypto", title, time.time(), link=link) for title, link in (("One", "https://example.com/one"), ("Two", ""), ("Three", "file:///C:/Windows"))]
    assert [api.open_story(s.id)["ok"] for s in news.stories] == [True, False, False] and not api.open_story("https://example.com")["ok"]
    assert opened == ["https://example.com/one"]


def test_the_terms_that_ship_are_shown(api):
    for name, words in (("privacy", "Gemini"), ("terms", "virtual"), ("licenses", "MIT")):
        assert words in api.get_legal_doc(name)["content"]
    assert api.get_legal_doc("readme")["ok"] is False
    assert "隱私權政策" in api.get_legal_doc("privacy", "zh-Hant")["content"]
    assert "服务条款" in api.get_legal_doc("terms", "zh-Hans")["content"]
    assert api.get_legal_doc("licenses", "zh-Hant") == api.get_legal_doc("licenses") == api.get_legal_doc("licenses", "../../secrets")  # licences stay as they were written


# --- Languages ------------------------------------------------------------------------------------


def test_the_news_follow_the_language_of_the_page(app, api, monkeypatch):
    news, asked = app.engine.macro_commander, []
    news.stories = [Story("Outlet", "crypto", "Ether rises", time.time())]
    app.engine.llm_client.online = True

    def ask(system, question, max_tokens, timeout=60.0):
        asked.append(question)
        return {"events": [{"index": 1, "headline": "以太坊上漲", "summary": "價格走高。"}]}

    monkeypatch.setattr(app.engine.llm_client, "ask", ask)
    assert api.save_look({"language": "zh-Hant"}) == {"ok": True}
    for _ in range(200):
        if api.get_state()["events"][0]["headline"] == "以太坊上漲":
            break
        time.sleep(0.01)
    assert api.get_state()["events"][0]["headline"] == "以太坊上漲"
    api.save_look({"sky": "dark"})  # nothing about the language: nothing is asked
    assert len(asked) == 1
    app.engine.stop()
    later = ArenaDashboard()
    assert later.engine.macro_commander.language == api.get_setup_status()["look"]["language"] == "zh-Hant"
    later.engine.stop()


def test_the_language_chosen_in_the_setup_window_is_taken_over_once(monkeypatch, tmp_path):
    note = tmp_path / "setup" / "language.txt"
    note.parent.mkdir()
    monkeypatch.setattr(module.paths, "setup_language", lambda: note)
    for chosen, language in (("zh-Hans", "zh-Hans"), (None, "zh-Hans"), ("zh-Hant\n", "zh-Hant"), ("klingon", "zh-Hant")):
        if chosen:
            note.write_text(chosen, encoding="utf-8")
        app = ArenaDashboard()
        app.engine.stop()
        assert app.config_manager.get_look()["language"] == language and not note.exists(), chosen


# --- Setting up ----------------------------------------------------------------------------------


def test_a_key_is_stored_only_after_google_accepted_it(app, api, monkeypatch):
    status = api.get_setup_status()
    assert not status["onboarding_completed"] and not status["gemini_key_configured"]
    monkeypatch.setattr(app.engine.llm_client, "check", lambda key: (False, "Google does not accept this key"))
    assert api.save_key(KEY) == {"ok": False, "error": "Google does not accept this key"}
    assert not api.get_setup_status()["onboarding_completed"] and not hasattr(app.engine, "started")
    monkeypatch.setattr(app.engine.llm_client, "check", lambda key: (True, ""))
    assert api.save_key(f" {KEY}\n")["ok"]
    status = api.get_setup_status()
    assert status["onboarding_completed"] and status["gemini_key_configured"] and KEY not in json.dumps(status)
    assert app.engine.llm_client.api_key == KEY and app.engine.started and api.get_state()["ai"]["online"]


def test_the_stored_key_can_be_tested(app, api, monkeypatch):
    app.config_manager.set_gemini_api_key(KEY)
    app.engine.llm_client.use(api_key=KEY)
    answers = [(False, "Google does not accept this key"), (True, "")]
    monkeypatch.setattr(app.engine.llm_client, "check", lambda key=None: answers.pop(0))
    assert api.test_key() == {"ok": False, "error": "Google does not accept this key"} and api.get_state()["ai"]["trouble"] == "connection"
    assert api.test_key() == {"ok": True} and api.get_state()["ai"]["online"] and api.get_state()["ai"]["trouble"] == ""


def test_only_what_can_be_a_key_leaves_the_clipboard(api, monkeypatch):
    for copied, key in ((f"  '{KEY}'\r\n", KEY), ("", None), ("my secret password, which is no key", None), ("短", None), ("x" * 201, None)):
        monkeypatch.setattr(module.clipboard, "text", lambda copied=copied: copied)
        answer = api.paste_key()
        assert answer == ({"ok": True, "key": KEY} if key else {"ok": False, "error": "There is no key to paste. Copy it first"}), copied
        assert key or heard(answer["error"])


def test_a_key_that_cannot_be_encrypted_does_not_start_the_app(app, api, monkeypatch):
    monkeypatch.setattr(app.engine.llm_client, "check", lambda key: (True, ""))
    monkeypatch.setattr(app.config_manager, "set_gemini_api_key", lambda key: {"ok": False, "error": "Windows could not encrypt the key, so it was not saved. Try again"})
    assert "encrypt" in api.save_key(KEY)["error"] and not hasattr(app.engine, "started") and app.engine.llm_client.api_key == ""


def test_the_app_works_without_a_key(app, api):
    assert api.continue_without_key() == {"status": "ok", "ok": True, "skip_ai_mode": True}
    assert app.engine.started and api.get_setup_status()["onboarding_completed"] and not api.get_setup_status()["gemini_key_configured"]


def test_the_key_can_be_removed_while_the_app_runs(app, api):
    app.config_manager.set_gemini_api_key(KEY)
    app.engine.llm_client.use(api_key=KEY)
    assert api.remove_api_key() == {"ok": True, "gemini_key_configured": False}
    assert app.engine.llm_client.api_key == "" and not api.get_state()["ai"]["online"]


def test_another_model_is_used_at_once_and_kept(app, api):
    assert api.update_ai_preferences(model="gemini-of-my-dreams") == {"ok": False, "error": "Unknown model: gemini-of-my-dreams"}
    assert api.update_ai_preferences(model=ALLOWED_GEMINI_MODELS[1], load_ahead=False) == {"ok": True, "gemini_model": ALLOWED_GEMINI_MODELS[1], "load_articles_ahead": False}
    assert app.engine.llm_client.model == ALLOWED_GEMINI_MODELS[1] and not api.get_state()["load_articles_ahead"]
    app.engine.stop()
    later = ArenaDashboard()
    assert later.engine.llm_client.model == ALLOWED_GEMINI_MODELS[1] and not later.engine.load_articles_ahead
    later.engine.stop()


# --- The export ---------------------------------------------------------------------------------------


def test_the_export_has_every_trade_there_ever_was(app, api, trading, tmp_path):
    open_all(trading, 3000, 1_800_000_000.0)
    trading._close_position(trading.bot("comp_agg"), 1_800_000_060.0)
    trading._save_fills()
    trading.fill_records = []
    app.window.chosen = (str(tmp_path / "trades.csv"),)
    assert api.export_trade_journal() == {"ok": True, "path": str(tmp_path / "trades.csv"), "count": 6}
    rows = list(csv.DictReader(open(tmp_path / "trades.csv", encoding="utf-8", newline="")))
    assert [r["seat"] for r in rows[:2]] == ["Aggressive", "Conservative"] and rows[-1]["trade"] == "CLOSE LONG" and float(rows[-1]["result_usd"]) < 0
    assert rows[0]["result_usd"] == "" and rows[0]["time"].startswith("20")


def test_an_export_can_be_cancelled_or_fail(app, api, tmp_path):
    assert api.export_trade_journal("CSV 檔案") == {"ok": False, "cancelled": True} and app.window.kinds == [("CSV 檔案", "*.csv")]
    app.window.chosen = str(tmp_path)  # a folder
    answer = api.export_trade_journal()
    assert answer["ok"] is False and answer["error"]


# --- Deleting everything ---------------------------------------------------------------------------------


def test_deleting_everything_starts_from_zero(app, api, trading):
    app.config_manager.set_gemini_api_key(KEY)
    api.save_look({"compete": True})
    open_all(trading, 3000, time.time())
    trading._save_fills()
    trading.save_session_state()
    logs, old = paths.log_dir(), paths.saved_files() / "memory"
    for file in (logs / "tradebot0.log.3", logs / "omniroute_daemon.log", old / "arena_history.json"):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("old", encoding="utf-8")
    before = app.engine
    answer = api.delete_all_local_data()
    assert answer == {"ok": True, "gemini_key_configured": False, "message": "All data and the API key are gone from this PC."}
    assert app.engine is not before and app.engine.broker.last_seq == 0 and app.engine.you.portfolio.total_equity == D("100000.00")
    assert not (logs / "tradebot0.log.3").exists() and not (logs / "omniroute_daemon.log").exists() and not (old / "arena_history.json").exists()
    assert not api.get_setup_status()["onboarding_completed"] and app.window_cache.unwanted
    assert before.save_session_state() is False  # the old arena cannot bring anything back


def test_what_could_not_be_deleted_is_named(app, api, monkeypatch):
    app.config_manager.set_gemini_api_key(KEY)
    monkeypatch.setattr(module.time, "sleep", lambda _: None)
    unlink = module.Path.unlink

    def stubborn(self, missing_ok=False):
        if self.name == "system_config.json":
            raise PermissionError("in use")
        unlink(self, missing_ok)

    monkeypatch.setattr(module.Path, "unlink", stubborn)
    answer = api.delete_all_local_data()
    assert answer["ok"] is False and answer["failed"] == ["system_config.json"] and answer["gemini_key_configured"]
    assert "Your saved API key may still be on this PC" in answer["message"] and heard(answer["message"])
    assert heard("Could not delete: tradebot0.log. Close any program that uses these files, then try again.")


# --- Leaving -------------------------------------------------------------------------------------------------


def leave(app, save):
    app._bridge.shutdown(save)
    assert app.window.destroyed.wait(5.0)


def test_leaving_can_save(app, api, trading):
    api.place_order({"side": 1, "qty": 2, "stop": 2900})
    api.save_look({"compete": True})
    leave(app, save=True)
    later = ArenaDashboard()
    assert later.engine.you.portfolio.position_qty == D("2.0000") and later.config_manager.get_look()["compete"]
    later.engine.stop()


def test_leaving_without_saving_takes_everything_back(app, api, trading):
    """Also what was saved every minute, and that the user joined the bots."""
    api.place_order({"side": 1, "qty": 2})
    trading.save_session_state()
    api.save_look({"compete": True, "sky": "dark"})
    leave(app, save=False)
    later = ArenaDashboard()
    assert later.engine.you.portfolio.total_equity == D("100000.00") and not later.engine.you.portfolio.direction
    assert later.config_manager.get_look()["compete"] is False and later.config_manager.get_look()["sky"] == "dark"
    later.engine.stop()


def test_leaving_without_saving_after_deleting_everything_leaves_no_settings(app, api):
    api.delete_all_local_data()
    app.window = Window()
    leave(app, save=False)
    assert not app.config_manager.config_file.exists()


def test_full_screen_leaves_the_window_as_it_was(app, api, monkeypatch):
    """pywebview alone would leave a maximized window as a plain one of the same size, which its button cannot make smaller."""
    steps, native = [], SimpleNamespace(Handle=SimpleNamespace(ToInt32=lambda: 77), is_fullscreen=False)

    def toggle():
        native.is_fullscreen = not native.is_fullscreen
        steps.append("all of the screen" if native.is_fullscreen else "plain window")

    app.window.native, app.window.toggle_fullscreen = native, toggle
    monkeypatch.setattr(module.window_size, "placement", lambda handle: steps.append(f"look at {handle}") or "maximized")
    monkeypatch.setattr(module.window_size, "put_back", lambda handle, before: steps.append(f"{handle} is {before} again"))
    api.toggle_fullscreen()
    api.toggle_fullscreen()
    assert steps == ["look at 77", "all of the screen", "plain window", "77 is maximized again"]


def test_the_window_asks_first_and_closes_at_the_second_try(app, trading):
    assert app._on_closing() is False
    for _ in range(100):
        if app.window.scripts:
            break
        time.sleep(0.01)
    assert app.window.scripts == ["window.promptShutdownSave()"] and not app.window.destroyed.is_set()
    app._bridge.cancel_shutdown_prompt()
    assert app._on_closing() is False and not app.window.destroyed.is_set()  # asks again
    assert app._on_closing() is False and app.window.destroyed.wait(5.0)  # a second time while it asks: the user means it
    assert app._on_closing() is True


def test_leaving_twice_leaves_once(app, monkeypatch):
    calls = []
    monkeypatch.setattr(app, "_leave", calls.append)
    app.leave(True)
    app.leave(False)
    time.sleep(0.05)
    assert calls == [True]


def test_an_error_while_leaving_does_not_keep_the_window_open(app, monkeypatch):
    monkeypatch.setattr(app.engine, "save_session_state", lambda: 1 / 0)
    leave(app, save=True)


# --- The log ------------------------------------------------------------------------------------------------------


@pytest.fixture
def root_log():
    """Puts pytest's own handlers back afterwards."""
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    yield root
    for handler in root.handlers:
        if handler not in before:
            handler.close()
    root.handlers[:], root.level = before, level


def test_the_log_goes_to_a_file_and_survives_a_folder_that_cannot_be_used(root_log, tmp_path, monkeypatch):
    from src.logging_setup import LOG_FILENAME, configure_logging

    assert configure_logging(tmp_path / "logs") == tmp_path / "logs"
    logging.getLogger("x").warning("價格 written down")
    assert "價格 written down" in (tmp_path / "logs" / LOG_FILENAME).read_text(encoding="utf-8")
    (tmp_path / "blocked").write_text("a file where the folder should be")
    monkeypatch.setattr("sys.stdout", None)  # the installed app has no console
    configure_logging(tmp_path / "blocked")
    logging.getLogger("x").warning("goes nowhere")


def test_a_log_that_cannot_be_replaced_goes_on(root_log, tmp_path):
    from src.logging_setup import _PatientFileHandler

    handler = _PatientFileHandler(tmp_path / "log", maxBytes=50, backupCount=1, encoding="utf-8")
    with open(tmp_path / "log", encoding="utf-8"):  # another program has it open, so Windows refuses to rename it
        for i in range(5):
            handler.emit(logging.LogRecord("x", logging.INFO, "", 0, f"line {i} " + "." * 30, None, None))
    handler.close()
    assert (tmp_path / "log").read_text(encoding="utf-8").count("line") == 5


def test_where_things_are_saved(monkeypatch, tmp_path):
    monkeypatch.delenv(paths.DATA_DIR_ENV)
    assert paths.data_dir() == paths.PROJECT / "data" and paths.log_dir() == paths.PROJECT / "data" / "logs"
    monkeypatch.setattr("sys.frozen", True, raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert paths.data_dir() == tmp_path / "TradeBot0" / "data" and paths.log_dir() == tmp_path / "TradeBot0" / "logs"


def test_a_missing_part_of_the_page_does_not_name_the_folder(caplog):
    assert module._load_asset("nothing.html") == "" and str(paths.PROJECT) not in caplog.text


def test_a_short_is_covered_and_a_long_sold(trading):
    trading.trade_by_hand("open", order={"side": -1, "qty": 1})
    trading.trade_by_hand("close", percent=100)
    fill = trading.fill_records[-1]
    assert (fill.side, fill.action_label) == (OrderSide.BUY, "COVER SHORT")
