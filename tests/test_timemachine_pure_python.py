from __future__ import annotations

import asyncio
from decimal import Decimal
import math
from pathlib import Path
import random
from typing import Any, Dict, List

import pytest

from src.data import timemachine
from src.data.timemachine import MonteCarloOddsEvaluator
from src.intelligence.gemini_client import GeminiClient
from src.intelligence.ingestion import RawEvent
from src.intelligence.macro_commander import MacroCommander


def _make_sample_candles(n: int = 60, start_price: float = 1700.0) -> List[Dict[str, Any]]:
    rng = random.Random(42)
    candles: List[Dict[str, Any]] = []
    price = start_price
    t0 = 1700000000
    for i in range(n):
        ret = rng.gauss(0.0001, 0.0018)
        price = max(100.0, round(price * math.exp(ret), 2))
        candles.append({"t": t0 + i * 60, "c": price})
    return candles


def test_pure_python_monte_carlo_empirical_long_short(monkeypatch):
    monkeypatch.setattr(timemachine, "np", None)
    ev = MonteCarloOddsEvaluator(seed=19)
    candles = _make_sample_candles(60)

    long_odds = ev.evaluate_bracket(
        entry_price=Decimal("1705.00"),
        stop_loss=Decimal("1695.00"),
        take_profit=Decimal("1725.00"),
        atr=Decimal("2.50"),
        recent_candles=candles,
        n_sims=1000,
        n_steps=120,
    )
    assert "NumPy unavailable" not in long_odds.verdict
    assert long_odds.target_prob is not None
    assert long_odds.stop_prob is not None
    assert long_odds.neither_prob is not None
    assert long_odds.expected_r is not None
    assert long_odds.green_prob is not None
    assert long_odds.decided_win_rate is not None
    assert abs((long_odds.target_prob + long_odds.stop_prob + long_odds.neither_prob) - 1.0) < 1e-6
    assert long_odds.verdict.startswith(("Passed EV Gate", "Blocked by EV Gate"))

    short_odds = ev.evaluate_bracket(
        entry_price=Decimal("1705.00"),
        stop_loss=Decimal("1715.00"),
        take_profit=Decimal("1685.00"),
        atr=Decimal("2.50"),
        recent_candles=candles,
        n_sims=1000,
        n_steps=120,
    )
    assert "NumPy unavailable" not in short_odds.verdict
    assert short_odds.target_prob is not None and short_odds.stop_prob is not None
    assert abs((short_odds.target_prob + short_odds.stop_prob + short_odds.neither_prob) - 1.0) < 1e-6


def test_pure_python_student_t_fallback_uncapped_and_invalid(monkeypatch):
    monkeypatch.setattr(timemachine, "np", None)
    candles_short = _make_sample_candles(10)

    ev1 = MonteCarloOddsEvaluator(seed=77)
    ev2 = MonteCarloOddsEvaluator(seed=77)

    o1 = ev1.evaluate_bracket(
        entry_price=Decimal("1700.00"),
        stop_loss=Decimal("1690.00"),
        take_profit=None,
        atr=Decimal("2.00"),
        recent_candles=candles_short,
        n_sims=501,
        n_steps=60,
    )
    o2 = ev2.evaluate_bracket(
        entry_price=Decimal("1700.00"),
        stop_loss=Decimal("1690.00"),
        take_profit=None,
        atr=Decimal("2.00"),
        recent_candles=candles_short,
        n_sims=501,
        n_steps=60,
    )
    assert "NumPy unavailable" not in o1.verdict
    assert o1.r_multiple == 1.8
    assert o1.r_multiple_is_assumption is True
    assert o1.target_prob == o2.target_prob
    assert o1.stop_prob == o2.stop_prob
    assert o1.expected_r == o2.expected_r

    inv_eq = ev1.evaluate_bracket(Decimal("1700.00"), Decimal("1700.00"), Decimal("1720.00"))
    assert inv_eq.passed is False
    assert "Invalid" in inv_eq.verdict

    inv_tp = ev1.evaluate_bracket(Decimal("1700.00"), Decimal("1690.00"), Decimal("1680.00"))
    assert inv_tp.passed is False
    assert "wrong side" in inv_tp.verdict


