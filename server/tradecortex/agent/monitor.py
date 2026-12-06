"""Stop-loss, take-profit, trailing stop and time stop for open positions (SPEC §7.4)."""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass

from tradecortex.agent.portfolio import PaperBroker
from tradecortex.clock import MINUTE, Clock
from tradecortex.db import Database
from tradecortex.exchanges.market import TIMEFRAME_MS, Candle, MarketData
from tradecortex.exchanges.paper import FillError

log = logging.getLogger(__name__)

CATCH_UP_AFTER = 2 * MINUTE  # a gap longer than this is replayed from candles
CATCH_UP_LIMIT = 1000


@dataclass
class Exit:
    reason: str
    price: float | None  # None = sell at market now


@dataclass
class StopState:
    entry: float
    stop_loss: float
    take_profit: float
    sl_distance: float
    highest: float
    time_stop_at: int
    trailing: bool

    def stop_reason(self) -> str:
        initial = self.entry - self.sl_distance
        return "trailing_stop" if self.stop_loss > initial + 1e-12 else "stop_loss"

    def raise_trailing(self, high: float) -> None:
        self.highest = max(self.highest, high)
        if self.trailing and self.highest >= self.entry + self.sl_distance:
            self.stop_loss = max(self.stop_loss, self.highest - self.sl_distance)


def check_price(state: StopState, price: float, now: int) -> Exit | None:
    """Live check against the last price; updates the trailing stop when nothing triggers."""
    if price <= state.stop_loss:
        return Exit(state.stop_reason(), None)
    if price >= state.take_profit:
        return Exit("take_profit", None)
    if now >= state.time_stop_at:
        return Exit("time_stop", None)
    state.raise_trailing(price)
    return None


def replay_candles(state: StopState, candles: list[Candle]) -> Exit | None:
    """Replay candles after a gap. If one candle touches both stop and target, the stop wins."""
    for ts, o, h, low, _c, _v in candles:
        if ts >= state.time_stop_at:
            return Exit("time_stop", o)
        if o <= state.stop_loss:
            return Exit(state.stop_reason(), o)  # gapped below the stop
        if low <= state.stop_loss:
            return Exit(state.stop_reason(), state.stop_loss)
        if o >= state.take_profit:
            return Exit("take_profit", o)
        if h >= state.take_profit:
            return Exit("take_profit", state.take_profit)
        state.raise_trailing(h)
    return None


class PositionMonitor:
    def __init__(self, db: Database, market: MarketData, broker: PaperBroker, clock: Clock) -> None:
        self.db = db
        self.market = market
        self.broker = broker
        self.clock = clock

    def _open(self):
        return self.db.all(
            "select p.*, f.exchange_id, f.user_id, coalesce(s.trailing_stop, 1) as trailing "
            "from positions p join portfolios f on f.id = p.portfolio_id "
            "left join user_settings s on s.user_id = f.user_id where p.status = 'open'"
        )

    async def check(self) -> int:
        """One monitor pass. Returns how many positions were closed."""
        now = self.clock.now_ms()
        by_exchange: dict[str, list] = defaultdict(list)
        for p in self._open():
            by_exchange[p["exchange_id"]].append(p)
        closed = 0
        for exchange_id, positions in by_exchange.items():
            stale = [p for p in positions if now - p["last_checked_at"] > CATCH_UP_AFTER]
            for p in stale:
                closed += await self._catch_up(p)
            stale_ids = {p["id"] for p in stale}
            fresh = [p for p in positions if p["id"] not in stale_ids]
            if not fresh:
                continue
            try:
                tickers = await self.market.tickers(exchange_id, sorted({p["symbol"] for p in fresh}))
            except Exception as e:  # noqa: BLE001 - try again on the next pass
                log.info("monitor: tickers for %s failed: %s", exchange_id, e)
                continue
            for p in fresh:
                t = tickers.get(p["symbol"])
                if t is None:
                    continue
                state = _state(p)
                exit_ = check_price(state, t.last, now)
                if exit_:
                    closed += await self._close(p, exit_)
                else:
                    self._save(p, state, now)
        return closed

    async def _catch_up(self, p) -> int:
        now = self.clock.now_ms()
        gap = now - p["last_checked_at"]
        timeframe = "1m" if gap <= CATCH_UP_LIMIT * MINUTE else "1h"
        since = p["last_checked_at"] - TIMEFRAME_MS[timeframe]
        try:
            candles = await self.market.candles(p["exchange_id"], p["symbol"], timeframe, since=since, limit=CATCH_UP_LIMIT)
        except Exception as e:  # noqa: BLE001
            log.info("monitor: catch-up candles for %s failed: %s", p["symbol"], e)
            return 0
        state = _state(p)
        exit_ = replay_candles(state, [c for c in candles if c[0] + TIMEFRAME_MS[timeframe] > p["last_checked_at"]])
        if exit_:
            return await self._close(p, exit_)
        checked = candles[-1][0] + TIMEFRAME_MS[timeframe] if candles else p["last_checked_at"]
        self._save(p, state, min(checked, now))
        return 0

    async def _close(self, p, exit_: Exit) -> int:
        try:
            await self.broker.sell(p, exit_.reason, at_price=exit_.price)
            return 1
        except FillError as e:
            if e.code != "already_closed":
                log.warning("monitor: closing position %s failed: %s", p["id"], e)
            return 0
        except Exception as e:  # noqa: BLE001 - network: retry next pass
            log.info("monitor: closing position %s failed: %s", p["id"], e)
            return 0

    def _save(self, p, state: StopState, checked_at: int) -> None:
        self.db.execute(
            "update positions set stop_loss = ?, highest_price = ?, last_checked_at = ? where id = ? and status = 'open'",
            (state.stop_loss, state.highest, checked_at, p["id"]),
        )


def _state(p) -> StopState:
    return StopState(
        entry=p["entry_price"],
        stop_loss=p["stop_loss"],
        take_profit=p["take_profit"],
        sl_distance=p["sl_distance"],
        highest=p["highest_price"],
        time_stop_at=p["time_stop_at"],
        trailing=bool(p["trailing"]),
    )
