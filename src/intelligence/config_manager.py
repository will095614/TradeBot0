"""The settings file. The Gemini key is in it only in encrypted form.

Windows encrypts it for this user (DPAPI). When that fails, the key is not saved at all; and a key that cannot
be decrypted at the moment is never overwritten by saving something else.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional
import base64
import json
import logging
import math
import os
import re
import sys
import tempfile
import threading
import time

from src import paths

logger = logging.getLogger(__name__)

DPAPI_PREFIX = "dpapi:v1:"
_ENCRYPTED = re.compile(r"^dpapi:(?:v1:)?")  # the version was missing at first

# Offered in Settings. The first is the default; the last is light and made for many small requests, so it
# takes over while the free requests of the chosen one are used up (see GeminiClient).
ALLOWED_GEMINI_MODELS = ("gemini-helium", "gemini-4-hydrogen", "gemini-3.5-flash-lite")
DEFAULT_GEMINI_MODEL, LIGHT_GEMINI_MODEL = ALLOWED_GEMINI_MODELS[0], ALLOWED_GEMINI_MODELS[-1]

DEFAULT_SYSTEM_CONFIG: Dict[str, Any] = {
    "has_completed_onboarding": False,
    "gemini_api_key": "",
    "gemini_model": DEFAULT_GEMINI_MODEL,
    "load_articles_ahead": True,  # until 4.1 it was off and had another name, and was stored without anybody having chosen it
}
# How the page looks and behaves. Only these names are stored, each with the type of its default.
LANGUAGES = ("en", "zh-Hant", "zh-Hans")
SKIES = ("auto", "light", "dark")
DEFAULT_LOOK: Dict[str, Any] = {
    "language": "en",  # of the page, and of the news once Gemini has read them
    "sky": "auto",  # background: as the sun stands, by day, or at night
    "compete": False,  # rank the user's seat among the bots; off until they join
    "seated": False,  # the user has joined once. From then on the seat is theirs, ranked or not
    "averages": True,
    "fit_orders": False,  # price scale includes every stop and target
    "fit_ticket": True,  # the same next to an order, for its own stop and target
    "candle_minutes": 1,
    "recent": [],  # commands that were found last, the newest first
}
RECENT = 6


class KeyProtectionError(RuntimeError):
    """Windows could not encrypt the key, so it must not be saved."""


def clean_key(raw: Any) -> str:
    """A key as it was meant, without the spaces, quotes and line breaks that come along when it is pasted."""
    return re.sub(r"[\x00-\x1f\x7f]", "", raw).strip().strip("'\"").strip() if isinstance(raw, str) else ""


# --- Encryption ----------------------------------------------------------------------------


def _dpapi(data: bytes, encrypt: bool) -> bytes:
    """Encrypts or decrypts for the present Windows user. Raises OSError when Windows does not."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]

    crypt32, kernel32 = (ctypes.WinDLL(name, use_last_error=True) for name in ("crypt32", "kernel32"))
    work = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    description = wintypes.LPCWSTR if encrypt else ctypes.POINTER(wintypes.LPWSTR)
    work.argtypes = [ctypes.POINTER(Blob), description, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    work.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    buffer = ctypes.create_string_buffer(data, len(data))
    source, result = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte))), Blob()
    if not work(ctypes.byref(source), "TradeBot0" if encrypt else None, None, None, None, 0x01, ctypes.byref(result)):  # 0x01: never ask the user
        raise OSError(ctypes.get_last_error(), "DPAPI failed")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel32.LocalFree(result.data)


def _dpapi_protect(key: str) -> str:
    """The key as it is stored. Raises KeyProtectionError rather than returning it as it is."""
    if not key or sys.platform != "win32":
        return key
    try:
        return DPAPI_PREFIX + base64.b64encode(_dpapi(key.encode("utf-8"), encrypt=True)).decode("ascii")
    except Exception as e:
        logger.warning("Windows did not encrypt the key (%s); it is not saved", type(e).__name__)
        raise KeyProtectionError("Windows DPAPI encryption failed") from None


def _dpapi_unprotect(stored: str) -> str:
    """The key itself, "" when it cannot be read now. Versions before 3.4 stored it as it is."""
    if not _ENCRYPTED.match(stored):
        return stored
    try:
        return _dpapi(base64.b64decode(_ENCRYPTED.sub("", stored)), encrypt=False).decode("utf-8")
    except Exception as e:
        logger.warning("Windows did not decrypt the key (%s)", type(e).__name__)
        return ""


# --- The file ----------------------------------------------------------------------------------