def test_pure_python_matches_numpy_monte_carlo_statistically(monkeypatch):
    np_mod = pytest.importorskip("numpy")
    candles = _make_sample_candles(80)

    monkeypatch.setattr(timemachine, "np", np_mod)
    ev_np = MonteCarloOddsEvaluator(seed=19)
    res_np = ev_np.evaluate_bracket(
        entry_price=Decimal("1700.00"),
        stop_loss=Decimal("1692.00"),
        take_profit=Decimal("1716.00"),
        recent_candles=candles,
        n_sims=2000,
        n_steps=90,
    )

    monkeypatch.setattr(timemachine, "np", None)
    ev_py = MonteCarloOddsEvaluator(seed=19)
    res_py = ev_py.evaluate_bracket(
        entry_price=Decimal("1700.00"),
        stop_loss=Decimal("1692.00"),
        take_profit=Decimal("1716.00"),
        recent_candles=candles,
        n_sims=2000,
        n_steps=90,
    )

    assert res_np.target_prob is not None and res_py.target_prob is not None
    assert res_np.stop_prob is not None and res_py.stop_prob is not None
    assert abs(res_py.target_prob - res_np.target_prob) <= 0.06
    assert abs(res_py.stop_prob - res_np.stop_prob) <= 0.06


def test_macro_commander_early_event_ingestion_and_status_sync():
    client = GeminiClient(api_key="AIzaSyDummyKey123456")
    client.is_gateway_online = False

    async def fake_health() -> bool:
        client.is_gateway_online = True
        return True

    async def fake_chat_json(**kwargs):
        sys_p = kwargs.get("system_prompt", "")
        if "events" in sys_p:
            return {
                "events": [
                    {
                        "index": 1,
                        "entities_tickers": ["ETH"],
                        "urgency_score": 7,
                        "sentiment_score": 0.4,
                        "headline": "ETH network activity rises sharply",
                        "summary": "On-chain transactions and staking inflows accelerated across Ethereum.",
                    }
                ]
            }
        return {
            "regime": "NORMAL",
            "directional_bias": "BIDIRECTIONAL",
            "risk_multiplier": 1.0,
            "active_headline": "Ethereum demand supports balanced orderflow.",
            "confidence": 0.72,
        }

    client.check_health = fake_health  # type: ignore[method-assign]
    client.chat_json = fake_chat_json  # type: ignore[method-assign]

    mc = MacroCommander(client)
    seen_during_forum = {}

    raw = RawEvent(
        source="CoinDesk",
        domain="crypto",
        title="Ethereum network activity rises",
        url="https://example.invalid/eth-early",
        timestamp=1700000000.0,
    )
    mc.harvester.fetch_live_feeds = lambda *a, **kw: [raw]  # type: ignore[method-assign]

    async def fake_forum():
        # Right when forum stage starts, curated_events & telemetry status must ALREADY be updated!
        seen_during_forum["curated_count"] = len(mc.curated_events)
        seen_during_forum["status"] = mc.current_state.status
        seen_during_forum["has_latest"] = mc.current_state.latest_event is not None
        seen_during_forum["telemetry_status"] = mc.get_intel_hub_telemetry()["macro_state"]["status"]
        return []

    mc.forum_collector.collect_async = fake_forum  # type: ignore[method-assign]

    asyncio.run(mc.refresh_digest_async())
    assert seen_during_forum["curated_count"] == 1
    assert seen_during_forum["status"] == "ONLINE"
    assert seen_during_forum["has_latest"] is True
    assert seen_during_forum["telemetry_status"] == "ONLINE"


def test_mobile_css_enables_root_html_scrolling():
    root = Path(__file__).resolve().parent.parent
    mobile_css = (root / "src" / "gui" / "assets" / "mobile.css").read_text(encoding="utf-8")
    assert "html.tb0-android" in mobile_css
    assert "height: auto !important;" in mobile_css
    assert "overflow-y: auto !important;" in mobile_css
    assert "overflow-y: visible !important;" in mobile_css
