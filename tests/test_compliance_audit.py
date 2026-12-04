"""Compliance audit regression tests for the Windows desktop client."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from unittest.mock import patch

from src.gui.dashboard import ArenaDashboard, _ArenaBridgeApi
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
    cm = ConfigManager(data_dir=tmp_path / "data")
    assert cm.get_preload_intel_articles() is False
    cm.set_gemini_api_key("AIzaSyDpapiComplianceTest99")

    raw = json.loads((tmp_path / "data" / "system_config.json").read_text(encoding="utf-8"))
    stored_val = raw.get("gemini_api_key", "")
    assert stored_val != "AIzaSyDpapiComplianceTest99"
    if os.name == "nt":
        assert stored_val.startswith(DPAPI_PREFIX)

    cm2 = ConfigManager(data_dir=tmp_path / "data")
    assert cm2.get_gemini_api_key() == "AIzaSyDpapiComplianceTest99"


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


def test_sec_edgar_user_agent_and_log_path_redaction(tmp_path):
    assert SEC_EDGAR_USER_AGENT == "TradeBot0 will095614@gmail.com"
    log_dir = configure_logging(log_dir=tmp_path / "logs")
    log_file = log_dir / "tradebot0.log"
    assert log_file.exists()
    content = log_file.read_text(encoding="utf-8")
    assert str(tmp_path) not in content


def test_zero_unlicensed_brand_strings_in_windows_src():
    src_root = ROOT / "src"
    assert not (src_root / "gui" / "assets" / "grainient_obsidian.webp").exists()
    assert (src_root / "gui" / "assets" / "obsidian_mist.webp").exists()
    for p in src_root.rglob("*"):
        if p.is_file() and p.suffix in {".py", ".html", ".css", ".js"}:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            assert not re.search(r"horizonx|grainient", txt, re.IGNORECASE), f"Unlicensed ref in {p}"


def test_inno_setup_and_spec_compliance():
    iss = (ROOT / "TradeBot0.iss").read_text(encoding="utf-8")
    assert 'MyAppPublisher "will095614"' in iss
    assert "https://github.com/will095614/TradeBot0/issues" in iss
    assert "InfoBeforeFile=TERMS.md" in iss
    assert "PRIVACY.md" in iss
    assert "THIRD_PARTY_LICENSES.md" in iss
    assert "CurUninstallStepChanged" in iss
    assert "{userappdata}\\TradeBot0" in iss
