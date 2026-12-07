"""src/gui/bridge_service.py - Platform-neutral TradeBot0 controller & 22-method UI bridge.

Contains zero desktop dependencies (no pywebview, clr, ctypes, winreg, or
pyi_splash) and zero import-time HTML template assembly, so Chaquopy/Android
and headless tests can run the full 22-method bridge cleanly.
"""
from __future__ import annotations

import copy
import csv
from dataclasses import replace as _dc_replace
from decimal import Decimal
import json
import logging
import os
import pathlib
import shutil
import tempfile
import threading
import time
from typing import Any, Callable, Dict, Optional

from src import app_paths
from src.arena.order import OrderSide, PositionSide
from src.data.live_engine import LiveArenaEngine
from src.gui.view_model import ViewModelPublisher, _safe_fmt_hms
from src.intelligence.config_manager import (
    ALLOWED_GEMINI_MODELS,
    DEFAULT_GEMINI_MODEL,
    ConfigManager,
)
from src.intelligence.gemini_client import DEFAULT_GEMINI_BASE_URL, probe_gemini_api_key
from src.logging_setup import configure_logging
from src.update_checker import check_for_updates as _run_update_check
from src.version import APP_VERSION

logger = logging.getLogger(__name__)

ALLOWED_EXTERNAL_URLS = frozenset({
    "https://aistudio.google.com/apikey",
    "https://github.com/will095614/TradeBot0",
    "https://github.com/will095614/TradeBot0/issues",
    "https://github.com/will095614/TradeBot0/blob/master/PRIVACY.md",
    "https://github.com/will095614/TradeBot0/blob/master/TERMS.md",
})

BRIDGE_METHODS = frozenset({
    "get_state",
    "get_state_delta",
    "evolve_now",
    "toggle_pause",
    "toggle_auto_evolve",
    "set_evolve_interval",
    "reset_arena",
    "start_live_trading",
    "refresh_intel_digest",
    "get_event_article",
    "get_event_article_progress",
    "toggle_fullscreen",
    "cancel_shutdown_prompt",
    "shutdown",
    "open_external_url",
    "check_for_updates",
    "get_setup_status",
    "test_api_key",
    "get_save_launch_status",
    "update_ai_preferences",
    "export_trade_journal",
    "save_and_launch",
    "continue_without_key",
    "remove_api_key",
    "delete_all_local_data",
})


