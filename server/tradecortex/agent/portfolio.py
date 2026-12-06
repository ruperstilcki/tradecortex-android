"""Paper portfolios: creation, valuation, benchmark, snapshots and the paper broker (SPEC §7.2–7.3)."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from tradecortex.clock import Clock, utc_day
from tradecortex.db import Database
from tradecortex.exchanges.market import MarketData
from tradecortex.exchanges.paper import Fill, FillError, fill_at_price, simulate_buy, simulate_sell
from tradecortex.exchanges.profiles import load_profile
from tradecortex.quant.plans import PLANS

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class PositionValue:
    row: object
    price: float
    value: float
    pnl: float
    pnl_pct: float
    stale: bool


@dataclass(frozen=True)
class Valuation:
    portfolio_id: int
    cash: float
    exposure: float
    equity: float
    benchmark: float | None
    btc_price: float | None
    positions: list[PositionValue]


def add_event(db: Database, user_id: int, kind: str, data: dict, now: int) -> None:
    db.execute(
        "insert into events(user_id, kind, data, created_at) values (?, ?, ?, ?)",
        (user_id, kind, json.dumps(data), now),
    )


class Portfolios:
    def __init__(self, db: Database, market: MarketData, clock: Clock) -> None:
        self.db = db
        self.market = market
        self.clock = clock

    # -- lifecycle -----------------------------------------------------------------------------------

    def active(self, user_id: int):
        return self.db.one("select * from portfolios where user_id = ? and active = 1", (user_id,))

    async def ensure(self, user_id: int, exchange_id: str):
        """The user's portfolio on this exchange, created or re-activated as needed."""
        row = self.db.one(
            "select * from portfolios where user_id = ? and exchange_id = ?", (user_id, exchange_id)
        )
        if row is not None:
            if not row["active"]:
                with self.db.transaction():
                    self.db.execute("update portfolios set active = 0 where user_id = ?", (user_id,))
                    self.db.execute("update portfolios set active = 1 where id = ?", (row["id"],))
                row = self.db.one("select * from portfolios where id = ?", (row["id"],))
            if row["btc_start_price"] is None:
                await self._fill_btc_start(row)
                row = self.db.one("select * from portfolios where id = ?", (row["id"],))
            return row
        profile = load_profile(self.db, exchange_id)
        if profile is None:
            raise ValueError(f"unknown exchange {exchange_id}")
        capital = float(self.db.config("default_starting_capital", 10_000))
        now = self.clock.now_ms()
        with self.db.transaction():
            self.db.execute("update portfolios set active = 0 where user_id = ?", (user_id,))
            pid = self.db.insert(
                "insert into portfolios(user_id, exchange_id, quote, starting_capital, cash, active, peak_equity, "
                "day_start_equity, day_start_date, created_at) values (?, ?, ?, ?, ?, 1, ?, ?, ?, ?)",
                (user_id, exchange_id, profile.quote, capital, capital, capital, capital, utc_day(now), now),
            )
        row = self.db.one("select * from portfolios where id = ?", (pid,))
        await self._fill_btc_start(row)
        return self.db.one("select * from portfolios where id = ?", (pid,))

    async def reset(self, portfolio_id: int, capital: float) -> None:
        now = self.clock.now_ms()
        with self.db.transaction():
            for table in ("positions", "trades", "equity_snapshots"):
                self.db.execute(f"delete from {table} where portfolio_id = ?", (portfolio_id,))  # noqa: S608
            self.db.execute("delete from decisions where portfolio_id = ?", (portfolio_id,))
            self.db.execute(
                "update portfolios set starting_capital = ?, cash = ?, peak_equity = ?, day_start_equity = ?, "
                "day_start_date = ?, btc_start_price = null, created_at = ? where id = ?",
                (capital, capital, capital, capital, utc_day(now), now, portfolio_id),
            )
        await self._fill_btc_start(self.db.one("select * from portfolios where id = ?", (portfolio_id,)))

    async def _fill_btc_start(self, row) -> None:
        symbol = f"BTC/{row['quote']}"
        try:
            t = (await self.market.tickers(row["exchange_id"], [symbol])).get(symbol)
        except Exception as e:  # noqa: BLE001 - the benchmark is filled in on a later call
            log.info("BTC price for benchmark unavailable: %s", e)
            return
        if t:
            self.db.execute("update portfolios set btc_start_price = ? where id = ?", (t.last, row["id"]))

    # -- valuation -----------------------------------------------------------------------------------

    def open_positions(self, portfolio_id: int):
        return self.db.all(
            "select * from positions where portfolio_id = ? and status = 'open' order by opened_at", (portfolio_id,)
        )

    async def valuation(self, portfolio) -> Valuation:
        positions = self.open_positions(portfolio["id"])
        btc = f"BTC/{portfolio['quote']}"
        symbols = sorted({p["symbol"] for p in positions} | {btc})
        try:
            tickers = await self.market.tickers(portfolio["exchange_id"], symbols)
        except Exception as e:  # noqa: BLE001 - show entry prices while the exchange is unreachable
            log.info("tickers unavailable: %s", e)
            tickers = {}
        values = []
        for p in positions:
            t = tickers.get(p["symbol"])
            price = t.last if t else p["entry_price"]
            value = p["qty"] * price
            values.append(
                PositionValue(p, price, value, value - p["cost"], (value - p["cost"]) / p["cost"], t is None)
            )
        exposure = sum(v.value for v in values)
        equity = portfolio["cash"] + exposure
        btc_price = tickers[btc].last if btc in tickers else None
        benchmark = None
        if btc_price and portfolio["btc_start_price"]:
            benchmark = portfolio["starting_capital"] * btc_price / portfolio["btc_start_price"]
        return Valuation(portfolio["id"], portfolio["cash"], exposure, equity, benchmark, btc_price, values)

    def roll(self, portfolio, equity: float) -> None:
        """New UTC day → new day-start equity; track the equity peak for the drawdown rule."""
        today = utc_day(self.clock.now_ms())
        if portfolio["day_start_date"] != today:
            self.db.execute(
                "update portfolios set day_start_equity = ?, day_start_date = ? where id = ?",
                (equity, today, portfolio["id"]),
            )
        if equity > portfolio["peak_equity"]:
            self.db.execute("update portfolios set peak_equity = ? where id = ?", (equity, portfolio["id"]))

    def snapshot(self, valuation: Valuation) -> None:
        self.db.execute(
            "insert into equity_snapshots(portfolio_id, ts, equity, benchmark) values (?, ?, ?, ?)",
            (valuation.portfolio_id, self.clock.now_ms(), valuation.equity, valuation.benchmark),
        )


