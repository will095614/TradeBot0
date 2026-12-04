from __future__ import annotations

import asyncio
from pathlib import Path
import re

from src.intelligence.gemini_client import GeminiClient
from src.intelligence.ingestion import IntelligenceHarvester, RawEvent
from src.intelligence.macro_commander import (
    ARTICLE_SECTION_HEADINGS,
    DEFAULT_ACTIVE_HEADLINE,
    MacroCommander,
    build_event_article_prompts,
)

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_CJK_ESCAPE_RE = re.compile(r"\\u[4-9a-fA-F][0-9a-fA-F]{3}")
_CJK_HTML_ENTITY_RE = re.compile(r"&#x[4-9a-fA-F][0-9a-fA-F]{3};")


def test_zero_cjk_in_v1_english_targets():
    root = Path(__file__).resolve().parent.parent
    targets = (
        root / "src" / "intelligence" / "ingestion.py",
        root / "src" / "intelligence" / "macro_commander.py",
        root / "src" / "gui" / "view_model.py",
        root / "src" / "gui" / "assets" / "app.js",
        root / "src" / "gui" / "assets" / "index.html",
        root / "android" / "app" / "src" / "main" / "assets" / "mobile_app.html",
        root / "android" / "app" / "src" / "main" / "assets" / "mobile_app.css",
        root / "android" / "app" / "src" / "main" / "assets" / "mobile_app.js",
        root / "android" / "app" / "src" / "main" / "assets" / "android_bridge_shim.js",
    )
    for path in targets:
        text = path.read_text(encoding="utf-8")
        assert not _CJK_RE.search(text), f"Raw CJK character found in {path.name}"
        # Strip the intentional regex range [\u4e00-\u9fff] used to normalize legacy CJK snapshots
        cleaned = text.replace(r"[\u4e00-\u9fff]", "")
        assert not _CJK_ESCAPE_RE.search(cleaned), f"Unicode-escaped CJK literal found in {path.name}"
        assert not _CJK_HTML_ENTITY_RE.search(cleaned), f"HTML hex CJK entity found in {path.name}"

    app_js = (root / "src" / "gui" / "assets" / "app.js").read_text(encoding="utf-8")
    assert "hasZhNews" not in app_js
    assert "hasIntelEvents" in app_js


def test_english_intelligence_pipeline_and_article_prompts():
    client = GeminiClient(api_key="AIzaSyDummyKey123456")
    client.is_gateway_online = False
    harvester = IntelligenceHarvester(client)

    raw = RawEvent(
        title="Ethereum spot ETF inflows surge $240 million after Fed pause",
        source="CoinDesk",
        domain="crypto",
        url="https://example.invalid/eth",
        timestamp=1700000000.0,
        raw_content="Spot Ether funds saw $240 million in daily net inflows.",
    )
    events = asyncio.run(harvester.process_batch([raw]))
    assert len(events) == 1
    evt = events[0]
    assert not _CJK_RE.search(evt.headline_zh)
    assert not _CJK_RE.search(evt.summary)
    assert "Ethereum" in evt.summary or "ETH" in evt.summary

    sys_p, user_p = build_event_article_prompts({
        "source": "CoinDesk",
        "raw_title": raw.title,
        "headline": evt.headline_zh,
        "summary": evt.summary,
    })
    assert "English" in sys_p
    for heading in ARTICLE_SECTION_HEADINGS:
        assert heading in sys_p
    assert not _CJK_RE.search(sys_p)
    assert not _CJK_RE.search(user_p)

    mc = MacroCommander(client)
    assert not _CJK_RE.search(mc.current_state.active_headline)
    assert mc.current_state.active_headline == DEFAULT_ACTIVE_HEADLINE


def test_english_llm_process_batch_accepts_english_without_cjk_rejection():
    client = GeminiClient(api_key="AIzaSyDummyKey123456")
    client.is_gateway_online = True
    captured = {}

    async def fake_chat_json(**kwargs):
        captured["system_prompt"] = kwargs["system_prompt"]
        captured["user_prompt"] = kwargs["user_prompt"]
        return {
            "events": [
                {
                    "index": 1,
                    "entities_tickers": ["ETH", "FED"],
                    "urgency_score": 7,
                    "sentiment_score": 0.45,
                    "headline": "Fed pause lifts Ethereum spot ETF demand",
                    "summary": "Digital asset funds logged strong inflows following stable rate guidance.",
                }
            ]
        }

    client.chat_json = fake_chat_json  # type: ignore[method-assign]
    harvester = IntelligenceHarvester(client)
    raw = RawEvent(
        title="Ether climbs as Fed holds rates steady",
        source="CoinDesk",
        domain="crypto",
        url="https://example.invalid/eth2",
        timestamp=1700000000.0,
    )
    events = asyncio.run(harvester.process_batch([raw]))
    assert len(events) == 1
    assert events[0].headline_zh == "Fed pause lifts Ethereum spot ETF demand"
    assert events[0].summary == "Digital asset funds logged strong inflows following stable rate guidance."
    assert "concise English" in captured["system_prompt"]
    assert not _CJK_RE.search(captured["system_prompt"])
    assert not _CJK_RE.search(captured["user_prompt"])


