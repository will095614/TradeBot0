"""Compliance audit regression tests for TradeBot0 for Android."""
from __future__ import annotations

import logging
import re
from pathlib import Path

from src import app_paths
from src.gui.bridge_service import ArenaController, BRIDGE_METHODS
from src.intelligence.config_manager import ConfigManager
from src.intelligence.ingestion import SEC_EDGAR_USER_AGENT
from src.logging_setup import configure_logging

ROOT = Path(__file__).resolve().parent.parent


def test_android_legal_and_license_files_and_gradle_bundling():
    for name in ("LICENSE", "PRIVACY.md", "TERMS.md", "THIRD_PARTY_LICENSES.md"):
        p = ROOT / name
        assert p.exists(), f"Missing {name} in Android repo"
        assert len(p.read_text(encoding="utf-8")) > 100
    gradle = (ROOT / "android" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    for name in ("LICENSE", "PRIVACY.md", "TERMS.md", "THIRD_PARTY_LICENSES.md"):
        assert name in gradle
    assert '"legal"' in gradle


def test_android_manifest_security_and_scaling_locks_removed():
    manifest = (ROOT / "android" / "app" / "src" / "main" / "AndroidManifest.xml").read_text(encoding="utf-8")
    assert 'android:allowBackup="false"' in manifest
    assert 'screenOrientation="portrait"' not in manifest

    main_kt = (ROOT / "android" / "app" / "src" / "main" / "java" / "com" / "tradebot0" / "android" / "MainActivity.kt").read_text(encoding="utf-8")
    assert "fontScale = 1.0f" not in main_kt
    assert "textZoom = 100" not in main_kt
    assert "setAcceptCookie(false)" in main_kt
    assert "setAcceptThirdPartyCookies(webView, false)" in main_kt
    assert "clearWebViewLocalData" in main_kt

    upd_kt = (ROOT / "android" / "app" / "src" / "main" / "java" / "com" / "tradebot0" / "android" / "platform" / "UpdateInstaller.kt").read_text(encoding="utf-8")
    assert "cleanupCachedUpdates" in upd_kt
    assert "if (exp.isNotEmpty())" not in upd_kt
    assert "SHA256_REGEX.matches(exp)" in upd_kt

    exp_kt = (ROOT / "android" / "app" / "src" / "main" / "java" / "com" / "tradebot0" / "android" / "platform" / "ExportManager.kt").read_text(encoding="utf-8")
    assert "pruneOldExports" in exp_kt

    client_kt = (ROOT / "android" / "app" / "src" / "main" / "java" / "com" / "tradebot0" / "android" / "bridge" / "PythonEngineClient.kt").read_text(encoding="utf-8")
    assert 'copy.put("gemini", "")' in client_kt
    assert "removeApiKey" in client_kt
    assert "deleteAllLocalData" in client_kt


def test_android_python_privacy_and_defaults(tmp_path):
    assert SEC_EDGAR_USER_AGENT == "TradeBot0 will095614@gmail.com"
    assert "remove_api_key" in BRIDGE_METHODS
    assert "delete_all_local_data" in BRIDGE_METHODS
    assert "continue_without_key" in BRIDGE_METHODS

    app_paths.set_base_dir(tmp_path)
    try:
        log_dir = configure_logging(app_paths.get_log_dir())
        rotated = log_dir / "tradebot0.log.1"
        rotated.write_text("OLD_SENTINEL_LOG_LINE\n", encoding="utf-8")
        (log_dir / "tradebot0.log").write_text("ACTIVE_SENTINEL_LOG_LINE\n", encoding="utf-8")

        cm = ConfigManager(persist_key_to_file=False)
        assert cm.get_preload_intel_articles() is False
        ctrl = ArenaController(
            persist_key_to_file=False,
            initial_api_key="AIzaSyAndroidCompliance777",
        )
        try:
            st0 = ctrl.bridge.get_setup_status()
            assert st0["preload_intel_articles"] is False
            assert st0["gemini_key_configured"] is True

            rem = ctrl.bridge.remove_api_key()
            assert rem["ok"] is True
            assert rem["gemini_key_configured"] is False
            assert ctrl.config_manager.get_gemini_api_key() == ""

            wiped = ctrl.bridge.delete_all_local_data()
            assert wiped["ok"] is True
            assert wiped["gemini_key_configured"] is False
            assert "logs" in wiped["cleared"]
            assert not rotated.exists()
            fresh_log = (log_dir / "tradebot0.log").read_text(encoding="utf-8")
            assert "ACTIVE_SENTINEL_LOG_LINE" not in fresh_log
        finally:
            ctrl.stop()
    finally:
        for handler in list(logging.getLogger().handlers):
            if isinstance(handler, logging.FileHandler):
                handler.close()
                logging.getLogger().removeHandler(handler)
        app_paths.set_base_dir(None)


def test_zero_unlicensed_brand_strings_in_android_repo():
    assert not (ROOT / "src" / "gui" / "assets" / "grainient_obsidian.webp").exists()
    assert (ROOT / "src" / "gui" / "assets" / "obsidian_mist.webp").exists()
    for base in (ROOT / "src", ROOT / "android" / "app" / "src" / "main"):
        for p in base.rglob("*"):
            if p.is_file() and p.suffix in {".py", ".html", ".css", ".js", ".kt", ".xml"}:
                txt = p.read_text(encoding="utf-8", errors="ignore")
                assert not re.search(r"horizonx|grainient", txt, re.IGNORECASE), f"Unlicensed ref in {p}"