def _as_type(value: Any, default: Any) -> Any:
    """value if it is of the same kind as default (a finite number, or a name from the same list), else default."""
    if isinstance(default, list):
        return [name for name in value if isinstance(name, str) and name.isidentifier() and len(name) < 20][:RECENT] if isinstance(value, list) else []
    if isinstance(default, str):
        return value if value in (LANGUAGES if default in LANGUAGES else SKIES) else default
    if isinstance(default, bool) or isinstance(value, bool):
        return value if isinstance(value, bool) and isinstance(default, bool) else default
    return type(default)(value) if isinstance(value, (int, float)) and math.isfinite(value) else default


def _patiently(work: Any) -> Any:
    """Does work, a few times if another program has the file open at that moment."""
    for attempt in range(4):
        try:
            return work()
        except PermissionError:
            if attempt == 3:
                raise
            time.sleep(0.025 * (attempt + 1))


class ConfigManager:
    """Reads and writes the settings. Everything else in the file is left as it is."""

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self.data_dir = Path(data_dir) if data_dir is not None else paths.data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config_file = self.data_dir / "system_config.json"
        self._lock = threading.RLock()

    def _read(self) -> Dict[str, Any]:
        """The file as it is, with the key still encrypted. {} when it is missing or damaged. Raises OSError when it
        is there but cannot be read, so that nobody overwrites settings they could not see."""
        try:
            data = json.loads(_patiently(lambda: self.config_file.read_text(encoding="utf-8")))
        except FileNotFoundError:
            return {}
        except ValueError:
            logger.warning("The settings file is damaged; starting with the defaults")
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, data: Dict[str, Any]) -> None:
        """Replaces the file in one step, so that a crash never leaves half of it."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(dir=self.data_dir, prefix="system_config.", suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            _patiently(lambda: os.replace(name, self.config_file))
        finally:
            Path(name).unlink(missing_ok=True)

    def load_config(self) -> Dict[str, Any]:
        """All settings, with the key decrypted. The defaults stand in for what is missing."""
        with self._lock:
            try:
                data = self._read()
            except OSError as e:
                logger.warning("The settings cannot be read now: %s", type(e).__name__)
                return dict(DEFAULT_SYSTEM_CONFIG)
            stored = data.get("gemini_api_key") or ""
            key = _dpapi_unprotect(stored) if isinstance(stored, str) else ""
            if key and not stored.startswith(DPAPI_PREFIX):  # of an earlier version: encrypted from now on
                self.save_config({"gemini_api_key": key})
            return {**DEFAULT_SYSTEM_CONFIG, **data, "gemini_api_key": key}

    def save_config(self, updates: Dict[str, Any]) -> bool:
        """Changes some settings, and writes down nothing that was not chosen. False, and nothing is changed, when a key cannot
        be encrypted or the file cannot be used."""
        try:
            with self._lock:
                data = {**self._read(), **updates}
                if "gemini_api_key" in updates:
                    data["gemini_api_key"] = _dpapi_protect(updates["gemini_api_key"])
                self._write(data)
            return True
        except (OSError, KeyProtectionError) as e:
            logger.error("The settings were not saved: %s", type(e).__name__)
            return False

    # --- The key --------------------------------------------------------------------------------

    def get_gemini_api_key(self) -> str:
        return clean_key(self.load_config()["gemini_api_key"])

    def set_gemini_api_key(self, raw_key: Any) -> Dict[str, Any]:
        """Saves the key; an empty one removes it. Returns {"ok": True} or {"ok": False, "error": text for the user}."""
        key = clean_key(raw_key)
        try:
            _dpapi_protect(key)
        except KeyProtectionError:
            return {"ok": False, "error": "Windows could not encrypt the key, so it was not saved. Try again"}
        return {"ok": True} if self.save_config({"gemini_api_key": key}) else {"ok": False, "error": "The settings could not be saved. Try again"}

    # --- Everything else ----------------------------------------------------------------------------

    def is_set_up(self) -> bool:
        """Whether the user has been through the first start."""
        config = self.load_config()
        return bool(config["has_completed_onboarding"] or config.get("skip_ai_mode"))  # the latter: before 4.0

    def get_gemini_model(self) -> str:
        model = self.load_config()["gemini_model"]
        return model if model in ALLOWED_GEMINI_MODELS else DEFAULT_GEMINI_MODEL

    def loads_articles_ahead(self) -> bool:
        return self.load_config()["load_articles_ahead"] is not False

    def get_look(self) -> Dict[str, Any]:
        """The user's display choices, with defaults for anything missing or damaged."""
        saved = self.load_config().get("look")
        saved = saved if isinstance(saved, dict) else {}
        look = {name: _as_type(saved.get(name), default) for name, default in DEFAULT_LOOK.items()}
        return {**look, "seated": look["seated"] or look["compete"]}  # whoever competes has joined, also before 4.2

    def save_look(self, changes: Dict[str, Any]) -> bool:
        """Stores display choices. Unknown names are ignored."""
        look = self.get_look()
        look.update({name: _as_type(value, look[name]) for name, value in changes.items() if name in look})
        return self.save_config({"look": look})
