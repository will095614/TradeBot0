"""Where TradeBot0 keeps its files, and whether it may use the network."""
from __future__ import annotations

import os
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
# Set to a folder, it takes everything the app saves. Tests and experiments use it, so that they never
# touch real settings or trades.
DATA_DIR_ENV = "TRADEBOT0_DATA_DIR"
# Set to 1, nothing is sent or fetched: no prices, no news, no Gemini.
OFFLINE_ENV = "TRADEBOT0_OFFLINE"


def installed() -> bool:
    """True in the packaged app, False when run from source."""
    return bool(getattr(sys, "frozen", False))


def offline() -> bool:
    return os.environ.get(OFFLINE_ENV) == "1"


def saved_files() -> Path:
    """The folder of everything the app saves: %APPDATA%\\TradeBot0, or the project folder when run from source."""
    chosen, profile = os.environ.get(DATA_DIR_ENV), os.environ.get("APPDATA")
    if chosen:
        return Path(chosen)
    if not installed():
        return PROJECT
    return Path(profile) / "TradeBot0" if profile else Path.home() / ".tradebot0"


def data_dir() -> Path:
    """Settings and the database."""
    return saved_files() / "data"


def log_dir() -> Path:
    return saved_files() / "logs" if installed() else data_dir() / "logs"


def window_cache_dir() -> Path | None:
    """What the window's browser engine keeps between two starts. None when run from source, which must not share it."""
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / "TradeBot0" / "window" if sys.platform == "win32" and installed() and base else None


def setup_language() -> Path | None:
    """The note with the language that was chosen in the setup window. None when run from source."""
    return Path(sys.executable).parent / "setup" / "language.txt" if installed() else None


def bundled(*parts: str) -> Path:
    """A file that ships with the app."""
    return Path(getattr(sys, "_MEIPASS", PROJECT)).joinpath(*parts)