class PaperBroker:
    """Executes approved orders against the live order book (SPEC §7.3)."""

    def __init__(self, db: Database, market: MarketData, clock: Clock) -> None:
        self.db = db
        self.market = market
        self.clock = clock

    def fee_rate(self, exchange_id: str, user_id: int) -> float:
        profile = load_profile(self.db, exchange_id)
        discount = self.db.scalar("select bnb_discount from user_settings where user_id = ?", (user_id,))
        return profile.taker(bool(discount)) if profile else 0.001

    async def buy(
        self,
        *,
        portfolio,
        symbol: str,
        asset: str,
        budget: float,
        plan: str,
        sl_pct: float,
        tp_pct: float,
        decision_id: int | None,
    ) -> tuple[int, Fill]:
        exchange_id = portfolio["exchange_id"]
        rules = (await self.market.rules(exchange_id)).get(symbol)
        if rules is None:
            raise FillError("unknown_symbol", symbol)
        fee = self.fee_rate(exchange_id, portfolio["user_id"])
        book = await self.market.order_book(exchange_id, symbol)
        fill = simulate_buy(book.asks, budget, fee, rules)
        now = self.clock.now_ms()
        entry = fill.price
        sl_distance = entry * sl_pct
        with self.db.transaction():
            cash = self.db.scalar("select cash from portfolios where id = ?", (portfolio["id"],))
            if fill.notional + fill.fee > cash + 1e-9:
                raise FillError("no_cash", "not enough cash")
            self.db.execute(
                "update portfolios set cash = cash - ? where id = ?", (fill.notional + fill.fee, portfolio["id"])
            )
            position_id = self.db.insert(
                "insert into positions(portfolio_id, symbol, asset, qty, entry_price, cost, entry_fee, stop_loss, "
                "take_profit, sl_distance, highest_price, plan, time_stop_at, decision_id, opened_at, "
                "last_checked_at) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    portfolio["id"],
                    symbol,
                    asset,
                    fill.qty,
                    entry,
                    fill.notional + fill.fee,
                    fill.fee,
                    entry - sl_distance,
                    entry * (1 + tp_pct),
                    sl_distance,
                    entry,
                    plan,
                    now + PLANS[plan].time_stop_ms,
                    decision_id,
                    now,
                    now,
                ),
            )
            self._trade(portfolio, position_id, symbol, "buy", fill, "signal", None, now)
        return position_id, fill

    async def sell(self, position, reason: str, *, at_price: float | None = None) -> Fill:
        """Close a whole position. Safe to race: only the first close of a position counts."""
        portfolio = self.db.one("select * from portfolios where id = ?", (position["portfolio_id"],))
        fee = self.fee_rate(portfolio["exchange_id"], portfolio["user_id"])
        if at_price is not None:
            fill = fill_at_price(position["qty"], at_price, fee)
        else:
            book = await self.market.order_book(portfolio["exchange_id"], position["symbol"])
            fill = simulate_sell(book.bids, position["qty"], fee)
        now = self.clock.now_ms()
        pnl = fill.notional - fill.fee - position["cost"]
        with self.db.transaction():
            closed = self.db.execute(
                "update positions set status = 'closed', closed_at = ?, exit_price = ?, exit_reason = ?, pnl = ? "
                "where id = ? and status = 'open'",
                (now, fill.price, reason, pnl, position["id"]),
            ).rowcount
            if closed != 1:
                raise FillError("already_closed", "position is already closed")
            self.db.execute(
                "update portfolios set cash = cash + ? where id = ?", (fill.notional - fill.fee, portfolio["id"])
            )
            self._trade(portfolio, position["id"], position["symbol"], "sell", fill, reason, pnl, now)
            if position["decision_id"]:
                self.db.execute(
                    "update decisions set outcome = ?, outcome_pnl = ? where id = ?",
                    (reason, pnl, position["decision_id"]),
                )
        return fill

    def _trade(self, portfolio, position_id, symbol, side, fill: Fill, reason, pnl, now) -> None:
        self.db.insert(
            "insert into trades(portfolio_id, user_id, position_id, symbol, side, qty, price, notional, fee, reason, "
            "pnl, created_at) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (portfolio["id"], portfolio["user_id"], position_id, symbol, side, fill.qty, fill.price, fill.notional,
             fill.fee, reason, pnl, now),
        )
        add_event(
            self.db,
            portfolio["user_id"],
            "trade",
            {"side": side, "symbol": symbol, "qty": fill.qty, "price": fill.price, "pnl": pnl, "reason": reason},
            now,
        )
