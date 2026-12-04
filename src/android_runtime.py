"""src/android_runtime.py - Chaquopy/Kotlin entry point for TradeBot0 for Android."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import threading
import time
import zipfile
from typing import Any, Callable, Dict, Optional

from src import app_paths
from src.gui.bridge_service import BRIDGE_METHODS, ArenaController
from src.logging_setup import configure_logging
from src.update_checker import DEFAULT_ANDROID_MANIFEST_URL
from src.version import APP_VERSION

logger = logging.getLogger("tradebot0.android_runtime")

_RUNTIME_LOCK = threading.RLock()
_CONTROLLER: Optional[ArenaController] = None


def _get_controller() -> ArenaController:
    with _RUNTIME_LOCK:
        if _CONTROLLER is None:
            raise RuntimeError("Android runtime is not initialized; call init_runtime() first.")
        return _CONTROLLER


def init_runtime(
    data_dir: str,
    initial_api_key: str = "",
    manifest_url: Optional[str] = None,
    auto_start_engine: bool = True,
    on_open_external_url: Optional[Callable[[str], bool]] = None,
    on_save_api_key: Optional[Callable[[str], bool]] = None,
    on_shutdown_complete: Optional[Callable[[], None]] = None,
) -> Dict[str, Any]:
    """Initializes central paths, SSL CA bundle, rotating logs, and ArenaController."""
    global _CONTROLLER
    with _RUNTIME_LOCK:
        if _CONTROLLER is not None:
            return {"ok": True, "already_initialized": True, "version": APP_VERSION}

        app_paths.set_base_dir(data_dir)
        os.environ[app_paths.ENV_DATA_DIR] = str(data_dir)

        try:
            import certifi

            os.environ.setdefault("SSL_CERT_FILE", certifi.where())
        except Exception:
            pass

        log_dir = configure_logging(app_paths.get_log_dir())
        controller = ArenaController(
            persist_key_to_file=False,
            skip_legacy_omniroute_migration=True,
            initial_api_key=initial_api_key or "",
            default_manifest_url=manifest_url or DEFAULT_ANDROID_MANIFEST_URL,
            on_open_external_url=on_open_external_url,
            on_save_api_key=on_save_api_key,
            on_shutdown_complete=on_shutdown_complete,
        )
        _CONTROLLER = controller
        started = controller.maybe_start_from_config() if auto_start_engine else False
        return {
            "ok": True,
            "already_initialized": False,
            "version": APP_VERSION,
            "data_dir": str(app_paths.get_data_dir()),
            "log_dir": str(log_dir),
            "engine_started": started,
        }


def call_bridge_json(method: str, args_json: str = "[]") -> str:
    """Dispatches an allowlisted UI bridge method and returns a strict JSON envelope."""
    if method not in BRIDGE_METHODS:
        return json.dumps(
            {"ok": False, "error": f"Unknown or disallowed bridge method: {method!r}"},
            ensure_ascii=False,
        )
    try:
        controller = _get_controller()
        fn = getattr(controller.bridge, method)
        raw_args = (args_json or "").strip()
        if not raw_args:
            parsed: Any = []
        else:
            parsed = json.loads(raw_args)

        if isinstance(parsed, list):
            result = fn(*parsed)
        elif isinstance(parsed, dict):
            result = fn(**parsed)
        else:
            result = fn(parsed)
        return json.dumps(
            {"ok": True, "data": result},
            ensure_ascii=False,
            allow_nan=False,
        )
    except Exception as exc:
        logger.error("Bridge call %s failed: %s", method, exc)
        return json.dumps(
            {"ok": False, "error": str(exc) or exc.__class__.__name__},
            ensure_ascii=False,
        )


def set_runtime_api_key(key: str) -> bool:
    """Updates the Gemini API key in RAM only and hot-reloads the running engine."""
    controller = _get_controller()
    cleaned = controller.config_manager.set_runtime_api_key(key or "")
    engine = controller.engine
    if engine is not None and hasattr(engine, "update_gemini_api_key"):
        engine.update_gemini_api_key(cleaned)
    return len(cleaned) >= 4


def suspend_background() -> bool:
    """Suspends live loops and stops WebSocket when Android app moves to background."""
    controller = _get_controller()
    return controller.engine.suspend_background(save_snapshot=True)


def resume_foreground() -> bool:
    """Resumes live loops and restarts WebSocket when returning to foreground."""
    controller = _get_controller()
    return controller.engine.resume_foreground()


def reconnect_network() -> bool:
    """Triggers immediate non-blocking WebSocket reconnect on network transitions."""
    controller = _get_controller()
    return controller.engine.ws_feed.reconnect_now()


def shutdown_runtime(save_progress: bool = True) -> Dict[str, Any]:
    """Saves state (optional), stops the engine, and clears the active runtime."""
    global _CONTROLLER
    with _RUNTIME_LOCK:
        controller = _CONTROLLER
        if controller is None:
            return {"status": "not_initialized", "saved": False}
        res = controller.bridge.shutdown(save_progress=save_progress)
        _CONTROLLER = None
        return res


def export_debug_logs_zip(dest_zip_path: Optional[str] = None) -> Dict[str, Any]:
    """Bundles rotating log files into a zip archive, excluding DBs, configs, and keys."""
    for handler in list(logging.getLogger().handlers):
        try:
            handler.flush()
        except Exception:
            pass

    log_dir = app_paths.get_log_dir()
    if not log_dir.is_dir():
        return {"ok": False, "error": "Log directory does not exist yet."}

    log_files = sorted(
        p for p in log_dir.iterdir()
        if p.is_file() and p.name.startswith("tradebot0.log")
    )
    if not log_files:
        return {"ok": False, "error": "No log files found to export."}

    if dest_zip_path:
        zip_path = Path(dest_zip_path)
    else:
        exports_dir = app_paths.get_exports_dir()
        exports_dir.mkdir(parents=True, exist_ok=True)
        zip_path = exports_dir / f"tradebot0_logs_{time.strftime('%Y%m%d_%H%M%S')}.zip"
    zip_path.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for lf in log_files:
            zf.write(lf, arcname=lf.name)

    return {
        "ok": True,
        "path": str(zip_path),
        "file_count": len(log_files),
        "size_bytes": zip_path.stat().st_size,
    }


def reset_runtime_for_tests() -> None:
    """Stops and clears the runtime singleton + base dir override (for unit tests)."""
    global _CONTROLLER
    with _RUNTIME_LOCK:
        if _CONTROLLER is not None:
            try:
                _CONTROLLER.stop()
            finally:
                _CONTROLLER = None
    app_paths.set_base_dir(None)
