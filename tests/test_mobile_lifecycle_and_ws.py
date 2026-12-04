from __future__ import annotations

import asyncio
import time
from decimal import Decimal
from unittest.mock import patch

from src.data.live_engine import LiveArenaEngine
from src.data.persistence import ArenaStorage
from src.data.ws_feed import StreamingCryptoFeed


def test_background_suspend_preserves_manual_pause_and_exits_cleanly(tmp_path):
    storage = ArenaStorage(db_path=str(tmp_path / "arena.db"))
    engine = LiveArenaEngine(initial_cash=Decimal("100000.00"), storage=storage)
    try:
        engine.start_live_loop(interval_sec=1.0)
        time.sleep(0.15)

        # Case 1: manual paused=False preserved across suspend/resume
        assert engine.paused is False
        assert engine.suspend_background(save_snapshot=True) is True
        assert engine.suspend_background(save_snapshot=False) is False
        assert engine.paused is False
        assert engine.ws_feed.running is False

        assert engine.resume_foreground() is True
        assert engine.resume_foreground() is False
        assert engine.paused is False

        # Case 2: manual paused=True preserved across suspend/resume
        engine.paused = True
        assert engine.suspend_background(save_snapshot=False) is True
        assert engine.paused is True
        assert engine.resume_foreground() is True
        assert engine.paused is True

        # Case 3: stop() while suspended unblocks workers immediately without hanging
        assert engine.suspend_background(save_snapshot=False) is True
        t0 = time.monotonic()
        engine.stop()
        elapsed = time.monotonic() - t0
        assert elapsed < 3.0
        assert engine.running is False
    finally:
        engine.stop()


def test_ws_reconnect_now_idle_and_active(monkeypatch):
    monkeypatch.delenv("ARENA_FAST_TEST", raising=False)
    feed = StreamingCryptoFeed(on_quote_callback=lambda q: None)

    # Idle call is safe no-op
    assert feed.reconnect_now() is False

    # Active call closes socket / wakes backoff cleanly
    close_calls = []

    class FakeWs:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def __aiter__(self):
            return self

        async def __anext__(self):
            await asyncio.sleep(0.05)
            if close_calls:
                raise StopAsyncIteration
            return '{"c": "2500.00", "b": "2499.90", "a": "2500.10", "h": "2520.00", "l": "2480.00", "v": "100", "P": "1.2"}'

        async def close(self):
            close_calls.append(True)

    with patch("src.data.ws_feed.websockets.connect", return_value=FakeWs()):
        feed.start()
        deadline = time.monotonic() + 2.0
        while not feed.connected and time.monotonic() < deadline:
            time.sleep(0.02)
        assert feed.connected is True
        assert feed.reconnect_now() is True
        deadline2 = time.monotonic() + 2.0
        while not close_calls and time.monotonic() < deadline2:
            time.sleep(0.02)
        assert len(close_calls) >= 1
        feed.stop()
