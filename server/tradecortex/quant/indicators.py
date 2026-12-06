"""Technical indicators on candle lists (oldest first)."""

from __future__ import annotations

import math
from collections.abc import Sequence

from tradecortex.exchanges.market import Candle


def ema(values: Sequence[float], period: int) -> list[float]:
    """Exponential moving average, seeded with the simple average of the first `period` values."""
    if len(values) < period:
        return []
    k = 2 / (period + 1)
    out = [sum(values[:period]) / period]
    for v in values[period:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def rsi(closes: Sequence[float], period: int = 14) -> float | None:
    """Wilder's RSI of the last close."""
    if len(closes) <= period:
        return None
    gains = losses = 0.0
    for i in range(1, period + 1):
        change = closes[i] - closes[i - 1]
        gains += max(change, 0)
        losses += max(-change, 0)
    avg_gain, avg_loss = gains / period, losses / period
    for i in range(period + 1, len(closes)):
        change = closes[i] - closes[i - 1]
        avg_gain = (avg_gain * (period - 1) + max(change, 0)) / period
        avg_loss = (avg_loss * (period - 1) + max(-change, 0)) / period
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100 - 100 / (1 + rs)


def atr(candles: Sequence[Candle], period: int = 14) -> float | None:
    """Wilder's average true range of the last candle."""
    if len(candles) <= period:
        return None
    trs = []
    for i in range(1, len(candles)):
        _, _, high, low, _, _ = candles[i]
        prev_close = candles[i - 1][4]
        trs.append(max(high - low, abs(high - prev_close), abs(low - prev_close)))
    value = sum(trs[:period]) / period
    for tr in trs[period:]:
        value = (value * (period - 1) + tr) / period
    return value


def volume_z(volumes: Sequence[float], period: int = 20) -> float:
    """z-score of the last volume against the `period` volumes before it."""
    if len(volumes) <= period:
        return 0.0
    window = volumes[-period - 1 : -1]
    mean = sum(window) / period
    var = sum((v - mean) ** 2 for v in window) / period
    std = math.sqrt(var)
    return 0.0 if std == 0 else (volumes[-1] - mean) / std


def trend(candles: Sequence[Candle], fast: int = 20, slow: int = 50) -> float:
    """tanh((EMA_fast − EMA_slow) / ATR), in [−1, 1]; 0 without enough data (SPEC §8.3)."""
    closes = [c[4] for c in candles]
    e_fast, e_slow = ema(closes, fast), ema(closes, slow)
    a = atr(candles)
    if not e_fast or not e_slow or not a:
        return 0.0
    return math.tanh((e_fast[-1] - e_slow[-1]) / a)
