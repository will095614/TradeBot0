"""
src/intelligence/config_manager.py - Resilient System Configuration & Key Store
Manages local TradeBot0 configuration and Google Gemini API credentials
with atomic file operations, defensive deserialization, and strict input sanitization.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

from src import app_paths

logger = logging.getLogger("tradebot0.config_manager")

ALLOWED_GEMINI_MODELS = (
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
)
DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-lite"

DEFAULT_SYSTEM_CONFIG: Dict[str, Any] = {
    "has_completed_onboarding": False,
    "skip_ai_mode": False,
    "gemini_api_key": "",
    "gemini_model": DEFAULT_GEMINI_MODEL,
    "preload_intel_articles": False,
    "last_setup_ts": 0.0,
    # Audit 3.21: redeploy when all five strategies are flat. Default ON
    # preserves current behaviour; OFF leaves a flat arena flat.
    "auto_redeploy_when_flat": True,
}


class ConfigManager:
    """
    Defensive configuration manager. Handles atomic writes, fallback on corruption,
    and Gemini API key persistence without external dependencies.
    """

    def __init__(
        self,
        data_dir: Optional[Path] = None,
        persist_key_to_file: bool = True,
    ) -> None:
        self._custom_data_dir = data_dir is not None
        self._persist_key_to_file = bool(persist_key_to_file)
        self._runtime_api_key: str = ""
        if data_dir is not None:
            self.data_dir = Path(data_dir)
        else:
            self.data_dir = app_paths.get_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config_file = self.data_dir / "system_config.json"

        self._io_lock = threading.RLock()
        self._config_cache_key: Optional[tuple[int, int]] = None
        self._config_cache: Optional[Dict[str, Any]] = None

    @staticmethod
    def _atomic_write_text(target: Path, content: str) -> None:
        """Writes content via a unique temp file + fsync + os.replace with brief Windows retry."""
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path: Optional[str] = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(target.parent),
                prefix=f"{target.name}.",
                suffix=".tmp",
                delete=False,
            ) as f:
                tmp_path = f.name
                f.write(content)
                f.flush()
                try:
                    os.fsync(f.fileno())
                except OSError:
                    pass
            last_err: Optional[Exception] = None
            for attempt in range(4):
                try:
                    os.replace(tmp_path, str(target))
                    tmp_path = None
                    return
                except PermissionError as pe:
                    last_err = pe
                    time.sleep(0.025 * (attempt + 1))
            if last_err is not None:
                raise last_err
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    @staticmethod
    def _strip_outer_quotes(val: str) -> str:
        s = val.strip()
        if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
            return s[1:-1]
        return s

    @staticmethod
    def sanitize_key(raw_key: Any) -> str:
        """Strips whitespace, surrounding quotes, and control characters from user input."""
        if not raw_key or not isinstance(raw_key, str):
            return ""
        s = raw_key.strip().strip("'\"").strip()
        s = re.sub(r"[\r\n\t\x00-\x1f\x7f]", "", s)
        return s

    def load_config(self) -> Dict[str, Any]:
        """
        Safely loads system_config.json under _io_lock with (mtime_ns, size) caching.
        If the file is missing, corrupted, or unreadable, returns a valid default
        configuration without crashing.
        """
        with self._io_lock:
            try:
                st = self.config_file.stat()
                key = (st.st_mtime_ns, st.st_size)
            except OSError:
                self._config_cache_key = None
                self._config_cache = None
                return dict(DEFAULT_SYSTEM_CONFIG)

            if key == self._config_cache_key and self._config_cache is not None:
                return dict(self._config_cache)

            for attempt in range(3):
                try:
                    content = self.config_file.read_text(encoding="utf-8")
                    data = json.loads(content)
                    if not isinstance(data, dict):
                        logger.warning("system_config.json is not a JSON object. Using defaults.")
                        return dict(DEFAULT_SYSTEM_CONFIG)
                    config = dict(DEFAULT_SYSTEM_CONFIG)
                    config.update(data)
                    self._config_cache_key = key
                    self._config_cache = config
                    return dict(config)
                except PermissionError as pe:
                    if attempt < 2:
                        time.sleep(0.02 * (attempt + 1))
                        continue
                    logger.warning("Failed to read system_config.json (%s). Using cached/defaults.", pe)
                    return dict(self._config_cache) if self._config_cache is not None else dict(DEFAULT_SYSTEM_CONFIG)
                except Exception as e:
                    logger.warning("Failed to parse system_config.json (%s). Using defaults.", e)
                    return dict(DEFAULT_SYSTEM_CONFIG)
            return dict(DEFAULT_SYSTEM_CONFIG)

    def save_config(self, updates: Dict[str, Any]) -> bool:
        """
        Atomically updates and saves configuration using a unique temporary file.
        Prevents half-written or corrupted state if application terminates unexpectedly.
        """
        try:
            with self._io_lock:
                current = self.load_config()
                current.update(updates)
                content = json.dumps(current, indent=2, ensure_ascii=False)
                self._atomic_write_text(self.config_file, content)
                self._config_cache_key = None
                self._config_cache = None
            return True
        except Exception as e:
            logger.error("Failed to save system config: %s", e)
            return False

    def set_runtime_api_key(self, raw_key: Any) -> str:
        """Sets the Gemini API key in RAM only (never touches disk or os.environ)."""
        cleaned = self.sanitize_key(raw_key if isinstance(raw_key, str) else "")
        if cleaned and not cleaned.isascii():
            cleaned = ""
        with self._io_lock:
            self._runtime_api_key = cleaned
        return cleaned

    def get_gemini_api_key(self) -> str:
        """Returns sanitized Gemini API key (RAM vault first; JSON/env only when file persistence is enabled)."""
        with self._io_lock:
            if self._runtime_api_key:
                return self._runtime_api_key
        if not self._persist_key_to_file:
            return ""
        cfg = self.load_config()
        stored = self.sanitize_key(cfg.get("gemini_api_key", ""))
        if stored:
            return stored
        return self.sanitize_key(os.getenv("GEMINI_API_KEY", ""))

    def has_gemini_api_key(self) -> bool:
        """True when a plausible non-empty Gemini API key is configured."""
        return len(self.get_gemini_api_key()) >= 4

    def set_gemini_api_key(self, raw_key: Any) -> Dict[str, Any]:
        """Sanitizes and stores the Gemini API key (RAM-only when persist_key_to_file=False)."""
        cleaned = self.sanitize_key(raw_key if isinstance(raw_key, str) else "")
        if cleaned and not cleaned.isascii():
            return {
                "ok": False,
                "error": "API key must contain ASCII characters only.",
                "configured": self.has_gemini_api_key(),
            }
        with self._io_lock:
            self._runtime_api_key = cleaned
        if not self._persist_key_to_file:
            # Ensure no plaintext key lingers in system_config.json on Android.
            cfg = self.load_config()
            if cfg.get("gemini_api_key"):
                self.save_config({"gemini_api_key": ""})
            return {"ok": True, "configured": len(cleaned) >= 4}
        ok = self.save_config({"gemini_api_key": cleaned})
        if not ok:
            return {"ok": False, "error": "Failed to persist Gemini API key.", "configured": False}
        if cleaned:
            os.environ["GEMINI_API_KEY"] = cleaned
        else:
            os.environ.pop("GEMINI_API_KEY", None)
        return {"ok": True, "configured": len(cleaned) >= 4}

    @staticmethod
    def coerce_bool(val: Any, default: bool = True) -> bool:
        """Strictly coerces persisted or bridged booleans, handling 'false'/'0'/'off' strings."""
        if val is None:
            return default
        if isinstance(val, bool):
            return val
        if isinstance(val, (int, float)):
            return bool(val)
        if isinstance(val, str):
            norm = val.strip().lower()
            if norm in ("false", "0", "no", "off", ""):
                return False
            if norm in ("true", "1", "yes", "on"):
                return True
        return default

    @staticmethod
    def sanitize_model_name(raw_model: Any) -> str:
        candidate = str(raw_model or "").strip().lower()
        if candidate.startswith("gemini/"):
            candidate = candidate[len("gemini/"):].strip()
        return candidate

    def get_gemini_model(self) -> str:
        """Returns the persisted Gemini model ID, falling back to DEFAULT_GEMINI_MODEL."""
        cfg = self.load_config()
        candidate = self.sanitize_model_name(cfg.get("gemini_model", DEFAULT_GEMINI_MODEL))
        return candidate if candidate in ALLOWED_GEMINI_MODELS else DEFAULT_GEMINI_MODEL

    def set_gemini_model(self, raw_model: Any) -> Dict[str, Any]:
        """Validates and persists the selected Gemini model ID."""
        candidate = self.sanitize_model_name(raw_model)
        if candidate not in ALLOWED_GEMINI_MODELS:
            return {
                "ok": False,
                "error": f"Unsupported Gemini model: {raw_model!r}",
                "allowed_models": list(ALLOWED_GEMINI_MODELS),
            }
        if not self.save_config({"gemini_model": candidate}):
            return {"ok": False, "error": "Failed to persist Gemini model preference."}
        return {"ok": True, "gemini_model": candidate}

    def get_preload_intel_articles(self) -> bool:
        """Returns whether background article preloading is enabled."""
        cfg = self.load_config()
        return self.coerce_bool(cfg.get("preload_intel_articles", False), default=False)

    def set_preload_intel_articles(self, enabled: Any) -> Dict[str, Any]:
        """Persists the background article preload preference."""
        flag = self.coerce_bool(enabled, default=False)
        if not self.save_config({"preload_intel_articles": flag}):
            return {"ok": False, "error": "Failed to persist article preload preference."}
        return {"ok": True, "preload_intel_articles": flag}
