"""The app's window: shows the page, answers its calls, and ends everything in good order."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
import base64
import csv
import logging
import re
import shutil
import sys
import threading
import time
import webbrowser

from src import paths
from src.data.live_engine import LiveArenaEngine
from src.gui import clipboard, window_size
from src.gui.window_cache import WindowCache
from src.intelligence.config_manager import ALLOWED_GEMINI_MODELS, LANGUAGES, ConfigManager, clean_key
from src.intelligence.gemini_client import GeminiClient
from src.intelligence.material import safe_link
from src.logging_setup import LOG_FILENAME, configure_logging
from src.paths import log_dir as get_log_dir
from src.single_instance import bring_to_front
from src.version import APP_VERSION

logger = logging.getLogger(__name__)

WINDOW_TITLE = f"TradeBot0 {APP_VERSION}"
LINKS = {"https://aistudio.google.com/apikey", "https://github.com/will095614/TradeBot0/issues"}  # nothing else is opened
DOCS = {"privacy": "PRIVACY.md", "terms": "TERMS.md", "licenses": "THIRD_PARTY_LICENSES.md"}

# --- The page --------------------------------------------------------------------------------

_ASSETS_DIR = paths.bundled("src", "gui", "assets")


def _load_asset(filename: str) -> str:
    try:
        return (_ASSETS_DIR / filename).read_text(encoding="utf-8")
    except OSError:
        logger.error("A part of the page is missing: %s", filename)
        return ""


def _load_font(filename: str) -> str:
    """A font file as base64. Empty when it is missing: the page then uses the font of Windows."""
    try:
        return base64.b64encode((_ASSETS_DIR / filename).read_bytes()).decode("ascii")
    except OSError:
        logger.error("A font is missing: %s", filename)
        return ""


def _build_html_template() -> str:
    """The page as one text: index.html with its style sheets, scripts and font written into it."""
    html = _load_asset("index.html")
    html = re.sub(r'<link rel="stylesheet" href="(.+?)">', lambda m: f"<style>\n{_load_asset(m[1])}</style>", html)
    html = re.sub(r'<script src="(.+?)"></script>', lambda m: f"<script>\n{_load_asset(m[1])}</script>", html)
    return re.sub(r"url\(([\w-]+\.woff2)\)", lambda m: f"url(data:font/woff2;base64,{_load_font(m[1])})", html)


HTML_TEMPLATE = _build_html_template()


def close_native_splash() -> None:
    """Takes away the picture that Windows shows while Python starts. Only the packaged app has one."""
    try:
        import pyi_splash  # type: ignore[import-not-found]

        pyi_splash.close()
    except Exception:
        pass


# --- What the page can call ----------------------------------------------------------------------


class _ArenaBridgeApi:
    """Every method without an underscore can be called from JavaScript. When one fails, the page gets nothing."""

    def __init__(self, dashboard: ArenaDashboard) -> None:
        self._dashboard = dashboard

    @property
    def _engine(self) -> LiveArenaEngine:
        return self._dashboard.engine

    # State. The page asks once a second and gets what changed; every action answers with all of it.

    def get_state(self) -> Dict[str, Any]:
        return self._engine.state

    def get_state_delta(self, force_full: bool = False) -> Dict[str, Any]:
        return self._engine.view.delta(self._engine.state, force_full)

    def start_live_trading(self) -> Dict[str, Any]:
        self._engine.start_live_trading()
        return self._engine.state

    def toggle_pause(self) -> Dict[str, Any]:
        self._engine.toggle_pause()
        return self._engine.state

    def reset_arena(self) -> Dict[str, Any]:
        self._engine.reset_accounts()
        return self._engine.state

    # Evolution

    def evolve_now(self) -> Dict[str, Any]:
        self._engine.evolve_now()
        return self._engine.state

    def toggle_auto_evolve(self) -> Dict[str, Any]:
        self._engine.toggle_auto_evolve()
        return self._engine.state

    def set_evolve_interval(self, seconds: int) -> Dict[str, Any]:
        self._engine.set_auto_evolve_interval(seconds)
        return self._engine.state

    # The user's own seat

    def _by_hand(self, action: str, **details: Any) -> Dict[str, Any]:
        result = self._engine.trade_by_hand(action, **details)
        return {**result, "state": self._engine.state} if result["ok"] else result

    def place_order(self, order: Dict[str, Any]) -> Dict[str, Any]:
        """Opens a position or places a limit order: side, qty, leverage, limit, stop, target."""
        return self._by_hand("open", order=order)

    def cancel_order(self) -> Dict[str, Any]:
        return self._by_hand("cancel")

    def move_levels(self, stop: Any = None, target: Any = None) -> Dict[str, Any]:
        """Moves the stop and target of the open position. None removes one."""
        return self._by_hand("levels", stop=stop, target=target)

    def close_position(self, percent: Any = 100) -> Dict[str, Any]:
        return self._by_hand("close", percent=percent)

    def export_trade_journal(self, kind: str = "CSV files") -> Dict[str, Any]:
        """Saves every trade there ever was as a CSV file, where the user wants it. kind: what such files are called."""
        import webview

        name = f"tradebot0_trades_{time.strftime('%Y%m%d_%H%M%S')}.csv"
        chosen = self._dashboard.window.create_file_dialog(webview.FileDialog.SAVE, save_filename=name, file_types=(f"{kind} (*.csv)",))
        if not chosen:
            return {"ok": False, "cancelled": True}
        target = Path(chosen if isinstance(chosen, str) else chosen[0])
        header, rows = self._engine.storage.journal()
        try:
            with open(target, "w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(header)
                writer.writerows(rows)
        except OSError as e:
            return {"ok": False, "error": e.strerror or "Windows does not let TradeBot0 write there"}
        return {"ok": True, "path": str(target), "count": len(rows)}

    # News

    def refresh_intel_digest(self) -> Dict[str, Any]:
        self._engine.refresh_news()
        return self._engine.state

    def get_event_article(self, story_id: str) -> Dict[str, Any]:
        return self._engine.macro_commander.get_event_article(story_id)

    def get_event_article_progress(self, story_id: str) -> Dict[str, Any]:
        return self._engine.macro_commander.get_event_article_progress(story_id)

    def open_story(self, story_id: str) -> Dict[str, Any]:
        """Opens the page of a story in the browser. The page of the app names the story, never an address."""
        link = safe_link(self._engine.macro_commander.link_of(story_id))
        return {"ok": bool(link) and webbrowser.open(link)}

    # Settings and first start

    def get_setup_status(self) -> Dict[str, Any]:
        """The first thing the page asks for."""
        self._dashboard.window_cache.page_is_up()
        config = self._dashboard.config_manager
        return {
            "status": "ok",
            "onboarding_completed": config.is_set_up(),
            "gemini_key_configured": bool(config.get_gemini_api_key()),
            "gemini_model": config.get_gemini_model(),
            "load_articles_ahead": config.loads_articles_ahead(),
            "look": config.get_look(),
            "version": APP_VERSION,
        }

    def save_look(self, changes: Dict[str, Any]) -> Dict[str, Any]:
        """Keeps the user's display choices for the next start. The news go on in the language that was chosen."""
        config = self._dashboard.config_manager
        saved, language = config.save_look(changes), config.get_look()["language"]
        if language != self._engine.macro_commander.language:
            self._engine.speak(language)
        return {"ok": saved}

    def paste_key(self) -> Dict[str, Any]:
        """What was copied last, if it can be a key. Anything else stays where it is: the page never sees it."""
        key = clean_key(clipboard.text())
        return {"ok": True, "key": key} if re.fullmatch(r"[!-~]{8,200}", key) else {"ok": False, "error": "There is no key to paste. Copy it first"}

    def test_key(self) -> Dict[str, Any]:
        """Asks Google whether the stored key still works."""
        works, reason = self._engine.llm_client.try_key()
        self._engine.publish()
        return {"ok": True} if works else {"ok": False, "error": reason}

    def save_key(self, key: str) -> Dict[str, Any]:
        """Asks Google whether a key works. Only then it is encrypted, stored and used."""
        config, client = self._dashboard.config_manager, self._engine.llm_client
        works, reason = client.check(key)
        saved = config.set_gemini_api_key(key) if works else {"ok": False, "error": reason}
        if saved["ok"]:
            config.save_config({"has_completed_onboarding": True})
            self._engine.update_gemini_api_key(config.get_gemini_api_key())
            client.online = True
            self._engine.publish()
            self._dashboard.start_engine_if_needed()
        return saved

    def continue_without_key(self) -> Dict[str, Any]:
        """Ends the first start. The bots then trade on prices alone."""
        if not self._dashboard.config_manager.save_config({"has_completed_onboarding": True}):
            return {"status": "error", "ok": False, "error": "This could not be saved. Try again"}
        self._dashboard.start_engine_if_needed()
        return {"status": "ok", "ok": True, "skip_ai_mode": True}

    def remove_api_key(self) -> Dict[str, Any]:
        """Takes the key off this PC and out of the running app."""
        saved = self._dashboard.config_manager.set_gemini_api_key("")
        if saved["ok"]:
            self._engine.update_gemini_api_key("")
            self._engine.publish()
        return {**saved, "gemini_key_configured": bool(self._dashboard.config_manager.get_gemini_api_key())}

    def update_ai_preferences(self, model: Optional[str] = None, load_ahead: Optional[bool] = None) -> Dict[str, Any]:
        """Uses and stores another Gemini model, or whether articles are loaded ahead of time."""
        config = self._dashboard.config_manager
        updates: Dict[str, Any] = {}
        if model is not None:
            if model not in ALLOWED_GEMINI_MODELS:
                return {"ok": False, "error": f"Unknown model: {model}"}
            updates["gemini_model"] = model
        if load_ahead is not None:
            updates["load_articles_ahead"] = bool(load_ahead)
        if not config.save_config(updates):
            return {"ok": False, "error": "The settings could not be saved. Try again"}
        if model is not None:
            self._engine.llm_client.use(model=model)
        self._engine.load_articles_ahead = config.loads_articles_ahead()
        self._engine.publish()
        return {"ok": True, "gemini_model": config.get_gemini_model(), "load_articles_ahead": self._engine.load_articles_ahead}

    def delete_all_local_data(self) -> Dict[str, Any]:
        """Deletes everything the app has saved and starts from zero. ok is only true when nothing was left behind."""
        self._dashboard.window_cache.unwanted = True  # in use now; deleted when the window closes
        left = self._dashboard.wipe_all_local_data()
        has_key = bool(self._dashboard.config_manager.get_gemini_api_key())
        if not left:
            return {"ok": True, "gemini_key_configured": has_key, "message": "All data and the API key are gone from this PC."}
        key = " Your saved API key may still be on this PC." if self._dashboard.config_manager.config_file.name in left else ""
        return {
            "ok": False,
            "gemini_key_configured": has_key,
            "failed": left,
            "message": f"Could not delete: {', '.join(left)}.{key} Close any program that uses these files, then try again.",
        }

    def get_legal_doc(self, name: str, language: str = "en") -> Dict[str, Any]:
        """The privacy policy, the terms or the licences, as they ship with the app, in this language if they are there."""
        if name not in DOCS:
            return {"ok": False, "error": f"Unknown document: {name}"}
        original = paths.bundled(DOCS[name])
        translated = paths.bundled("translations", f"{original.stem}.{language}.md") if language in LANGUAGES else original
        return {"ok": True, "content": (translated if translated.is_file() else original).read_text(encoding="utf-8")}

    def open_external_url(self, url: str) -> Dict[str, Any]:
        return {"ok": url in LINKS and webbrowser.open(url)}

    # The window

    def toggle_fullscreen(self) -> None:
        self._dashboard.toggle_fullscreen()

    def cancel_shutdown_prompt(self) -> None:
        self._dashboard.asked_to_close = False

    def shutdown(self, save_progress: bool = True) -> None:
        self._dashboard.leave(save_progress)