def test_v2_mobile_frontend_contracts():
    from src.version import APP_VERSION

    assert APP_VERSION == "V2.1.0"

    root = Path(__file__).resolve().parent.parent
    html_text = (root / "android" / "app" / "src" / "main" / "assets" / "mobile_app.html").read_text(encoding="utf-8")
    css_text = (root / "android" / "app" / "src" / "main" / "assets" / "mobile_app.css").read_text(encoding="utf-8")
    js_text = (root / "android" / "app" / "src" / "main" / "assets" / "mobile_app.js").read_text(encoding="utf-8")
    main_kt = (
        root / "android" / "app" / "src" / "main" / "java" / "com" / "tradebot0" / "android" / "MainActivity.kt"
    ).read_text(encoding="utf-8")

    # Responsive viewport (WCAG SC 1.4.4 scaling) + bundled Inter/JetBrains Mono fonts + no fontScale/textZoom locks
    fonts_dir = root / "android" / "app" / "src" / "main" / "assets" / "fonts"
    assert (fonts_dir / "Inter-Latin.woff2").is_file()
    assert (fonts_dir / "JetBrainsMono-Latin.woff2").is_file()
    assert "width=device-width, initial-scale=1.0" in html_text
    assert "user-scalable=no" not in html_text
    assert "TB0Sans" in css_text and "TB0Mono" in css_text
    assert "text-size-adjust: 100%" not in css_text
    assert "fontScale = 1.0f" not in main_kt
    assert "textZoom = 100" not in main_kt

    # Centered Liquid Glass strategy popup + vertical scrolling + stretched cards + dynamic concentric radii
    assert "overflow-y: auto;" in css_text
    assert "align-items: stretch;" in css_text
    assert ".lg-modal-backdrop" in css_text and ".lg-modal-panel" in css_text
    assert "tb0ModalPop" in css_text
    assert "lg-modal-panel" in js_text
    assert "--tb0-screen-radius-bottom" in css_text
    assert "--tb0-sheet-radius-bottom" in css_text

    # Unslop & GPU tile memory hygiene: zero idle loops, overshoot bounce curves, or blur(56px) orbs
    for banned in ("lg-drift", "lg-sheen-sweep", "lg-meniscus", "1.56", "1.12", "blur(56px)"):
        assert banned not in css_text
    assert not re.search(r"\binfinite\b", css_text)

    # Native Android RoundedCorner + safe-area inset injection + documentElement null guard
    assert "RoundedCorner" in main_kt
    assert "document.documentElement" in main_kt and "if (!el || !el.style) return;" in main_kt
    for css_var in ("--tb0-screen-radius-bottom", "--tb0-safe-top", "--tb0-safe-bottom"):
        assert css_var in main_kt

    # Mobile JS wires core bridge calls, flicker-free live sheet updates & Android back handler
    assert "updateOpenSheetLive" in js_text
    for sym in (
        "get_state_delta",
        "get_setup_status",
        "save_and_launch",
        "test_api_key",
        "update_ai_preferences",
        "toggle_pause",
        "evolve_now",
        "toggle_auto_evolve",
        "set_evolve_interval",
        "reset_arena",
        "refresh_intel_digest",
        "get_event_article",
        "export_trade_journal",
        "check_for_updates",
        "shutdown",
        "tb0HandleAndroidBack",
        "stateEpoch",
        "articleReqSeq",
        "legalReqSeq",
        "winPct",
    ):
        assert sym in js_text, f"Missing {sym} in mobile_app.js"

    for css_tok in ("tb0SpinOnce", "tb0FadeOut", "tb0ModalPopOut", ".sheet-subcard", "color-mix"):
        assert css_tok in css_text, f"Missing {css_tok} in mobile_app.css"


def test_bridge_service_audit_fixes(tmp_path, monkeypatch) -> None:
    import sys
    from pathlib import Path

    root = str(Path(__file__).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)
    from src import app_paths
    import src.gui.bridge_service as bridge_mod

    monkeypatch.setattr(app_paths, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(app_paths, "get_exports_dir", lambda: tmp_path / "exports")

    probed: list[tuple[str, str | None]] = []

    def _fake_probe(api_key: str, model: str | None = None, timeout: float = 10.0) -> dict:
        probed.append((api_key, model))
        return {"ok": True, "message": "Mocked OK", "model": model or "gemini-2.5-flash"}

    monkeypatch.setattr(bridge_mod, "probe_gemini_api_key", _fake_probe)

    ctrl = bridge_mod.ArenaController(
        persist_key_to_file=False,
        skip_legacy_omniroute_migration=True,
        initial_api_key="AIzaSyDummyKey123456",
    )
    try:
        full_state = ctrl.bridge.get_state()
        assert isinstance(full_state.get("evolution_running"), bool)
        delta_state = ctrl.bridge.get_state_delta(force_full=False)
        assert isinstance(delta_state.get("evolution_running"), bool)

        probe_res = ctrl.bridge.test_api_key("gemini", "")
        assert probe_res["ok"] is True
        assert probed and probed[-1][0] == "AIzaSyDummyKey123456"

        ctrl.engine.live_orders_enabled = True
        ctrl.reset_engine()
        assert ctrl.engine.live_orders_enabled is True

        standby = ctrl.bridge.continue_without_key()
        assert standby["ok"] is True
        cfg = ctrl.config_manager.load_config()
        assert cfg.get("skip_ai_mode") is True
        assert ctrl.config_manager.get_gemini_api_key() == ""
    finally:
        ctrl.stop()

