"""Compliance audit regression tests for the Windows desktop client."""
from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from unittest.mock import patch

import src.gui.dashboard as dashboard_mod
from src.gui.dashboard import ArenaDashboard, _ArenaBridgeApi, _load_asset
from src.intelligence.config_manager import ConfigManager, DPAPI_PREFIX
from src.intelligence.ingestion import SEC_EDGAR_USER_AGENT
from src.logging_setup import configure_logging

ROOT = Path(__file__).resolve().parent.parent


def test_legal_and_license_files_present():
    for name in ("LICENSE", "PRIVACY.md", "TERMS.md", "THIRD_PARTY_LICENSES.md"):
        p = ROOT / name
        assert p.exists(), f"Missing {name}"
        text = p.read_text(encoding="utf-8")
        assert len(text) > 100
    assert "will095614" in (ROOT / "PRIVACY.md").read_text(encoding="utf-8")
    assert "https://github.com/will095614/TradeBot0/issues" in (ROOT / "TERMS.md").read_text(encoding="utf-8")


def test_windows_api_key_dpapi_encryption_and_data_deletion(tmp_path):
    assert DPAPI_PREFIX == "dpapi:v1:"
    cm = ConfigManager(data_dir=tmp_path / "data")
    assert cm.loads_articles_ahead() is True  # since 4.2; the privacy policy says so, and Settings switches it off
    cm.set_gemini_api_key("AIzaSyDpapiComplianceTest99")

    raw = json.loads((tmp_path / "data" / "system_config.json").read_text(encoding="utf-8"))
    stored_val = raw.get("gemini_api_key", "")
    assert stored_val != "AIzaSyDpapiComplianceTest99"
    if os.name == "nt":
        assert stored_val.startswith("dpapi:v1:")

    cm2 = ConfigManager(data_dir=tmp_path / "data")
    assert cm2.get_gemini_api_key() == "AIzaSyDpapiComplianceTest99"


def test_windows_dpapi_auto_migrates_plaintext_on_load(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True)
    cfg_file = data_dir / "system_config.json"
    cfg_file.write_text(
        json.dumps({"gemini_api_key": "AIzaSyLegacyPlaintextKey42", "has_completed_onboarding": True}),
        encoding="utf-8",
    )

    cm = ConfigManager(data_dir=data_dir)
    loaded = cm.load_config()
    assert loaded["gemini_api_key"] == "AIzaSyLegacyPlaintextKey42"

    raw_text = cfg_file.read_text(encoding="utf-8")
    raw_json = json.loads(raw_text)
    if os.name == "nt":
        assert raw_json["gemini_api_key"].startswith("dpapi:v1:")
        assert "AIzaSyLegacyPlaintextKey42" not in raw_text

    cm2 = ConfigManager(data_dir=data_dir)
    assert cm2.get_gemini_api_key() == "AIzaSyLegacyPlaintextKey42"


def test_windows_bridge_privacy_and_legal_actions(tmp_path):
    dash = ArenaDashboard()
    dash.config_manager = ConfigManager(data_dir=tmp_path / "data")
    bridge = _ArenaBridgeApi(dash)
    try:
        doc = bridge.get_legal_doc("privacy")
        assert doc["ok"] is True
        assert "TradeBot0 Privacy Policy" in doc["content"]

        with patch.object(dash.engine, "start_live_loop"):
            st = bridge.continue_without_key()
        assert st["status"] == "ok"
        assert st["skip_ai_mode"] is True

        dash.config_manager.set_gemini_api_key("AIzaSyDeleteMe12345")
        rem = bridge.remove_api_key()
        assert rem["ok"] is True
        assert rem["gemini_key_configured"] is False
        assert dash.config_manager.get_gemini_api_key() == ""

        wiped = bridge.delete_all_local_data()
        assert wiped["ok"] is True
        assert wiped["gemini_key_configured"] is False
    finally:
        dash.engine.stop()


def test_sec_edgar_user_agent_and_log_path_redaction(tmp_path, monkeypatch, caplog):
    assert SEC_EDGAR_USER_AGENT == "TradeBot0 will095614@gmail.com"
    log_dir = configure_logging(log_dir=tmp_path / "logs")
    log_file = log_dir / "tradebot0.log"
    assert log_file.exists()
    content = log_file.read_text(encoding="utf-8")
    assert str(tmp_path) not in content
    for handler in list(logging.getLogger().handlers):
        if isinstance(handler, logging.FileHandler):
            handler.close()
            logging.getLogger().removeHandler(handler)

    fake_home = tmp_path / "home_user"
    fake_assets = fake_home / "bundle_assets"
    fake_assets.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))
    monkeypatch.setattr(dashboard_mod, "_ASSETS_DIR", fake_assets)
    with caplog.at_level(logging.ERROR, logger="src.gui.dashboard"):
        assert _load_asset("nonexistent.html") == ""
    assert str(fake_home) not in caplog.text


def test_reset_modal_copy_matches_engine_behavior():
    page = (ROOT / "src" / "gui" / "assets" / "app.js").read_text(encoding="utf-8")
    question = page.split("reset: () => [", 1)[1].split("]]", 1)[0]
    assert "go back to $100,000 and open positions close" in question
    assert "Evolved settings, trade history and preferences stay" in question


def test_zero_unlicensed_brand_strings_in_windows_src():
    src_root = ROOT / "src"
    # The page draws its own pictures; the only image files are the app's icon and splash.
    pictures = {p.name for p in (src_root / "gui" / "assets").iterdir() if p.suffix in {".png", ".ico", ".webp", ".jpg", ".svg"}}
    assert pictures == {"app_icon.ico", "app_icon.png", "splash_logo.png"}
    for p in src_root.rglob("*"):
        if p.is_file() and p.suffix in {".py", ".html", ".css", ".js"}:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            assert not re.search(r"horizonx|grainient", txt, re.IGNORECASE), f"Unlicensed ref in {p}"


def test_inno_setup_and_spec_compliance():
    iss = (ROOT / "TradeBot0.iss").read_text(encoding="utf-8")
    assert 'MyAppPublisher "will095614"' in iss
    assert "https://github.com/will095614/TradeBot0/issues" in iss
    # A formatted copy of TERMS.md; test_installer.py checks that they match.
    assert "InfoBeforeFile=installer\\terms.rtf" in iss
    assert "PRIVACY.md" in iss
    assert "THIRD_PARTY_LICENSES.md" in iss
    assert "CurUninstallStepChanged" in iss
    assert "{userappdata}\\TradeBot0" in iss