# --- The app -----------------------------------------------------------------------------------------


def _delete(files: Iterable[Path]) -> List[str]:
    """Deletes files, patiently when another program has one open. Returns the names of those still there."""
    left = []
    for file in files:
        for attempt in range(4):
            try:
                file.unlink(missing_ok=True)
                break
            except OSError as e:
                if attempt == 3:
                    logger.warning("Could not delete %s: %s", file.name, type(e).__name__)
                    left.append(file.name)
                time.sleep(0.05 * (attempt + 1))
    return left


class ArenaDashboard:
    """The settings, the engine and the window of one run."""

    def __init__(self) -> None:
        self.config_manager = ConfigManager()
        self._take_over_language()
        self.engine = self._new_engine()
        self.window: Any = None
        self.window_cache = WindowCache(paths.window_cache_dir())
        self._before_full_screen: Optional[window_size.Placement] = None
        self.asked_to_close = False  # the page shows the question whether to save
        self._leaving = False
        self._lock = threading.Lock()
        self._joined_before = self._joined()
        self._bridge = _ArenaBridgeApi(self)

    def _new_engine(self) -> LiveArenaEngine:
        config = self.config_manager
        engine = LiveArenaEngine(client=GeminiClient(config.get_gemini_api_key(), config.get_gemini_model()))
        engine.load_articles_ahead = config.loads_articles_ahead()
        engine.macro_commander.speak(config.get_look()["language"])
        return engine

    def _take_over_language(self) -> None:
        """The setup window leaves a note with the language that was chosen there. It counts once: later on, Settings decides."""
        note = paths.setup_language()
        if note is not None and note.is_file():
            try:
                self.config_manager.save_look({"language": note.read_text(encoding="utf-8").strip()})
                note.unlink()
            except (OSError, ValueError) as e:
                logger.warning("The language chosen in the setup window was not taken over: %s", type(e).__name__)

    def start_engine_if_needed(self) -> None:
        if not self.engine.running:
            self.engine.start_live_loop()

    # --- Deleting everything --------------------------------------------------------------------

    def _saved_files(self) -> List[Path]:
        database, logs, old = self.engine.storage.db_path, get_log_dir(), paths.saved_files() / "memory"
        return [
            self.config_manager.config_file,
            *(database.with_name(database.name + ending) for ending in ("", "-wal", "-shm")),
            *logs.glob(LOG_FILENAME + "*"),
            old / "arena_history.json", old / "arena_report.md", logs / "omniroute_daemon.log",  # of versions before 4.0
        ]

    def wipe_all_local_data(self) -> List[str]:
        """Deletes the key, settings, database, logs and exports, then goes on with a new arena. Returns what is left."""
        with self._lock:
            self.engine.stop()
            root = logging.getLogger()
            for handler in list(root.handlers):
                if isinstance(handler, logging.FileHandler):
                    handler.close()
                    root.removeHandler(handler)
            left = _delete(self._saved_files())
            exports = self.config_manager.data_dir / "exports"
            shutil.rmtree(exports, ignore_errors=True)
            left += ["exports"] if exports.exists() else []
            self._joined_before = self._joined()
            configure_logging(get_log_dir())
            self.engine = self._new_engine()  # it starts when the user has set the app up again
        return left

    # --- Leaving ----------------------------------------------------------------------------------

    def _joined(self) -> Dict[str, bool]:
        """Whether the user has joined the bots, and is ranked among them."""
        look = self.config_manager.get_look()
        return {name: look[name] for name in ("compete", "seated")}

    def take_back_joining(self) -> None:
        """Leaving without saving: whether the user has joined the bots goes back to how it was at the start.

        Writes only when it differs, so that nothing is left behind after all local data was deleted.
        """
        if self._joined() != self._joined_before:
            self.config_manager.save_look(self._joined_before)

    def leave(self, save: bool) -> None:
        """Ends the app, on a thread of its own: the page gets its answer before its window is gone."""
        with self._lock:
            if self._leaving:
                return
            self._leaving = True
        threading.Thread(target=self._leave, args=(save,), daemon=True, name="Leaving").start()

    def _leave(self, save: bool) -> None:
        logger.info("Closing, %s", "saving the session" if save else "without saving")
        try:
            if save:
                self.engine.save_session_state()  # at once, in case Windows is shutting down
            self.engine.stop(save)  # and once more, when nothing moves any longer
            if not save:
                self.engine.discard_session_progress()
                self.take_back_joining()
        except Exception:
            logger.exception("Closing did not go as planned")
        if self.window is not None:
            self.window.destroy()

    def _on_closing(self) -> bool:
        """The user closes the window. The page asks whether to save; whoever closes it again meanwhile wants to."""
        if self._leaving:
            return True
        if self.asked_to_close:
            self.leave(save=True)
        else:
            self.asked_to_close = True
            # Not from this thread: the window waits for it, and the page could not answer.
            threading.Thread(target=self.window.evaluate_js, args=("window.promptShutdownSave()",), daemon=True).start()
        return False

    # --- The window --------------------------------------------------------------------------------

    def _on_shown(self) -> None:
        close_native_splash()
        browser = sys.modules.get("webview.platforms.edgechromium")
        if browser is not None:
            self.window_cache.keep(browser)
        self.window.maximize()  # Windows does not always do so by itself
        bring_to_front(WINDOW_TITLE)

    def toggle_fullscreen(self) -> None:
        """The whole screen, and back. pywebview leaves a window that was maximized as a plain one of the same size,
        which its button cannot make smaller, so how the window was is kept here."""
        window, handle = self.window.native, self.window.native.Handle.ToInt32()
        if not window.is_fullscreen:
            self._before_full_screen = window_size.placement(handle)
        self.window.toggle_fullscreen()
        if not window.is_fullscreen and self._before_full_screen is not None:
            window_size.put_back(handle, self._before_full_screen)

    def run(self) -> None:
        """Shows the window and returns when it has closed."""
        import webview

        if self.config_manager.is_set_up():
            self.engine.start_live_loop()
        self.window = webview.create_window(
            WINDOW_TITLE, html=HTML_TEMPLATE, js_api=self._bridge, maximized=True, background_color="#22364A", text_select=True,
            **window_size.that_fits(window_size.room_on_screen()),
        )
        self.window.events.shown += self._on_shown
        self.window.events.closing += self._on_closing
        try:
            webview.start(storage_path=self.window_cache.open(), icon=str(_ASSETS_DIR / "app_icon.ico"))
        finally:
            close_native_splash()
            self.engine.stop()
            self.window_cache.close()
