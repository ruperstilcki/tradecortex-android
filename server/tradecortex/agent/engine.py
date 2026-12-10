"""One evaluation of a user's agent: assess coins, size, review with the LLM, execute (SPEC §8.6)."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, replace

from tradecortex.agent.portfolio import PaperBroker, Portfolios, PositionValue, add_event
from tradecortex.agent.settings import AgentSettings, load_settings, update_settings
from tradecortex.clock import HOUR, Clock, next_midnight_ms
from tradecortex.db import Database
from tradecortex.exchanges.market import MarketData
from tradecortex.exchanges.paper import FillError
from tradecortex.exchanges.profiles import load_profile
from tradecortex.llm.chain import LlmUnavailable, ModelChain
from tradecortex.llm.prompts import parse_review, review_request
from tradecortex.quant import indicators
from tradecortex.quant.model import (
    Features,
    MarketView,
    NewsSignal,
    assess_entry,
    assess_hold,
    news_score,
    position_notional,
)
from tradecortex.quant.plans import DEFAULT_PLAN, PLANS
from tradecortex.quant.risk import PortfolioState, cap_entry, daily_loss_hit, drawdown_hit

log = logging.getLogger(__name__)


@dataclass
class Proposal:
    id: str
    asset: str
    symbol: str
    action: str  # buy | sell
    price: float
    p: float
    p_breakeven: float
    ev: float | None
    sl_pct: float | None
    tp_pct: float | None
    budget: float
    features: Features
    news_ids: tuple[int, ...]
    position: PositionValue | None = None


class AgentEngine:
    def __init__(
        self,
        db: Database,
        market: MarketData,
        chain: ModelChain,
        portfolios: Portfolios,
        broker: PaperBroker,
        clock: Clock,
    ) -> None:
        self.db = db
        self.market = market
        self.chain = chain
        self.portfolios = portfolios
        self.broker = broker
        self.clock = clock

    async def evaluate(self, user_id: int) -> None:
        now = self.clock.now_ms()
        s = load_settings(self.db, user_id)
        if not s.agent_enabled:
            return
        plan = PLANS.get(s.plan) or PLANS[DEFAULT_PLAN]
        update_settings(self.db, user_id, now, next_run_at=now + plan.cadence_ms, last_run_at=now)
        profile = load_profile(self.db, s.exchange_id)
        if profile is None:
            return

        portfolio = await self.portfolios.ensure(user_id, s.exchange_id)
        val = await self.portfolios.valuation(portfolio)
        self.portfolios.roll(portfolio, val.equity)
        portfolio = self.db.one("select * from portfolios where id = ?", (portfolio["id"],))
        state = PortfolioState(
            equity=val.equity,
            cash=val.cash,
            exposure=val.exposure,
            open_positions=len(val.positions),
            day_start_equity=portfolio["day_start_equity"],
            peak_equity=portfolio["peak_equity"],
        )

        if drawdown_hit(state, s.limits):
            update_settings(self.db, user_id, now, agent_enabled=0, stop_reason="drawdown")
            add_event(self.db, user_id, "agent_stopped", {"reason": "drawdown", "equity": val.equity}, now)
            return
        entries_allowed = s.paused_until <= now
        if entries_allowed and daily_loss_hit(state, s.limits):
            until = next_midnight_ms(now, "UTC")
            update_settings(self.db, user_id, now, paused_until=until)
            add_event(self.db, user_id, "daily_loss_pause", {"until": until}, now)
            entries_allowed = False

        rules = await self.market.rules(s.exchange_id)
        universe = set(self.db.config("asset_universe", []))
        held = {p.row["asset"]: p for p in val.positions}
        assets = [a for a in s.symbols if a in universe and a not in held] + list(held)
        symbols = [profile.symbol(a) for a in assets if profile.symbol(a) in rules]
        fear_greed = self.db.scalar("select value from market_values where key = 'fear_greed'")
        signals = self._signals(now - 6 * max(p.news_half_life_ms for p in PLANS.values()))
        btc_symbol = profile.symbol("BTC")
        btc_candles = await self.market.candles(s.exchange_id, btc_symbol, plan.timeframe) if btc_symbol in rules else None
        tickers = await self.market.tickers(s.exchange_id, symbols) if symbols else {}
        taker = profile.taker(s.bnb_discount)

        proposals: list[Proposal] = []
        for asset in assets:
            symbol = profile.symbol(asset)
            ticker = tickers.get(symbol)
            if ticker is None:
                continue
            pos = held.get(asset)
            asset_plan = PLANS.get(pos.row["plan"], plan) if pos else plan
            try:
                candles = await self.market.candles(s.exchange_id, symbol, asset_plan.timeframe)
                htf = await self.market.candles(s.exchange_id, symbol, asset_plan.higher_timeframe)
            except Exception as e:  # noqa: BLE001 - skip this coin this round
                log.info("candles for %s failed: %s", symbol, e)
                continue
            view = MarketView(asset, ticker.last, candles, htf, None if asset == "BTC" else btc_candles, ticker.spread_pct)
            score = news_score(signals, asset, now, asset_plan.news_half_life_ms)
            if pos:
                hold = assess_hold(view, asset_plan, score, fear_greed, pos.row["stop_loss"], pos.row["take_profit"])
                self._save_state(user_id, asset, symbol, ticker.last, hold.p, hold.p0, None, hold.features, now)
                if hold.exit:
                    proposals.append(
                        Proposal(f"{asset}-sell", asset, symbol, "sell", ticker.last, hold.p, hold.p0, None, None,
                                 None, pos.value, hold.features, score.news_ids, pos)
                    )
                continue
            a = assess_entry(view, plan, score, fear_greed, taker)
            if a is None:
                continue
            self._save_state(user_id, asset, symbol, ticker.last, a.p, a.p_breakeven, a.ev, a.features, now)
            ok, _ = a.is_entry(s.limits.min_edge, s.entry_requires_news)
            if ok:
                notional = position_notional(state.equity, a.p, a.sl_pct, a.tp_pct, s.limits.risk_per_trade)
                proposals.append(
                    Proposal(f"{asset}-buy", asset, symbol, "buy", ticker.last, a.p, a.p_breakeven, a.ev, a.sl_pct,
                             a.tp_pct, notional, a.features, a.news_ids)
                )

        final = [p for p in proposals if p.action == "sell"]
        for p in sorted((p for p in proposals if p.action == "buy"), key=lambda p: p.ev or 0, reverse=True):
            if self._vetoed_without_new_news(user_id, p, plan.cadence_ms, now):
                continue
            if not entries_allowed:
                self._decision(user_id, portfolio["id"], p, "blocked", "daily_loss_pause", None, None, now)
                continue
            budget, reason = cap_entry(p.budget, state, s.limits)
            min_cost = max(rules[p.symbol].min_cost, 1.0) * 1.01
            if reason or budget < min_cost:
                self._decision(user_id, portfolio["id"], p, "blocked", reason or "below_min_notional", None, None, now)
                continue
            p.budget = budget
            state = replace(
                state, cash=state.cash - budget, exposure=state.exposure + budget, open_positions=state.open_positions + 1
            )
            final.append(p)
        if not final:
            return

        verdicts, model_name = await self._review(s, val, final, signals, btc_candles, fear_greed, now)
        for p in final:
            if verdicts is None:
                approved = p.action == "sell" or s.allow_entries_without_llm
                reason, detail = None, "llm_unavailable"
            elif p.id in verdicts:
                approved, reason = verdicts[p.id]
                detail = None
            else:
                approved, reason, detail = p.action == "sell", None, "no_answer"
            decision_id = self._decision(user_id, portfolio["id"], p, "pending", detail, model_name, reason, now)
            if not approved:
                self._set_status(decision_id, "vetoed" if verdicts is not None else "skipped", detail)
                continue
            await self._execute(portfolio, s, p, decision_id)

    # -- helpers -------------------------------------------------------------------------------------

    async def _execute(self, portfolio, s: AgentSettings, p: Proposal, decision_id: int) -> None:
        try:
            if p.action == "buy":
                await self.broker.buy(
                    portfolio=portfolio,
                    symbol=p.symbol,
                    asset=p.asset,
                    budget=p.budget,
                    plan=s.plan,
                    sl_pct=p.sl_pct,
                    tp_pct=p.tp_pct,
                    decision_id=decision_id,
                )
            else:
                await self.broker.sell(p.position.row, "signal")
            self._set_status(decision_id, "executed", None)
        except FillError as e:
            self._set_status(decision_id, "failed", e.code)
        except Exception as e:  # noqa: BLE001 - exchange unreachable
            log.warning("executing %s failed: %s", p.id, e)
            self._set_status(decision_id, "failed", "exchange_error")

    async def _review(self, s: AgentSettings, val, proposals, signals, btc_candles, fear_greed, now):
        """LLM approval of the proposals. Returns (verdicts or None when no model answered, model name)."""
        news_by_id: dict[int, list[NewsSignal]] = {}
        for sig in signals:
            news_by_id.setdefault(sig.news_id, []).append(sig)
        context = {
            "plan": s.plan,
            "risk_profile": s.risk_profile,
            "portfolio": {
                "equity": round(val.equity, 2),
                "cash_pct": round(100 * val.cash / val.equity, 1) if val.equity else 0,
                "positions": [
                    {
                        "asset": p.row["asset"],
                        "pnl_pct": round(100 * p.pnl_pct, 2),
                        "held_hours": round((now - p.row["opened_at"]) / HOUR, 1),
                    }
                    for p in val.positions
                ],
            },
            "market": {
                "fear_greed": fear_greed,
                "btc_trend": round(indicators.trend(btc_candles), 2) if btc_candles else None,
            },
        }
        items = []
        for p in proposals:
            items.append(
                {
                    "id": p.id,
                    "asset": p.asset,
                    "action": p.action,
                    "price": p.price,
                    "p_win": round(p.p, 3),
                    "breakeven": round(p.p_breakeven, 3),
                    "expected_value_pct": round(100 * p.ev, 2) if p.ev is not None else None,
                    "stop_loss_pct": round(100 * p.sl_pct, 2) if p.sl_pct else None,
                    "take_profit_pct": round(100 * p.tp_pct, 2) if p.tp_pct else None,
                    "size_pct_of_equity": round(100 * p.budget / val.equity, 1) if val.equity else None,
                    "features": p.features.as_dict(),
                    "news": self._news_for_prompt(p.news_ids[:3], p.asset),
                }
            )
        ids = {p.id for p in proposals}
        try:
            verdicts, model = await self.chain.complete(
                self.chain.decision_models(s.user_id),
                review_request(s.language, context, items),
                lambda text: parse_review(text, ids),
                role="decision",
                user_id=s.user_id,
            )
        except LlmUnavailable as e:
            until = e.next_at or now + HOUR
            if s.llm_unavailable_until <= now:
                add_event(self.db, s.user_id, "llm_unavailable", {"until": until}, now)
            update_settings(self.db, s.user_id, now, llm_unavailable_until=until)
            return None, None
        if s.llm_unavailable_until:
            update_settings(self.db, s.user_id, now, llm_unavailable_until=0)
        return verdicts, model.display

    def _news_for_prompt(self, news_ids: tuple[int, ...], asset: str) -> list[dict]:
        out = []
        for nid in news_ids:
            n = self.db.one("select title, llm_summary, published_at, source_name from news_items where id = ?", (nid,))
            if n:
                out.append(
                    {
                        "title": n["title"],
                        "summary": n["llm_summary"],
                        "source": n["source_name"],
                        "hours_ago": round((self.clock.now_ms() - n["published_at"]) / HOUR, 1),
                    }
                )
        return out

    def _signals(self, since: int) -> list[NewsSignal]:
        rows = self.db.all(
            "select s.news_id, s.asset, s.direction, s.impact, s.confidence, s.published_at, "
            "coalesce(n.novelty, 'new') as novelty, n.duplicates from news_signals s "
            "join news_items n on n.id = s.news_id where s.published_at >= ?",
            (since,),
        )
        return [
            NewsSignal(r["news_id"], r["asset"], r["direction"], r["impact"], r["confidence"], r["published_at"],
                       r["novelty"], r["duplicates"])
            for r in rows
        ]

    def _save_state(self, user_id, asset, symbol, price, p, p_be, ev, features: Features, now) -> None:
        self.db.execute(
            "insert into symbol_state(user_id, asset, symbol, price, p, p_breakeven, ev, news, features, updated_at) "
            "values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) on conflict(user_id, asset) do update set symbol = excluded.symbol, "
            "price = excluded.price, p = excluded.p, p_breakeven = excluded.p_breakeven, ev = excluded.ev, "
            "news = excluded.news, features = excluded.features, updated_at = excluded.updated_at",
            (user_id, asset, symbol, price, p, p_be, ev, features.news, json.dumps(features.as_dict()), now),
        )

    def _vetoed_without_new_news(self, user_id: int, p: Proposal, window_ms: int, now: int) -> bool:
        """A buy the AI vetoed within the last cycle is not asked again until new news about the coin arrives.

        News triggers runs every minute; without this the same proposal would use up the daily AI budget.
        """
        row = self.db.one(
            "select news_ids from decisions where user_id = ? and symbol = ? and action = 'buy' and status = 'vetoed' "
            "and created_at > ? order by id desc limit 1",
            (user_id, p.symbol, now - window_ms),
        )
        return row is not None and set(p.news_ids) <= set(json.loads(row["news_ids"] or "[]"))

    def _decision(self, user_id, portfolio_id, p: Proposal, status, detail, model, reason, now) -> int:
        return self.db.insert(
            "insert into decisions(user_id, portfolio_id, symbol, action, status, status_detail, p, p_breakeven, ev, "
            "sl_pct, tp_pct, notional, features, news_ids, llm_model, llm_reason, created_at) "
            "values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, portfolio_id, p.symbol, p.action, status, detail, p.p, p.p_breakeven, p.ev, p.sl_pct, p.tp_pct,
             p.budget, json.dumps(p.features.as_dict()), json.dumps(list(p.news_ids)), model, reason, now),
        )

    def _set_status(self, decision_id: int, status: str, detail: str | None) -> None:
        self.db.execute(
            "update decisions set status = ?, status_detail = coalesce(?, status_detail) where id = ?",
            (status, detail, decision_id),
        )
