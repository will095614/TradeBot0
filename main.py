"""Starts TradeBot0.

    main.py                    the app
    main.py --cli              a backtest of the five bots on the past month, in the console
    main.py --cli --evolve 3   the same over 95 days and three generations
    main.py --self-test        checks that the packaged app is complete, without opening a window
"""
from __future__ import annotations

import logging
import sys
import threading

from src.logging_setup import configure_logging

configure_logging()  # first, so that trouble with the other imports is written down too
logger = logging.getLogger("TradeBot0")


def load_window_toolkit() -> None:
    """Loads .NET and the parts of it that windows are made of."""
    try:
        import webview.platforms.winforms  # noqa: F401
    except Exception as e:
        logger.warning("The window toolkit did not load: %s", e)  # pywebview tries again and says more


if __name__ == "__main__" and len(sys.argv) == 1:
    # Takes most of a second, nearly all of it outside Python: time enough for the other imports meanwhile.
    threading.Thread(target=load_window_toolkit, daemon=True, name="WindowToolkit").start()

from src import single_instance  # noqa: E402
from src.gui import dashboard  # noqa: E402

APP_ID = "TradeBot0.QuantArena"  # the shortcuts carry the same, so that the taskbar shows one button
WEBVIEW2_PAGE = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
WEBVIEW2_KEYS = [
    rf"SOFTWARE\{node}Microsoft\EdgeUpdate\Clients\{{{product}}}"
    for product in ("F3017226-FE2A-4295-8BDF-00C3A9A7E4C5", "2CD8A007-E189-40E2-A670-D1E4E374AD5B")
    for node in ("WOW6432Node\\", "")
]


def has_webview2() -> bool:
    """Whether Microsoft Edge WebView2, which draws the window, is on this PC."""
    import winreg

    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for path in WEBVIEW2_KEYS:
            try:
                with winreg.OpenKey(root, path) as key:
                    if winreg.QueryValueEx(key, "pv")[0] not in ("", "0.0.0.0"):
                        return True
            except OSError:
                continue
    return False


def ask_for_webview2() -> None:
    """Offers the download page of Microsoft."""
    import ctypes
    import webbrowser

    question = "TradeBot0 needs the Microsoft Edge WebView2 Runtime to show its window, and this PC does not have it.\n\nOpen Microsoft's download page now?"
    if ctypes.windll.user32.MessageBoxW(0, question, "TradeBot0", 0x04 | 0x30) == 6:  # Yes and No, exclamation mark; 6: Yes
        webbrowser.open(WEBVIEW2_PAGE)


def self_test() -> None:
    """Loads everything the app needs and builds its first state."""
    import json
    import sqlite3  # noqa: F401
    import ssl  # noqa: F401

    import webview  # noqa: F401

    app = dashboard.ArenaDashboard()
    try:
        assert "<script>" in dashboard.HTML_TEMPLATE and "data:font/woff2" in dashboard.HTML_TEMPLATE, "the page is not complete"
        assert (dashboard._ASSETS_DIR / "app_icon.ico").is_file(), "the icon is missing"
        assert app._bridge.get_legal_doc("terms")["ok"], "the terms are missing"
        json.dumps(app.engine.state, allow_nan=False)
        print("SELF_TEST_OK")
    finally:
        app.engine.stop()


def run_backtest() -> None:
    from src.data.timemachine import run

    after = sys.argv[sys.argv.index("--evolve") + 1:] if "--evolve" in sys.argv else None
    run(generations=1 if after is None else int(after[0]) if after and after[0].isdigit() else 3)


def main() -> None:
    if "--self-test" in sys.argv or "--cli" in sys.argv:
        dashboard.close_native_splash()
        return self_test() if "--self-test" in sys.argv else run_backtest()
    if not single_instance.claim():
        dashboard.close_native_splash()
        logger.info("TradeBot0 is already running; showing its window")
        single_instance.bring_to_front()
        return None
    if not has_webview2():
        dashboard.close_native_splash()
        return ask_for_webview2()
    import ctypes

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    try:
        dashboard.ArenaDashboard().run()
    except Exception:
        logger.exception("TradeBot0 ended with an error")
        raise
    return None


if __name__ == "__main__":
    main()