class ArenaController:
    """Platform-neutral lifecycle & engine owner backing ArenaBridgeService."""

    def __init__(
        self,
        initial_cash: Decimal = Decimal("100000.00"),
        persist_key_to_file: bool = False,
        initial_api_key: str = "",
        default_manifest_url: Optional[str] = None,
        on_open_external_url: Optional[Callable[[str], bool]] = None,
        on_save_api_key: Optional[Callable[[str], bool]] = None,
        on_shutdown_complete: Optional[Callable[[], None]] = None,
    ) -> None:
        self.initial_cash = initial_cash
        self.default_manifest_url = default_manifest_url
        self.on_open_external_url = on_open_external_url
        self.on_save_api_key = on_save_api_key
        self.on_shutdown_complete = on_shutdown_complete

        self.config_manager = ConfigManager(persist_key_to_file=persist_key_to_file)
        if initial_api_key:
            self.config_manager.set_runtime_api_key(initial_api_key)

        try:
            _cfg = self.config_manager.load_config()
            _auto_redeploy = bool(_cfg.get("auto_redeploy_when_flat", True))
        except Exception:
            _auto_redeploy = True

        _api_key = self.config_manager.get_gemini_api_key()
        _gemini_model = self.config_manager.get_gemini_model()
        _preload_articles = self.config_manager.get_preload_intel_articles()

        self.engine = LiveArenaEngine(
            symbol="ETH/USD",
            initial_cash=initial_cash,
            auto_redeploy_when_flat=_auto_redeploy,
            llm_base_url=os.getenv("LLM_BASE_URL") or DEFAULT_GEMINI_BASE_URL,
            gemini_api_key=_api_key or None,
            model_ingest=_gemini_model,
            model_commander=_gemini_model,
            preload_intel_articles=_preload_articles,
        )
        self.allow_exit = False
        self.closing_prompt_active = False
        self._evolution_running = False
        self._evolution_lock = threading.Lock()
        self._reset_lock = threading.Lock()
        self._stop_lock = threading.Lock()
        self._stopped = False
        self.bridge = ArenaBridgeService(self)

    def get_ai_diagnosis(self) -> str:
        """Gemini AI failure diagnosis for the Intel Hub panel. Never raises."""
        try:
            client = getattr(self.engine, "llm_client", None)
            if client is None:
                return "ok"
            budget_fn = getattr(client, "is_daily_budget_exhausted", None)
            if callable(budget_fn) and budget_fn() is True:
                return "quota_exhausted"
            has_q_fn = getattr(client, "has_quota_failures", None)
            if callable(has_q_fn) and has_q_fn() is True:
                return "quota_exhausted"
            last_fail = getattr(client, "last_failure", None)
            if isinstance(last_fail, dict) and last_fail.get("kind") in ("connection", "auth"):
                if not getattr(client, "is_gateway_online", False):
                    return "connection_problem"
        except Exception as exc:
            logger.debug("AI diagnosis evaluation failed: %s", exc)
        return "ok"

    def start_engine_if_needed(self) -> bool:
        """Starts the engine live loop if onboarding is complete or Pure Math mode is set."""
        if not self.engine.running:
            logger.info("Starting TradeBot0 LiveArenaEngine (ETH/USD)...")
            self.engine.start_live_loop(interval_sec=1.0)
            return True
        return False

    def maybe_start_from_config(self) -> bool:
        """Starts engine at app launch when onboarding is already completed."""
        try:
            cfg = self.config_manager.load_config()
        except Exception as exc:
            logger.warning("Startup config load failed: %s", exc)
            cfg = {}
        if cfg.get("has_completed_onboarding") or cfg.get("skip_ai_mode"):
            return self.start_engine_if_needed()
        logger.info("Awaiting onboarding setup before starting LiveArenaEngine...")
        return False

    def reset_engine(self) -> None:
        """Rebuilds the engine while preserving generations, fills, and arena settings."""
        with self._reset_lock:
            if self._stopped:
                logger.info("Skipping reset_engine: controller is shutting down.")
                return
            old_engine = self.engine
            old_engine.stop()
            if old_engine.worker_thread and old_engine.worker_thread.is_alive():
                old_engine.worker_thread.join(timeout=3.0)
                if old_engine.worker_thread.is_alive():
                    logger.warning("Previous engine worker thread still alive after reset timeout")

            with old_engine.lock:
                old_interval = old_engine.auto_evolve_interval_sec
                old_enabled = old_engine.auto_evolve_enabled
                old_cadence = old_engine.cadence_sec
                old_auto_redeploy = old_engine.auto_redeploy_when_flat
                old_live_orders = bool(getattr(old_engine, "live_orders_enabled", False))
                old_paused = old_engine.paused
                old_pause_start_ts = getattr(old_engine, "_pause_start_ts", None)
                old_auto_evolve_disabled_ts = getattr(old_engine, "_auto_evolve_disabled_ts", None)
                old_gen = {c.portfolio_id: c.genome.generation for c in old_engine.competitors}
                old_genomes = {c.portfolio_id: c.genome for c in old_engine.competitors}
                old_fills = list(old_engine.fill_records)
                old_events = list(old_engine.evolution_events)
                old_last_evolve_ts = old_engine.last_evolve_ts
                old_live_start_ts = old_engine.live_start_ts
                old_closed_since_evolve = old_engine._closed_trades_since_evolve
                old_seq_offset = int(getattr(old_engine, "_live_fill_seq_offset", 0) or 0)
                old_tv_champ = (
                    dict(old_engine.tv_champion)
                    if isinstance(getattr(old_engine, "tv_champion", None), dict)
                    else {}
                )
            try:
                old_engine.storage.clear_session_snapshot()
            except Exception as exc:
                logger.warning("Failed to clear session snapshot during reset: %s", exc)
            finally:
                try:
                    old_engine.storage.close()
                except Exception as exc:
                    logger.debug("Failed to close previous engine storage during reset: %s", exc)

            if self._stopped:
                return

            _api_key = self.config_manager.get_gemini_api_key()
            _gemini_model = self.config_manager.get_gemini_model()
            _preload_articles = self.config_manager.get_preload_intel_articles()
            new_engine = LiveArenaEngine(
                symbol="ETH/USD",
                initial_cash=self.initial_cash,
                auto_redeploy_when_flat=old_auto_redeploy,
                llm_base_url=os.getenv("LLM_BASE_URL") or DEFAULT_GEMINI_BASE_URL,
                gemini_api_key=_api_key or None,
                model_ingest=_gemini_model,
                model_commander=_gemini_model,
                preload_intel_articles=_preload_articles,
            )
            new_engine.auto_evolve_interval_sec = old_interval
            new_engine.auto_evolve_enabled = old_enabled
            new_engine.cadence_sec = old_cadence
            for c in new_engine.competitors:
                prev_genome = old_genomes.get(c.portfolio_id)
                if prev_genome is not None:
                    c.reset_for_new_generation(prev_genome, preserve_portfolio=False)
                    c.portfolio.leverage = (
                        prev_genome.leverage if prev_genome.leverage_enabled else Decimal("1.0")
                    )
                    c.portfolio.leverage_enabled = prev_genome.leverage_enabled
                    new_engine.broker.register_portfolio(
                        c.portfolio, max_position_ratio=c.max_position_ratio
                    )
                else:
                    gen = old_gen.get(c.portfolio_id)
                    if gen is not None and gen != c.genome.generation:
                        c.genome = _dc_replace(c.genome, generation=gen)
            new_engine.fill_records = old_fills
            new_engine._live_fill_seq_offset = old_seq_offset
            max_carried_seq = max((int(getattr(f, "fill_seq", 0)) for f in old_fills), default=0)
            if max_carried_seq > 0:
                new_engine.broker.reset_seq(max_carried_seq)
            if old_tv_champ:
                new_engine.tv_champion = copy.deepcopy(old_tv_champ)
            new_engine.evolution_events = old_events
            new_engine.last_evolve_ts = old_last_evolve_ts
            new_engine.live_start_ts = old_live_start_ts
            new_engine._closed_trades_since_evolve = old_closed_since_evolve
            new_engine.live_orders_enabled = old_live_orders
            new_engine.paused = old_paused
            if old_paused and old_pause_start_ts is not None:
                new_engine._pause_start_ts = old_pause_start_ts
            if not old_enabled and old_auto_evolve_disabled_ts is not None:
                new_engine._auto_evolve_disabled_ts = old_auto_evolve_disabled_ts
            new_engine._preserved_from_reset = True

            with self._stop_lock:
                if self._stopped:
                    new_engine.stop()
                    return
                self.engine = new_engine
                new_engine.start_live_loop(interval_sec=old_cadence)

    def stop(self) -> None:
        """Cleanly halts trading engine and persistence (idempotent)."""
        with self._stop_lock:
            if self._stopped:
                return
            self._stopped = True
            try:
                self.engine.stop()
            except Exception as exc:
                logger.debug("Error stopping engine: %s", exc)


