"""Live market data from public exchange APIs through ccxt (SPEC §7.1). Spot markets only."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Protocol

from tradecortex.clock import HOUR, Clock

log = logging.getLogger(__name__)

TIMEFRAME_MS = {
    "1m": 60_000,
    "5m": 5 * 60_000,
    "15m": 15 * 60_000,
    "1h": 3_600_000,
    "4h": 4 * 3_600_000,
    "1d": 86_400_000,
    "1w": 7 * 86_400_000,
}

# (timestamp ms, open, high, low, close, volume)
Candle = tuple[int, float, float, float, float, float]


@dataclass(frozen=True)
class MarketRules:
    symbol: str
    base: str
    quote: str
    amount_step: float
    min_amount: float
    min_cost: float


@dataclass(frozen=True)
class Ticker:
    symbol: str
    last: float
    bid: float | None
    ask: float | None

    @property
    def spread_pct(self) -> float:
        """(ask - bid) / mid; 0.05% when the exchange gives no bid/ask."""
        if self.bid and self.ask and self.ask >= self.bid > 0:
            return (self.ask - self.bid) / ((self.ask + self.bid) / 2)
        return 0.0005


@dataclass(frozen=True)
class OrderBook:
    bids: list[tuple[float, float]]  # best first
    asks: list[tuple[float, float]]  # best first


class MarketData(Protocol):
    async def rules(self, exchange_id: str) -> dict[str, MarketRules]: ...

    async def order_book(self, exchange_id: str, symbol: str, limit: int = 100) -> OrderBook: ...

    async def candles(
        self, exchange_id: str, symbol: str, timeframe: str, since: int | None = None, limit: int = 200
    ) -> list[Candle]: ...

    async def tickers(self, exchange_id: str, symbols: list[str]) -> dict[str, Ticker]: ...


SUPPORTED_EXCHANGES = ("binance", "okx", "bybit", "kraken")


class CcxtMarketData:
    """Shared by every user; caches market rules (6 h), recent candles and tickers briefly."""

    RULES_TTL = 6 * HOUR
    CANDLES_TTL = 30_000
    TICKERS_TTL = 5_000

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._exchanges: dict[str, object] = {}
        self._rules: dict[str, tuple[int, dict[str, MarketRules]]] = {}
        self._candles: dict[tuple[str, str, str, int], tuple[int, list[Candle]]] = {}
        self._tickers: dict[tuple[str, str], tuple[int, Ticker]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def _exchange(self, exchange_id: str):
        if exchange_id not in SUPPORTED_EXCHANGES:
            raise ValueError(f"unsupported exchange {exchange_id}")
        ex = self._exchanges.get(exchange_id)
        if ex is None:
            import ccxt.async_support as ccxt

            config: dict = {"enableRateLimit": True, "timeout": 20_000}
            if exchange_id in ("binance", "okx", "bybit"):
                config["options"] = {"fetchMarkets": {"types": ["spot"]}}
            ex = getattr(ccxt, exchange_id)(config)
            self._exchanges[exchange_id] = ex
        return ex

    async def rules(self, exchange_id: str) -> dict[str, MarketRules]:
        now = self._clock.now_ms()
        cached = self._rules.get(exchange_id)
        if cached and now - cached[0] < self.RULES_TTL:
            return cached[1]
        lock = self._locks.setdefault(f"rules:{exchange_id}", asyncio.Lock())
        async with lock:
            cached = self._rules.get(exchange_id)
            if cached and now - cached[0] < self.RULES_TTL:
                return cached[1]
            ex = self._exchange(exchange_id)
            markets = await ex.load_markets(reload=cached is not None)
            rules = {s: r for s, m in markets.items() if (r := _rules_from_market(ex, m)) is not None}
            self._rules[exchange_id] = (now, rules)
            return rules

    async def order_book(self, exchange_id: str, symbol: str, limit: int = 100) -> OrderBook:
        ob = await self._exchange(exchange_id).fetch_order_book(symbol, limit=limit)
        return OrderBook(
            bids=[(float(level[0]), float(level[1])) for level in ob["bids"]],
            asks=[(float(level[0]), float(level[1])) for level in ob["asks"]],
        )

    async def candles(
        self, exchange_id: str, symbol: str, timeframe: str, since: int | None = None, limit: int = 200
    ) -> list[Candle]:
        key = (exchange_id, symbol, timeframe, limit)
        now = self._clock.now_ms()
        if since is None:
            cached = self._candles.get(key)
            if cached and now - cached[0] < self.CANDLES_TTL:
                return cached[1]
        raw = await self._exchange(exchange_id).fetch_ohlcv(symbol, timeframe, since=since, limit=limit)
        candles = [
            (int(c[0]), float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5] or 0)) for c in raw
        ]
        if since is None:
            self._candles[key] = (now, candles)
        return candles

    async def tickers(self, exchange_id: str, symbols: list[str]) -> dict[str, Ticker]:
        now = self._clock.now_ms()
        result: dict[str, Ticker] = {}
        missing = []
        for s in symbols:
            cached = self._tickers.get((exchange_id, s))
            if cached and now - cached[0] < self.TICKERS_TTL:
                result[s] = cached[1]
            else:
                missing.append(s)
        if missing:
            raw = await self._exchange(exchange_id).fetch_tickers(missing)
            for s, t in raw.items():
                last = t.get("last") or t.get("close")
                if not last:
                    continue
                ticker = Ticker(s, float(last), _float(t.get("bid")), _float(t.get("ask")))
                self._tickers[(exchange_id, s)] = (now, ticker)
                result[s] = ticker
        return result

    async def close(self) -> None:
        for ex in self._exchanges.values():
            try:
                await ex.close()
            except Exception:  # noqa: BLE001 - closing is best effort
                log.debug("closing exchange failed", exc_info=True)
        self._exchanges.clear()


def _float(v) -> float | None:
    return None if v is None else float(v)


def _rules_from_market(ex, m: dict) -> MarketRules | None:
    if not m.get("spot") or m.get("active") is False:
        return None
    from ccxt.base.decimal_to_precision import TICK_SIZE

    precision = (m.get("precision") or {}).get("amount")
    if precision is None:
        step = 1e-8
    elif ex.precisionMode == TICK_SIZE:
        step = float(precision)
    else:  # DECIMAL_PLACES
        step = 10 ** (-int(precision))
    limits = m.get("limits") or {}
    min_amount = float((limits.get("amount") or {}).get("min") or step)
    min_cost = float((limits.get("cost") or {}).get("min") or 0)
    return MarketRules(m["symbol"], m["base"], m["quote"], step, min_amount, min_cost)
