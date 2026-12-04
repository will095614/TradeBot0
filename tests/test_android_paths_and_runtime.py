from __future__ import annotations

from decimal import Decimal
import json
import os
import sys
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest

from src import android_runtime, app_paths
from src.version import APP_VERSION
from src.arena.evolution import GeneticEvolver
from src.arena.leaderboard import CompetitorStats
from src.data.persistence import ArenaStorage
from src.data.timemachine import TimeMachineArena
from src.gui.bridge_service import BRIDGE_METHODS
from src.intelligence.config_manager import ConfigManager
from src.logging_setup import configure_logging, get_log_dir


@pytest.fixture(autouse=True)
def _clean_runtime():
    android_runtime.reset_runtime_for_tests()
    yield
    android_runtime.reset_runtime_for_tests()


def test_app_paths_consolidates_all_five_modules(tmp_path, monkeypatch):
    monkeypatch.delenv("ARENA_MEMORY_DIR", raising=False)
    monkeypatch.setenv(app_paths.ENV_DATA_DIR, str(tmp_path))

    storage = ArenaStorage()
    try:
        assert Path(storage.db_path) == tmp_path / "data" / "arena_history.db"
    finally:
        storage.close()

    cm = ConfigManager()
    assert cm.config_file == tmp_path / "data" / "system_config.json"
    assert get_log_dir() == tmp_path / "logs"

    GeneticEvolver.save_history(1, [{"generation": 1, "winner": "test"}])
    assert (tmp_path / "memory" / "arena_history.json").is_file()

    tm = TimeMachineArena()
    sample_stat = CompetitorStats(
        rank=1,
        portfolio_id="comp_agg",
        name="Aggressive Momentum",
        equity=Decimal("101000.00"),
        roi_pct=Decimal("1.00"),
        max_drawdown_pct=Decimal("0.50"),
        sharpe_ratio=1.5,
        sortino_ratio=2.0,
        profit_factor=1.8,
        win_rate_pct=Decimal("60.0"),
        total_trades=5,
        closed_trades=3,
        current_qty=Decimal("0"),
        cash=Decimal("101000.00"),
        fitness_score=1.25,
        status="ACTIVE",
    )
    tm._generate_post_mortem_report([sample_stat], bar_count=10, generation=1)
    assert (tmp_path / "memory" / "arena_report.md").is_file()


def test_android_runtime_boots_without_desktop_or_scientific_deps(tmp_path, monkeypatch):
    for blocked in ("pandas", "numpy", "yfinance", "ccxt", "pywebview", "clr"):
        monkeypatch.setitem(sys.modules, blocked, None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    opened_urls = []
    saved_vault_keys = []

    res = android_runtime.init_runtime(
        data_dir=str(tmp_path),
        initial_api_key="AIzaSyTestInMemoryOnlyKey1234",
        auto_start_engine=False,
        on_open_external_url=lambda u: (opened_urls.append(u) or True),
        on_save_api_key=lambda k: (saved_vault_keys.append(k) or True),
    )
    assert res["ok"] is True
    assert res["version"] == APP_VERSION

    # Key must stay in memory only: NEVER in system_config.json or os.environ
    assert "GEMINI_API_KEY" not in os.environ
    cfg_path = tmp_path / "data" / "system_config.json"
    if cfg_path.exists():
        assert "AIzaSyTestInMemoryOnlyKey1234" not in cfg_path.read_text(encoding="utf-8")

    # Unknown / private methods are rejected
    bad = json.loads(android_runtime.call_bridge_json("_run_manual_evolve", "[]"))
    assert bad["ok"] is False

    # Allowlist on open_external_url
    blocked_url = json.loads(
        android_runtime.call_bridge_json("open_external_url", json.dumps(["https://evil.example/phish"]))
    )
    assert blocked_url["ok"] is True
    assert blocked_url["data"]["status"] == "error"
    assert opened_urls == []

    allowed_url = json.loads(
        android_runtime.call_bridge_json("open_external_url", json.dumps(["https://aistudio.google.com/apikey"]))
    )
    assert allowed_url["data"]["status"] == "ok"
    assert opened_urls == ["https://aistudio.google.com/apikey"]

    # Mock network calls and exercise all 25 methods
    with patch("src.gui.bridge_service.probe_gemini_api_key", return_value={"ok": True, "message": "Connected", "latency_ms": 42}), \
         patch("src.update_checker.requests.get", side_effect=OSError("offline")):
        assert len(BRIDGE_METHODS) == 25
        calls = [
            ("get_state", "[]"),
            ("get_state_delta", "[false]"),
            ("evolve_now", "[]"),
            ("toggle_pause", "[]"),
            ("toggle_auto_evolve", "[]"),
            ("set_evolve_interval", "[3600]"),
            ("reset_arena", "[]"),
            ("continue_without_key", "[]"),
            ("start_live_trading", "[]"),
            ("refresh_intel_digest", "[]"),
            ("get_event_article", '["missing_evt"]'),
            ("get_event_article_progress", '["missing_evt"]'),
            ("toggle_fullscreen", "[]"),
            ("cancel_shutdown_prompt", "[]"),
            ("open_external_url", '["https://aistudio.google.com/apikey"]'),
            ("check_for_updates", "[]"),
            ("get_setup_status", "[]"),
            ("test_api_key", '["gemini", "AIzaSyProbeKey12345"]'),
            ("get_save_launch_status", "[]"),
            ("update_ai_preferences", '["gemini-2.5-flash", false]'),
            ("export_trade_journal", '["csv"]'),
            ("remove_api_key", "[]"),
            ("delete_all_local_data", "[]"),
            ("save_and_launch", json.dumps([{"gemini": "AIzaSySavedVaultKey9999"}])),
            ("shutdown", "[true]"),
        ]
        assert {m for m, _ in calls} == BRIDGE_METHODS
        for method, args_json in calls:
            env = json.loads(android_runtime.call_bridge_json(method, args_json))
            assert env["ok"] is True, f"{method} failed: {env}"

    assert "AIzaSySavedVaultKey9999" in saved_vault_keys
    assert "GEMINI_API_KEY" not in os.environ
    saved_cfg = json.loads((tmp_path / "data" / "system_config.json").read_text(encoding="utf-8"))
    assert saved_cfg.get("gemini_api_key", "") == ""
    assert saved_cfg.get("has_completed_onboarding") is True

    # Debug log zip export excludes DB/config/keys
    configure_logging(tmp_path / "logs")
    zip_res = android_runtime.export_debug_logs_zip()
    assert zip_res["ok"] is True
    with zipfile.ZipFile(zip_res["path"], "r") as zf:
        names = zf.namelist()
        assert any(n.startswith("tradebot0.log") for n in names)
        assert not any(n.endswith(".db") or "system_config" in n for n in names)