class ArenaBridgeService:
    """Platform-neutral 22-method UI bridge matching _ArenaBridgeApi contract."""

    def __init__(self, controller: ArenaController) -> None:
        self._controller = controller
        self._save_launch_lock = threading.Lock()
        self._save_launch_exec_lock = threading.Lock()
        self._shutdown_lock = threading.Lock()
        self._shutdown_started = False
        self._save_launch_stage: Dict[str, Any] = {
            "status": "idle",
            "message": "",
            "progress": None,
            "phase": "",
        }

    def _inject_ai_diagnosis(self, state: Dict[str, Any]) -> None:
        try:
            diagnosis = self._controller.get_ai_diagnosis()
            intel = state.get("intel_hub")
            if not isinstance(intel, dict):
                return
            ai_info = intel.get("ai")
            if not isinstance(ai_info, dict):
                return
            ai_info["diagnosis"] = diagnosis
        except Exception as exc:
            logger.debug("AI diagnosis injection failed: %s", exc)

    def get_state(self) -> Dict[str, Any]:
        state = self._controller.engine.get_ui_state()
        self._inject_ai_diagnosis(state)
        with self._controller._evolution_lock:
            state["evolution_running"] = bool(self._controller._evolution_running)
        return state

    def get_state_delta(self, force_full: bool = False) -> Dict[str, Any]:
        state = self._controller.engine.get_ui_state_delta(force_full=force_full)
        self._inject_ai_diagnosis(state)
        with self._controller._evolution_lock:
            state["evolution_running"] = bool(self._controller._evolution_running)
        return state

    def evolve_now(self) -> Dict[str, Any]:
        with self._controller._evolution_lock:
            if not self._controller._evolution_running:
                self._controller._evolution_running = True
                try:
                    threading.Thread(target=self._run_manual_evolve, daemon=True).start()
                except Exception as exc:
                    self._controller._evolution_running = False
                    logger.error("Failed to start manual evolution thread: %s", exc)
            running_flag = self._controller._evolution_running
        state = self.get_state()
        state["evolution_running"] = running_flag
        return state

    def _run_manual_evolve(self) -> None:
        try:
            self._controller.engine.evolve_now(trigger="manual")
        except Exception as exc:
            logger.error("Manual evolution failed: %s", exc)
        finally:
            with self._controller._evolution_lock:
                self._controller._evolution_running = False

    def toggle_pause(self) -> Dict[str, Any]:
        self._controller.engine.toggle_pause()
        return self.get_state()

    def toggle_auto_evolve(self) -> Dict[str, Any]:
        self._controller.engine.toggle_auto_evolve()
        return self.get_state()

    def set_evolve_interval(self, seconds: int) -> Dict[str, Any]:
        self._controller.engine.set_auto_evolve_interval(seconds)
        return self.get_state()

    def reset_arena(self) -> Dict[str, Any]:
        self._controller.reset_engine()
        return self.get_state()

    def start_live_trading(self) -> Dict[str, Any]:
        cfg = self._controller.config_manager.load_config()
        if not cfg.get("has_completed_onboarding") and not cfg.get("skip_ai_mode"):
            logger.warning("Rejecting start_live_trading: onboarding not completed.")
            return {"status": "blocked", "message": "Onboarding required"}
        res = self._controller.engine.start_live_trading()
        state = self.get_state()
        if isinstance(res, dict):
            state["start_result"] = res
        return state

    def refresh_intel_digest(self) -> Dict[str, Any]:
        self._controller.engine.trigger_intel_refresh_async()
        return self.get_state()

    def get_event_article(self, event_id: str) -> Dict[str, Any]:
        try:
            return self._controller.engine.macro_commander.get_event_article(event_id)
        except Exception as exc:
            logger.error("Event article fetch failed for %s: %s", event_id, exc)
            return {
                "ok": False,
                "event_id": event_id,
                "state": "failed",
                "reason": str(exc) or exc.__class__.__name__,
            }

    def get_event_article_progress(self, event_id: str) -> Dict[str, Any]:
        try:
            return self._controller.engine.macro_commander.get_event_article_progress(
                str(event_id or "")
            )
        except Exception as exc:
            logger.debug("Event article progress read failed for %s: %s", event_id, exc)
            return {
                "ok": False,
                "event_id": str(event_id or ""),
                "state": "none",
                "progress": 0,
                "stage": "",
            }

    def toggle_fullscreen(self) -> bool:
        return False

    def cancel_shutdown_prompt(self) -> Dict[str, Any]:
        self._controller.closing_prompt_active = False
        return {"status": "cancelled"}

    def shutdown(self, save_progress: bool = True) -> Dict[str, Any]:
        with self._shutdown_lock:
            if self._shutdown_started:
                return {"status": "shutting_down", "saved": save_progress}
            self._shutdown_started = True
        logger.info("Shutdown requested from UI bridge (save_progress=%s)", save_progress)
        self._controller.allow_exit = True
        self._controller.closing_prompt_active = False
        if save_progress:
            try:
                self._controller.engine.save_session_state()
            except Exception as exc:
                logger.error("Error saving session state on shutdown: %s", exc)
        try:
            self._controller.stop()
        except Exception as exc:
            logger.error("Error stopping controller on shutdown: %s", exc)
        if callable(self._controller.on_shutdown_complete):
            try:
                self._controller.on_shutdown_complete()
            except Exception as exc:
                logger.debug("Shutdown callback error: %s", exc)
        return {"status": "shutting_down", "saved": save_progress}

    def open_external_url(self, url: str) -> Dict[str, Any]:
        if url not in ALLOWED_EXTERNAL_URLS:
            return {"status": "error", "message": "URL not allowed"}
        if callable(self._controller.on_open_external_url):
            try:
                opened = bool(self._controller.on_open_external_url(url))
                if opened:
                    return {"status": "ok", "url": url}
                return {"status": "error", "message": "No external browser handler available"}
            except Exception as exc:
                logger.error("Failed to open external URL via platform handler: %s", exc)
                return {"status": "error", "message": str(exc)}
        return {"status": "error", "message": "External browser handler not configured"}

    def check_for_updates(self) -> Dict[str, Any]:
        try:
            return _run_update_check(manifest_url=self._controller.default_manifest_url)
        except Exception as exc:
            logger.debug("Bridge update check failed: %s", exc)
            return {
                "status": "check_failed",
                "current_version": APP_VERSION,
                "latest_version": None,
                "download_url": None,
                "sha256": None,
            }

    def get_setup_status(self) -> Dict[str, Any]:
        try:
            cm = self._controller.config_manager
            cfg = cm.load_config()
            active_key = cm.get_gemini_api_key()
            key_configured = len(active_key) >= 4
            raw_model = cm.sanitize_model_name(cfg.get("gemini_model", DEFAULT_GEMINI_MODEL))
            active_model = raw_model if raw_model in ALLOWED_GEMINI_MODELS else DEFAULT_GEMINI_MODEL
            active_preload = cm.coerce_bool(cfg.get("preload_intel_articles", False), default=False)
            client = getattr(getattr(self._controller, "engine", None), "llm_client", None)
            ai_online = bool(getattr(client, "is_gateway_online", False))
            return {
                "status": "ok",
                "onboarding_completed": bool(cfg.get("has_completed_onboarding", False)),
                "skip_ai_mode": bool(cfg.get("skip_ai_mode", False)),
                "gemini_key_configured": key_configured,
                "ai_online": ai_online,
                "gemini_model": active_model,
                "allowed_models": list(ALLOWED_GEMINI_MODELS),
                "preload_intel_articles": active_preload,
            }
        except Exception as exc:
            logger.error("Error reading setup status: %s", exc)
            return {
                "status": "error",
                "error": str(exc),
                "onboarding_completed": False,
                "skip_ai_mode": False,
                "gemini_key_configured": False,
                "ai_online": False,
                "gemini_model": ALLOWED_GEMINI_MODELS[0],
                "allowed_models": list(ALLOWED_GEMINI_MODELS),
                "preload_intel_articles": False,
            }

    def test_api_key(
        self,
        provider: str = "gemini",
        key: Optional[str] = None,
        model: Optional[str] = None,
    ) -> Dict[str, Any]:
        try:
            actual_key = (
                key
                if key is not None
                else ("" if str(provider or "").lower().strip() == "gemini" else str(provider))
            )
            cm = self._controller.config_manager
            cleaned_key = cm.sanitize_key(actual_key)
            if not cleaned_key:
                cleaned_key = cm.sanitize_key(cm.get_gemini_api_key())
            if model is not None:
                validated_model = cm.sanitize_model_name(model)
                if validated_model in ALLOWED_GEMINI_MODELS:
                    return probe_gemini_api_key(cleaned_key, model=validated_model)
            return probe_gemini_api_key(cleaned_key)
        except Exception as exc:
            logger.error("Error testing API key: %s", exc)
            return {"ok": False, "message": f"Verification failed: {exc}", "latency_ms": 0}

    def _set_save_launch_stage(
        self,
        status: str,
        message: str,
        progress: Optional[int] = None,
        phase: str = "",
    ) -> None:
        with self._save_launch_lock:
            self._save_launch_stage = {
                "status": status,
                "message": message,
                "progress": progress,
                "phase": phase,
            }

    def get_save_launch_status(self) -> Dict[str, Any]:
        try:
            with self._save_launch_lock:
                return dict(self._save_launch_stage)
        except Exception as exc:
            logger.debug("Save launch status read failed: %s", exc)
            return {"status": "idle", "message": "", "progress": None, "phase": ""}

    def update_ai_preferences(
        self,
        model: Optional[str] = None,
        preload_articles: Optional[bool] = None,
    ) -> Dict[str, Any]:
        try:
            cm = self._controller.config_manager
            updates: Dict[str, Any] = {}
            if model is not None:
                candidate = cm.sanitize_model_name(model)
                if candidate not in ALLOWED_GEMINI_MODELS:
                    return {"ok": False, "error": f"Unsupported Gemini model: {model!r}"}
                updates["gemini_model"] = candidate
            if preload_articles is not None:
                updates["preload_intel_articles"] = cm.coerce_bool(preload_articles, default=False)
            if updates and not cm.save_config(updates):
                return {"ok": False, "error": "Failed to persist AI preferences."}

            cfg = cm.load_config()
            raw_m = cm.sanitize_model_name(cfg.get("gemini_model", DEFAULT_GEMINI_MODEL))
            active_model = raw_m if raw_m in ALLOWED_GEMINI_MODELS else DEFAULT_GEMINI_MODEL
            active_preload = cm.coerce_bool(cfg.get("preload_intel_articles", False), default=False)
            engine = getattr(self._controller, "engine", None)
            if engine is not None:
                client = getattr(engine, "llm_client", None)
                if client is not None and hasattr(client, "set_models"):
                    client.set_models(active_model, active_model)
                engine.preload_intel_articles = active_preload
                if hasattr(engine, "_publish_state_snapshot"):
                    engine._publish_state_snapshot()
            return {
                "ok": True,
                "gemini_model": active_model,
                "preload_intel_articles": active_preload,
            }
        except Exception as exc:
            logger.error("Error updating AI preferences: %s", exc)
            return {"ok": False, "error": str(exc)}

    def export_trade_journal(
        self,
        fmt: str = "csv",
        output_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        fmt_norm = str(fmt or "csv").strip().lower()
        if fmt_norm not in ("csv", "json"):
            return {"ok": False, "error": "Format must be 'csv' or 'json'."}
        try:
            engine = self._controller.engine
            fz = ViewModelPublisher.finite
            with engine.lock:
                if hasattr(engine, "_harvest_fills"):
                    engine._harvest_fills()
                fill_recs = list(getattr(engine, "fill_records", []) or [])
                display_map = dict(getattr(engine, "STRATEGY_DISPLAY", {}) or {})
                reason_map = dict(getattr(engine, "REASON_DISPLAY", {}) or {})

            rows = []
            for idx, rec in enumerate(fill_recs, start=1):
                pid = str(getattr(rec, "portfolio_id", "") or "")
                side_obj = getattr(rec, "side", None)
                side_val = side_obj.value if hasattr(side_obj, "value") else str(side_obj or "")
                pos_side_obj = getattr(rec, "position_side", PositionSide.LONG)
                is_short = pos_side_obj == PositionSide.SHORT
                if is_short:
                    is_entry = side_obj == OrderSide.SELL
                    action = "OPEN SHORT" if is_entry else "COVER SHORT"
                else:
                    is_entry = side_obj == OrderSide.BUY
                    action = "OPEN LONG" if is_entry else "CLOSE LONG"
                reason_obj = getattr(rec, "reason", None)
                reason_raw = reason_obj.value if hasattr(reason_obj, "value") else str(reason_obj or "")
                reason_label = reason_map.get(reason_raw, reason_raw)
                ts_raw = fz(getattr(rec, "timestamp", 0.0))
                entry_p = getattr(rec, "entry_price", None)
                rows.append({
                    "seq": int(getattr(rec, "fill_seq", idx) or idx),
                    "timestamp": ts_raw,
                    "time": _safe_fmt_hms(ts_raw),
                    "portfolio_id": pid,
                    "strategy": display_map.get(pid, pid),
                    "side": side_val,
                    "action": action,
                    "qty": fz(getattr(rec, "qty", 0.0)),
                    "price": fz(getattr(rec, "price", 0.0)),
                    "entry_price": fz(entry_p) if entry_p is not None else None,
                    "realized_pnl": fz(getattr(rec, "realized_pnl", 0.0)) if not is_entry else None,
                    "reason": reason_label,
                    "is_live": bool(getattr(rec, "is_live", False)),
                })

            default_name = f"tradebot0_journal_{time.strftime('%Y%m%d_%H%M%S')}.{fmt_norm}"
            if output_path:
                dest = pathlib.Path(output_path)
            else:
                export_dir = app_paths.get_exports_dir()
                export_dir.mkdir(parents=True, exist_ok=True)
                dest = export_dir / default_name
            dest.parent.mkdir(parents=True, exist_ok=True)

            fd, tmp_name = tempfile.mkstemp(
                dir=str(dest.parent), prefix=".journal_", suffix=f".{fmt_norm}"
            )
            tmp_path = pathlib.Path(tmp_name)
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                    if fmt_norm == "csv":
                        fieldnames = [
                            "seq", "timestamp", "time", "portfolio_id", "strategy",
                            "side", "action", "qty", "price", "entry_price",
                            "realized_pnl", "reason", "is_live",
                        ]
                        writer = csv.DictWriter(handle, fieldnames=fieldnames)
                        writer.writeheader()
                        writer.writerows(rows)
                    else:
                        json.dump(
                            {
                                "version": APP_VERSION,
                                "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                "count": len(rows),
                                "trades": rows,
                            },
                            handle,
                            indent=2,
                            ensure_ascii=False,
                            allow_nan=False,
                        )
                os.replace(tmp_path, dest)
            finally:
                if tmp_path.exists():
                    try:
                        tmp_path.unlink()
                    except OSError:
                        pass

            return {"ok": True, "path": str(dest), "count": len(rows), "format": fmt_norm}
        except Exception as exc:
            logger.error("Failed to export trade journal (%s): %s", fmt_norm, exc)
            return {"ok": False, "error": str(exc)}

    def save_and_launch(
        self,
        keys: Any = None,
        model: Optional[str] = None,
        preload_articles: Optional[bool] = None,
    ) -> Dict[str, Any]:
        with self._save_launch_exec_lock:
            try:
                self._set_save_launch_stage("idle", "", None, "")
                cm = self._controller.config_manager

                raw_key = ""
                if isinstance(keys, dict):
                    raw_key = str(keys.get("gemini") or "")
                    if model is None and keys.get("model") is not None:
                        model = str(keys.get("model"))
                    if preload_articles is None and "preload_articles" in keys:
                        preload_articles = cm.coerce_bool(keys.get("preload_articles"), default=False)
                elif isinstance(keys, str):
                    raw_key = keys
                cleaned_key = cm.sanitize_key(raw_key)

                self._set_save_launch_stage("syncing-keys", "Saving Gemini API key...", 25, "keys")
                if cleaned_key and not cleaned_key.isascii():
                    err_msg = "API key must contain ASCII characters only."
                    self._set_save_launch_stage("failed", err_msg, 25, "keys")
                    return {"status": "error", "ok": False, "message": err_msg, "ai_online": False}
                validated_model: Optional[str] = None
                if model is not None:
                    validated_model = cm.sanitize_model_name(model)
                    if validated_model not in ALLOWED_GEMINI_MODELS:
                        err_msg = f"Unsupported Gemini model: {model!r}"
                        self._set_save_launch_stage("failed", err_msg, 25, "keys")
                        return {"status": "error", "ok": False, "message": err_msg, "ai_online": False}

                if cleaned_key:
                    if callable(self._controller.on_save_api_key):
                        saved_vault = bool(self._controller.on_save_api_key(cleaned_key))
                        if not saved_vault:
                            err_msg = "Failed to encrypt and save Gemini API key."
                            self._set_save_launch_stage("failed", err_msg, 25, "keys")
                            return {"status": "error", "ok": False, "message": err_msg, "ai_online": False}
                    key_res = cm.set_gemini_api_key(cleaned_key)
                    if isinstance(key_res, dict) and key_res.get("ok") is False:
                        err_msg = str(key_res.get("error") or "Failed to save Gemini API key.")
                        self._set_save_launch_stage("failed", err_msg, 25, "keys")
                        return {"status": "error", "ok": False, "message": err_msg, "ai_online": False}

                self._set_save_launch_stage("saving-config", "Saving setup...", 55, "config")
                cfg_updates: Dict[str, Any] = {
                    "has_completed_onboarding": True,
                    "skip_ai_mode": False,
                    "last_setup_ts": time.time(),
                }
                if validated_model is not None:
                    cfg_updates["gemini_model"] = validated_model
                if preload_articles is not None:
                    cfg_updates["preload_intel_articles"] = cm.coerce_bool(preload_articles, default=False)
                cfg_saved = cm.save_config(cfg_updates)
                if cfg_saved is False:
                    err_msg = "Failed to save system configuration."
                    self._set_save_launch_stage("failed", err_msg, 55, "config")
                    return {"status": "error", "ok": False, "message": err_msg, "ai_online": False}

                cfg = cm.load_config()
                active_key = cm.get_gemini_api_key()
                raw_m = cm.sanitize_model_name(cfg.get("gemini_model", DEFAULT_GEMINI_MODEL))
                active_model = raw_m if raw_m in ALLOWED_GEMINI_MODELS else DEFAULT_GEMINI_MODEL
                active_preload = cm.coerce_bool(cfg.get("preload_intel_articles", False), default=False)

                self._set_save_launch_stage("verifying-ai", "Connecting to Gemini AI...", 75, "ai")
                ai_online = False
                engine = getattr(self._controller, "engine", None)
                if engine is not None:
                    client_ref = getattr(engine, "llm_client", None)
                    if client_ref is not None and hasattr(client_ref, "set_models"):
                        client_ref.set_models(active_model, active_model)
                    engine.preload_intel_articles = active_preload
                    if hasattr(engine, "update_gemini_api_key"):
                        engine.update_gemini_api_key(active_key)
                if active_key:
                    if active_model != ALLOWED_GEMINI_MODELS[0]:
                        probe = probe_gemini_api_key(active_key, model=active_model, timeout=3.0)
                    else:
                        probe = probe_gemini_api_key(active_key, timeout=3.0)
                    ai_online = bool(probe.get("ok"))
                    client = getattr(engine, "llm_client", None)
                    if client is not None:
                        client.is_gateway_online = ai_online
                        if not ai_online and hasattr(client, "note_failure"):
                            probe_msg = str(probe.get("message") or "Gemini standby")
                            lower_p = probe_msg.lower()
                            err_kind = "auth" if ("unauthorized" in lower_p or "invalid" in lower_p) else "connection"
                            client.note_failure({
                                "kind": err_kind,
                                "provider": "gemini",
                                "status": 401 if err_kind == "auth" else None,
                                "detail": probe_msg[:200],
                            })
                    msg = "Gemini AI connected." if ai_online else f"Saved. {probe.get('message', 'Gemini standby')}"
                else:
                    msg = "Setup saved (Pure Math standby mode)."

                if engine is not None and hasattr(engine, "_publish_state_snapshot"):
                    engine._publish_state_snapshot()

                self._set_save_launch_stage("starting-engine", "Starting live engine...", 90, "engine")
                self._controller.start_engine_if_needed()

                self._set_save_launch_stage("done", msg, 100, "")
                return {
                    "status": "ok",
                    "ok": True,
                    "ai_online": bool(ai_online),
                    "gemini_key_configured": bool(active_key),
                    "gemini_model": active_model,
                    "preload_intel_articles": active_preload,
                    "message": msg,
                }
            except Exception as exc:
                logger.error("Error saving Gemini credentials & launching arena: %s", exc)
                self._set_save_launch_stage("failed", str(exc), None, "")
                return {"status": "error", "ok": False, "message": str(exc), "ai_online": False}

    def continue_without_key(
        self,
        model: Optional[str] = None,
        preload_articles: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Enters Standby / Pure Math mode cleanly without requiring a Gemini API key."""
        with self._save_launch_exec_lock:
            try:
                cm = self._controller.config_manager
                validated_model: Optional[str] = None
                if model is not None:
                    validated_model = cm.sanitize_model_name(model)
                    if validated_model not in ALLOWED_GEMINI_MODELS:
                        err_msg = f"Unsupported Gemini model: {model!r}"
                        self._set_save_launch_stage("failed", err_msg, 25, "keys")
                        return {"status": "error", "ok": False, "message": err_msg, "ai_online": False}

                self._set_save_launch_stage("syncing-keys", "Entering Pure Math standby...", 35, "keys")
                self.remove_api_key()

                cfg_updates: Dict[str, Any] = {
                    "has_completed_onboarding": True,
                    "skip_ai_mode": True,
                    "last_setup_ts": time.time(),
                }
                if validated_model is not None:
                    cfg_updates["gemini_model"] = validated_model
                if preload_articles is not None:
                    cfg_updates["preload_intel_articles"] = cm.coerce_bool(preload_articles, default=False)
                if cm.save_config(cfg_updates) is False:
                    err_msg = "Failed to save standby configuration."
                    self._set_save_launch_stage("failed", err_msg, 55, "config")
                    return {"status": "error", "ok": False, "message": err_msg, "ai_online": False}

                cfg = cm.load_config()
                raw_m = cm.sanitize_model_name(cfg.get("gemini_model", DEFAULT_GEMINI_MODEL))
                active_model = raw_m if raw_m in ALLOWED_GEMINI_MODELS else DEFAULT_GEMINI_MODEL
                active_preload = cm.coerce_bool(cfg.get("preload_intel_articles", False), default=False)

                engine = getattr(self._controller, "engine", None)
                if engine is not None:
                    client_ref = getattr(engine, "llm_client", None)
                    if client_ref is not None and hasattr(client_ref, "set_models"):
                        client_ref.set_models(active_model, active_model)
                    engine.preload_intel_articles = active_preload
                    if hasattr(engine, "_publish_state_snapshot"):
                        engine._publish_state_snapshot()

                self._set_save_launch_stage("starting-engine", "Starting live engine...", 90, "engine")
                self._controller.start_engine_if_needed()
                msg = "Setup saved (Pure Math standby mode)."
                self._set_save_launch_stage("done", msg, 100, "")
                return {
                    "status": "ok",
                    "ok": True,
                    "ai_online": False,
                    "gemini_key_configured": False,
                    "gemini_model": active_model,
                    "preload_intel_articles": active_preload,
                    "message": msg,
                }
            except Exception as exc:
                logger.error("Error switching to standby mode: %s", exc)
                self._set_save_launch_stage("failed", str(exc), None, "")
                return {"status": "error", "ok": False, "message": str(exc), "ai_online": False}

    def remove_api_key(self) -> Dict[str, Any]:
        """Clears any stored Gemini API key from RAM and config without altering portfolios."""
        try:
            cm = self._controller.config_manager
            cm.set_runtime_api_key("")
            cm.set_gemini_api_key("")
            if callable(self._controller.on_save_api_key):
                try:
                    self._controller.on_save_api_key("")
                except Exception as exc:
                    logger.debug("Platform key clear callback error: %s", exc)
            engine = getattr(self._controller, "engine", None)
            if engine is not None:
                if hasattr(engine, "update_gemini_api_key"):
                    engine.update_gemini_api_key("")
                client = getattr(engine, "llm_client", None)
                if client is not None:
                    client.is_gateway_online = False
                if hasattr(engine, "_publish_state_snapshot"):
                    engine._publish_state_snapshot()
            return {
                "ok": True,
                "gemini_key_configured": False,
                "ai_online": False,
                "message": "Stored Gemini API key removed.",
            }
        except Exception as exc:
            logger.error("Failed to remove API key: %s", exc)
            return {"ok": False, "error": str(exc)}

    def delete_all_local_data(self) -> Dict[str, Any]:
        """Deletes API key, saved preferences, journals, exports, memory, and resets arena state."""
        cleared = []
        try:
            self.remove_api_key()
            cleared.append("api_key")
            cm = self._controller.config_manager
            engine = getattr(self._controller, "engine", None)
            if engine is not None:
                with engine.lock:
                    engine.fill_records = []
                    engine.evolution_events = []
                    engine.tv_champion = {}
                    engine.broker.reset_seq(0)
                if hasattr(engine, "storage"):
                    try:
                        engine.storage.clear_session_snapshot()
                    except Exception:
                        pass
            self._controller.reset_engine()
            engine = getattr(self._controller, "engine", None)
            if engine is not None:
                with engine.lock:
                    engine.fill_records = []
                    engine.evolution_events = []
                    engine.tv_champion = {}
                    engine.broker.reset_seq(0)
                if hasattr(engine, "storage"):
                    try:
                        engine.storage.clear_session_snapshot()
                    except Exception:
                        pass
            cleared.append("arena_state")

            try:
                if cm.config_file.exists():
                    cm.config_file.unlink()
                cm.set_runtime_api_key("")
                with cm._io_lock:
                    cm._config_cache_key = None
                    cm._config_cache = None
                cleared.append("config")
            except Exception as exc:
                logger.debug("Config delete warning: %s", exc)

            for d, tag in ((app_paths.get_exports_dir(), "exports"), (app_paths.get_memory_dir(), "memory")):
                try:
                    if d.is_dir():
                        shutil.rmtree(d, ignore_errors=True)
                    cleared.append(tag)
                except Exception as exc:
                    logger.debug("Directory cleanup warning (%s): %s", tag, exc)

            log_dir = app_paths.get_log_dir()
            root_logger = logging.getLogger()
            for handler in list(root_logger.handlers):
                if isinstance(handler, logging.FileHandler):
                    try:
                        handler.flush()
                        handler.close()
                    except Exception:
                        pass
                    root_logger.removeHandler(handler)
            if log_dir.is_dir():
                for lf in log_dir.glob("tradebot0.log*"):
                    try:
                        lf.unlink()
                    except OSError:
                        pass
            configure_logging(log_dir)
            cleared.append("logs")

            return {
                "ok": True,
                "cleared": cleared,
                "gemini_key_configured": False,
                "ai_online": False,
                "message": "All local TradeBot0 data deleted.",
            }
        except Exception as exc:
            logger.error("Failed to delete all local data: %s", exc)
            return {"ok": False, "error": str(exc), "cleared": cleared}
