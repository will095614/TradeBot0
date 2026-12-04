from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import math
import random
import sys
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

from src.data.eth_feed import CandleBar, ETHFeed


def _reference_pandas_bars(raw_rows):
    """Exact replica of Windows V3.2.0 pandas/numpy ETHFeed indicator pipeline."""
    df = pd.DataFrame(
        [
            {
                "Timestamp": datetime.fromtimestamp(r[0], tz=timezone.utc),
                "Open": r[1],
                "High": r[2],
                "Low": r[3],
                "Close": r[4],
                "Volume": r[5],
            }
            for r in raw_rows
        ]
    ).set_index("Timestamp")

    close_s = df["Close"].astype(float)
    raw_high_s = df["High"].astype(float)
    raw_low_s = df["Low"].astype(float)
    open_s = df["Open"].astype(float)
    vol_s = df["Volume"].astype(float).fillna(0.0)
    high_s = pd.Series(
        np.maximum.reduce([open_s.to_numpy(), raw_high_s.to_numpy(), raw_low_s.to_numpy(), close_s.to_numpy()]),
        index=df.index,
    )
    low_s = pd.Series(
        np.minimum.reduce([open_s.to_numpy(), raw_high_s.to_numpy(), raw_low_s.to_numpy(), close_s.to_numpy()]),
        index=df.index,
    )

    ema_fast_s = close_s.ewm(span=20, adjust=False).mean()
    ema_slow_s = close_s.ewm(span=50, adjust=False).mean()
    ema_macro_s = close_s.ewm(span=200, adjust=False).mean()

    tr1 = high_s - low_s
    tr2 = (high_s - close_s.shift(1)).abs()
    tr3 = (low_s - close_s.shift(1)).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr_s = tr.ewm(alpha=1 / 14, adjust=False).mean()

    delta = close_s.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1 / 14, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / 14, adjust=False).mean()
    ag_np = avg_gain.to_numpy(dtype=float)
    al_np = avg_loss.to_numpy(dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        raw_rsi = 100.0 - (100.0 / (1.0 + (ag_np / al_np)))
    rsi_vals = np.where(
        (ag_np == 0.0) & (al_np == 0.0),
        50.0,
        np.where(al_np == 0.0, 100.0, raw_rsi),
    )
    rsi_s = pd.Series(rsi_vals, index=df.index)

    bb_mid = close_s.rolling(window=20).mean()
    bb_std = close_s.rolling(window=20).std()
    bb_upper_s = bb_mid + (2.0 * bb_std)
    bb_lower_s = bb_mid - (2.0 * bb_std)

    ema12 = close_s.ewm(span=12, adjust=False).mean()
    ema26 = close_s.ewm(span=26, adjust=False).mean()
    macd_line = ema12 - ema26
    macd_sig = macd_line.ewm(span=9, adjust=False).mean()
    macd_hist_s = macd_line - macd_sig

    valid_mask = (
        np.isfinite(open_s) & (open_s > 0.0)
        & np.isfinite(high_s) & (high_s > 0.0)
        & np.isfinite(low_s) & (low_s > 0.0)
        & np.isfinite(close_s) & (close_s > 0.0)
        & np.isfinite(vol_s) & (vol_s >= 0.0)
        & np.isfinite(ema_fast_s)
        & np.isfinite(ema_slow_s)
        & np.isfinite(ema_macro_s)
        & np.isfinite(atr_s)
        & np.isfinite(rsi_s)
        & np.isfinite(bb_upper_s)
        & np.isfinite(bb_lower_s)
        & np.isfinite(macd_hist_s)
    )
    indices = df.index[valid_mask]
    opens = np.round(open_s[valid_mask].to_numpy(), 2)
    highs = np.round(high_s[valid_mask].to_numpy(), 2)
    lows = np.round(low_s[valid_mask].to_numpy(), 2)
    closes = np.round(close_s[valid_mask].to_numpy(), 2)
    vols = np.round(vol_s[valid_mask].to_numpy(), 4)
    efast = np.round(ema_fast_s[valid_mask].to_numpy(), 2)
    eslow = np.round(ema_slow_s[valid_mask].to_numpy(), 2)
    emacro = np.round(ema_macro_s[valid_mask].to_numpy(), 2)
    rsis = np.round(rsi_s[valid_mask].to_numpy(), 2)
    atrs = np.round(atr_s[valid_mask].to_numpy(), 2)
    bbu = np.round(bb_upper_s[valid_mask].to_numpy(), 2)
    bbl = np.round(bb_lower_s[valid_mask].to_numpy(), 2)
    mhist = np.round(macd_hist_s[valid_mask].to_numpy(), 4)

    bars = []
    for i in range(len(opens)):
        bars.append(
            CandleBar(
                timestamp=float(indices[i].timestamp()),
                open_=Decimal(f"{opens[i]:.2f}"),
                high=Decimal(f"{highs[i]:.2f}"),
                low=Decimal(f"{lows[i]:.2f}"),
                close=Decimal(f"{closes[i]:.2f}"),
                volume=Decimal(f"{vols[i]:.4f}"),
                ema_fast=Decimal(f"{efast[i]:.2f}"),
                ema_slow=Decimal(f"{eslow[i]:.2f}"),
                ema_macro=Decimal(f"{emacro[i]:.2f}"),
                rsi=Decimal(f"{rsis[i]:.2f}"),
                atr=Decimal(f"{atrs[i]:.2f}"),
                bb_upper=Decimal(f"{bbu[i]:.2f}"),
                bb_lower=Decimal(f"{bbl[i]:.2f}"),
                macd_hist=Decimal(f"{mhist[i]:.4f}"),
            )
        )
    return bars


def _assert_bars_match(pure_bars, ref_bars):
    assert len(pure_bars) == len(ref_bars) > 0
    fields = (
        "timestamp", "open", "high", "low", "close", "volume",
        "ema_fast", "ema_slow", "ema_macro", "rsi", "atr",
        "bb_upper", "bb_lower", "macd_hist",
    )
    for idx, (pb, rb) in enumerate(zip(pure_bars, ref_bars)):
        for f in fields:
            assert getattr(pb, f) == getattr(rb, f), f"Bar {idx} field {f}: {getattr(pb, f)} != {getattr(rb, f)}"


def test_pure_python_parity_across_regimes(monkeypatch):
    t0 = 1700000000.0
    # 1. Trending + volatile tape with occasional inverted OHLC rows
    rng = random.Random(42)
    price = 2500.0
    trending_rows = []
    for i in range(260):
        delta = rng.uniform(-18.0, 22.0)
        o = price
        c = max(100.0, price + delta)
        h = max(o, c) + rng.uniform(1.0, 12.0)
        lo = min(o, c) - rng.uniform(1.0, 12.0)
        if i % 37 == 0:
            # Inverted high/low to test OHLC invariant clamping
            h, lo = lo, h
        trending_rows.append((t0 + i * 900.0, o, h, lo, c, rng.uniform(5.0, 500.0)))
        price = c

    # 2. Completely flat tape (tests RSI=50.0 flat window guard & zero std BB)
    flat_rows = [(t0 + i * 60.0, 3000.0, 3000.0, 3000.0, 3000.0, 10.0) for i in range(60)]

    # 3. Monotonic uptrend (tests avg_loss == 0 -> RSI=100.0)
    up_rows = [(t0 + i * 60.0, 2000.0 + i, 2001.0 + i, 1999.5 + i, 2000.5 + i, 25.0) for i in range(60)]

    # Compute pandas reference outputs first, then block desktop scientific/exchange libs
    tapes_and_refs = [(tape, _reference_pandas_bars(tape)) for tape in (trending_rows, flat_rows, up_rows)]

    for mod in ("pandas", "numpy", "yfinance", "ccxt"):
        monkeypatch.setitem(sys.modules, mod, None)

    for tape, ref in tapes_and_refs:
        pure = ETHFeed.compute_bars_from_ohlcv(tape)
        _assert_bars_match(pure, ref)


def test_rest_cascade_binance_kraken_coinbase(monkeypatch):
    monkeypatch.delenv("ARENA_FAST_TEST", raising=False)
    t0 = 1700000000.0

    # Build 25 synthetic raw rows
    binance_payload = [
        [int((t0 + i * 60) * 1000), "2500.0", "2510.0", "2495.0", str(2500.0 + i), "12.5"]
        for i in range(25)
    ]
    kraken_payload = {
        "result": {
            "XETHZUSD": [
                [int(t0 + i * 60), "2500.0", "2510.0", "2495.0", str(2500.0 + i), "2501.0", "12.5", 10]
                for i in range(25)
            ],
            "last": 12345,
        }
    }
    # Coinbase returns newest-first [time, low, high, open, close, volume]
    coinbase_payload = [
        [int(t0 + i * 60), 2495.0, 2510.0, 2500.0, 2500.0 + i, 12.5]
        for i in reversed(range(25))
    ]

    def _mk_resp(payload, ok=True):
        r = MagicMock()
        r.raise_for_status.side_effect = None if ok else RuntimeError("http error")
        r.json.return_value = payload
        return r

    # Case 1: Binance fails -> Kraken succeeds
    calls = []

    def fake_get_kraken(url, timeout=3.5):
        calls.append(url)
        if "binance" in url:
            return _mk_resp(None, ok=False)
        if "kraken" in url:
            return _mk_resp(kraken_payload, ok=True)
        raise AssertionError(f"Unexpected fallback url: {url}")

    monkeypatch.setattr("src.data.eth_feed.requests.get", fake_get_kraken)
    bars_k = ETHFeed.fetch_historical_bars("ETH-USD", period="1d", interval="1m")
    assert len(bars_k) == 6  # 25 rows -> first 19 dropped by 20-bar BB warmup
    assert any("kraken" in u for u in calls)

    # Case 2: Binance + Kraken fail -> Coinbase succeeds and sorts ascending
    calls.clear()

    def fake_get_coinbase(url, timeout=3.5):
        calls.append(url)
        if "coinbase" in url:
            return _mk_resp(coinbase_payload, ok=True)
        return _mk_resp(None, ok=False)

    monkeypatch.setattr("src.data.eth_feed.requests.get", fake_get_coinbase)
    bars_cb = ETHFeed.fetch_historical_bars("ETH-USD", period="1d", interval="1m")
    assert len(bars_cb) == 6
    assert bars_cb[0].timestamp < bars_cb[-1].timestamp


def test_fast_test_returns_empty(monkeypatch):
    monkeypatch.setenv("ARENA_FAST_TEST", "1")
    with pytest.raises(ValueError, match="No market data returned"):
        ETHFeed.fetch_historical_bars("ETH-USD", period="1d", interval="1m")
