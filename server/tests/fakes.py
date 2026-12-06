"""Test doubles: a scripted exchange and a scripted LLM endpoint (no network in tests)."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx

from tradecortex.exchanges.market import TIMEFRAME_MS, Candle, MarketRules, OrderBook, Ticker


def trending_candles(start: float, step_pct: float, n: int = 200, timeframe: str = "1h", end_ms: int = 1_796_000_000_000,
                     volume: float = 100.0) -> list[Candle]:
    """n candles ending at end_ms, each closing step_pct higher (or lower) with a small range."""
    span = TIMEFRAME_MS[timeframe]
    candles = []
    price = start
    for i in range(n):
        ts = end_ms - (n - i) * span
        close = price * (1 + step_pct)
        high = max(price, close) * 1.003
        low = min(price, close) * 0.997
        candles.append((ts, price, high, low, close, volume))
        price = close
    return candles


class FakeMarket:
    def __init__(self) -> None:
        self.prices: dict[tuple[str, str], float] = {}
        self.candle_data: dict[tuple[str, str, str], list[Candle]] = {}
        self.since_candles: dict[tuple[str, str], list[Candle]] = {}
        self.depth = 50.0  # base units per level
        self.rules_data: dict[str, dict[str, MarketRules]] = {}
        self.fail_tickers = False

    def set_price(self, exchange: str, symbol: str, price: float) -> None:
        self.prices[(exchange, symbol)] = price
        base, quote = symbol.split("/")
        self.rules_data.setdefault(exchange, {})[symbol] = MarketRules(symbol, base, quote, 0.00001, 0.00001, 5.0)

    async def rules(self, exchange_id: str) -> dict[str, MarketRules]:
        return self.rules_data.get(exchange_id, {})

    async def order_book(self, exchange_id: str, symbol: str, limit: int = 100) -> OrderBook:
        p = self.prices[(exchange_id, symbol)]
        asks = [(p * (1 + 0.0001 * (i + 1)), self.depth) for i in range(20)]
        bids = [(p * (1 - 0.0001 * (i + 1)), self.depth) for i in range(20)]
        return OrderBook(bids=bids, asks=asks)

    async def candles(self, exchange_id, symbol, timeframe, since=None, limit=200) -> list[Candle]:
        if since is not None:
            return [c for c in self.since_candles.get((exchange_id, symbol), []) if c[0] >= since][:limit]
        return self.candle_data.get((exchange_id, symbol, timeframe), [])

    async def tickers(self, exchange_id: str, symbols: list[str]) -> dict[str, Ticker]:
        if self.fail_tickers:
            raise RuntimeError("exchange down")
        out = {}
        for s in symbols:
            p = self.prices.get((exchange_id, s))
            if p is not None:
                out[s] = Ticker(s, p, p * 0.99995, p * 1.00005)
        return out


class FakeLlm:
    """httpx transport answering Gemini and OpenAI-compatible calls from a script."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.responder: Callable[[dict], httpx.Response] = lambda req: gemini_text({"items": []})

    def transport(self) -> httpx.MockTransport:
        def handle(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content or b"{}")
            call = {"url": str(request.url), "body": body, "headers": dict(request.headers)}
            self.calls.append(call)
            return self.responder(call)

        return httpx.MockTransport(handle)


def gemini_text(payload: dict | str, status: int = 200) -> httpx.Response:
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return httpx.Response(
        status,
        json={
            "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 20},
        },
    )


def gemini_quota(per_day: bool) -> httpx.Response:
    quota_id = "GenerateRequestsPerDayPerProjectPerModel-FreeTier" if per_day else "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"
    return httpx.Response(
        429,
        json={
            "error": {
                "code": 429,
                "status": "RESOURCE_EXHAUSTED",
                "message": "You exceeded your current quota",
                "details": [
                    {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": quota_id}]},
                    {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "36s"},
                ],
            }
        },
    )


def openai_text(payload: dict) -> httpx.Response:
    return httpx.Response(
        200,
        json={"choices": [{"message": {"content": json.dumps(payload)}}], "usage": {"prompt_tokens": 50, "completion_tokens": 10}},
    )
