"""src/app_paths.py - Central storage directory resolution for TradeBot0.

Consolidates all runtime paths (SQLite DB, system_config.json, logs, memory
reports/history, and exports) into a single resolver so Android (Chaquopy),
frozen Windows builds, and source checkouts never diverge or write into
read-only bundle directories.
"""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path
from typing import Optional, Union

_LOCK = threading.RLock()
_BASE_DIR_OVERRIDE: Optional[Path] = None

ENV_DATA_DIR = "TRADEBOT0_DATA_DIR"
ENV_MEMORY_DIR = "ARENA_MEMORY_DIR"


def set_base_dir(path: Optional[Union[str, Path]]) -> Optional[Path]:
    """Sets or clears an explicit runtime base directory override."""
    global _BASE_DIR_OVERRIDE
    with _LOCK:
        if path is None or str(path).strip() == "":
            _BASE_DIR_OVERRIDE = None
        else:
            _BASE_DIR_OVERRIDE = Path(str(path).strip())
        return _BASE_DIR_OVERRIDE


def has_explicit_base_dir() -> bool:
    """True when a base dir override, TRADEBOT0_DATA_DIR env, or frozen exe is active."""
    with _LOCK:
        if _BASE_DIR_OVERRIDE is not None:
            return True
    if os.environ.get(ENV_DATA_DIR, "").strip():
        return True
    return bool(getattr(sys, "frozen", False))


def get_base_dir() -> Path:
    """Resolves the root writable TradeBot0 application directory."""
    with _LOCK:
        if _BASE_DIR_OVERRIDE is not None:
            return _BASE_DIR_OVERRIDE
    env_dir = os.environ.get(ENV_DATA_DIR, "").strip()
    if env_dir:
        return Path(env_dir)
    if getattr(sys, "frozen", False):
        appdata = os.environ.get("APPDATA")
        return (Path(appdata) / "TradeBot0") if appdata else (Path.home() / ".tradebot0")
    return Path(__file__).resolve().parent.parent


def get_data_dir() -> Path:
    """Directory for arena_history.db and system_config.json."""
    return get_base_dir() / "data"


def get_memory_dir() -> Path:
    """Directory for evolution history and post-mortem reports."""
    env_mem = os.environ.get(ENV_MEMORY_DIR, "").strip()
    if env_mem:
        return Path(env_mem)
    return get_base_dir() / "memory"


def get_log_dir() -> Path:
    """Directory for rotating log files."""
    if has_explicit_base_dir():
        return get_base_dir() / "logs"
    return get_data_dir() / "logs"


def get_exports_dir() -> Path:
    """Directory for exported trade journals and debug log archives."""
    return get_base_dir() / "exports"
