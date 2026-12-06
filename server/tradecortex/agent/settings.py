"""Per-user agent settings (SPEC §8, table user_settings)."""

from __future__ import annotations

import json
from dataclasses import dataclass

from tradecortex.db import Database
from tradecortex.quant.plans import DEFAULT_PLAN, DEFAULT_RISK_PROFILE, RISK_PROFILES, RiskLimits

RISK_FIELDS = (
    "risk_per_trade",
    "max_position",
    "max_open_positions",
    "min_edge",
    "daily_loss_limit",
    "max_drawdown",
    "max_exposure",
)


@dataclass(frozen=True)
class AgentSettings:
    user_id: int
    exchange_id: str
    plan: str
    risk_profile: str
    limits: RiskLimits
    symbols: list[str]
    language: str
    bnb_discount: bool
    trailing_stop: bool
    entry_requires_news: bool
    allow_entries_without_llm: bool
    agent_enabled: bool
    stop_reason: str | None
    paused_until: int
    llm_unavailable_until: int
    next_run_at: int
    last_run_at: int | None


def ensure_settings(db: Database, user_id: int, now: int) -> None:
    if db.scalar("select 1 from user_settings where user_id = ?", (user_id,)):
        return
    limits = RISK_PROFILES[DEFAULT_RISK_PROFILE]
    symbols = db.config("default_symbols", ["BTC", "ETH"])
    db.execute(
        "insert into user_settings(user_id, exchange_id, plan, risk_profile, risk_per_trade, max_position, "
        "max_open_positions, min_edge, daily_loss_limit, max_drawdown, max_exposure, symbols, updated_at) "
        "values (?, 'binance', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            user_id,
            DEFAULT_PLAN,
            DEFAULT_RISK_PROFILE,
            limits.risk_per_trade,
            limits.max_position,
            limits.max_open_positions,
            limits.min_edge,
            limits.daily_loss_limit,
            limits.max_drawdown,
            limits.max_exposure,
            json.dumps(symbols),
            now,
        ),
    )


def load_settings(db: Database, user_id: int) -> AgentSettings:
    r = db.one("select * from user_settings where user_id = ?", (user_id,))
    if r is None:
        raise LookupError(f"no settings for user {user_id}")
    return AgentSettings(
        user_id=user_id,
        exchange_id=r["exchange_id"],
        plan=r["plan"],
        risk_profile=r["risk_profile"],
        limits=RiskLimits(
            risk_per_trade=r["risk_per_trade"],
            max_position=r["max_position"],
            max_open_positions=r["max_open_positions"],
            min_edge=r["min_edge"],
            daily_loss_limit=r["daily_loss_limit"],
            max_drawdown=r["max_drawdown"],
            max_exposure=r["max_exposure"],
        ),
        symbols=list(json.loads(r["symbols"])),
        language=r["language"],
        bnb_discount=bool(r["bnb_discount"]),
        trailing_stop=bool(r["trailing_stop"]),
        entry_requires_news=bool(r["entry_requires_news"]),
        allow_entries_without_llm=bool(r["allow_entries_without_llm"]),
        agent_enabled=bool(r["agent_enabled"]),
        stop_reason=r["stop_reason"],
        paused_until=r["paused_until"],
        llm_unavailable_until=r["llm_unavailable_until"],
        next_run_at=r["next_run_at"],
        last_run_at=r["last_run_at"],
    )


def update_settings(db: Database, user_id: int, now: int, **changes) -> None:
    if not changes:
        return
    columns = ", ".join(f"{k} = ?" for k in changes)
    db.execute(
        f"update user_settings set {columns}, updated_at = ? where user_id = ?",  # noqa: S608 - fixed column names
        (*changes.values(), now, user_id),
    )
