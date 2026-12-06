"""Agent settings, exchange switch, start and "stop all" (SPEC §7.2, §8, §11)."""

from __future__ import annotations

import json

from fastapi import APIRouter
from pydantic import Field

from tradecortex.agent.settings import RISK_FIELDS, load_settings, update_settings
from tradecortex.api.common import Approved, ApiError, CamelModel, Svc
from tradecortex.exchanges.paper import FillError
from tradecortex.exchanges.profiles import load_profile
from tradecortex.quant.plans import PLANS, RISK_BOUNDS, RISK_PROFILES

router = APIRouter(prefix="/v1")


def agent_status(s, now: int) -> str:
    """stopped | stopped_drawdown | paused_daily_loss | waiting_llm | running"""
    if not s.agent_enabled:
        return "stopped_drawdown" if s.stop_reason == "drawdown" else "stopped"
    if s.paused_until > now:
        return "paused_daily_loss"
    if s.llm_unavailable_until > now:
        return "waiting_llm"
    return "running"


def settings_json(svc, user_id: int) -> dict:
    s = load_settings(svc.db, user_id)
    now = svc.clock.now_ms()
    return {
        "exchangeId": s.exchange_id,
        "plan": s.plan,
        "riskProfile": s.risk_profile,
        "risk": {
            "riskPerTrade": s.limits.risk_per_trade,
            "maxPosition": s.limits.max_position,
            "maxOpenPositions": s.limits.max_open_positions,
            "minEdge": s.limits.min_edge,
            "dailyLossLimit": s.limits.daily_loss_limit,
            "maxDrawdown": s.limits.max_drawdown,
            "maxExposure": s.limits.max_exposure,
        },
        "symbols": s.symbols,
        "language": s.language,
        "bnbDiscount": s.bnb_discount,
        "trailingStop": s.trailing_stop,
        "entryRequiresNews": s.entry_requires_news,
        "allowEntriesWithoutLlm": s.allow_entries_without_llm,
        "agent": {
            "enabled": s.agent_enabled,
            "status": agent_status(s, now),
            "stopReason": s.stop_reason,
            "pausedUntil": s.paused_until or None,
            "llmUnavailableUntil": s.llm_unavailable_until if s.llm_unavailable_until > now else None,
            "nextRunAt": s.next_run_at or None,
            "lastRunAt": s.last_run_at,
        },
    }


@router.get("/settings")
async def get_settings(svc: Svc, user: Approved):
    return settings_json(svc, user["id"])


class RiskIn(CamelModel):
    risk_per_trade: float | None = None
    max_position: float | None = None
    max_open_positions: int | None = None
    min_edge: float | None = None
    daily_loss_limit: float | None = None
    max_drawdown: float | None = None
    max_exposure: float | None = None


class SettingsIn(CamelModel):
    plan: str | None = None
    risk_profile: str | None = None
    risk: RiskIn | None = None
    symbols: list[str] | None = Field(default=None, max_length=24)
    language: str | None = None
    bnb_discount: bool | None = None
    trailing_stop: bool | None = None
    entry_requires_news: bool | None = None
    allow_entries_without_llm: bool | None = None


@router.put("/settings")
async def put_settings(body: SettingsIn, svc: Svc, user: Approved):
    now = svc.clock.now_ms()
    changes: dict = {}
    if body.plan is not None:
        if body.plan not in PLANS:
            raise ApiError(400, "validation", "unknown plan")
        changes["plan"] = body.plan
        changes["next_run_at"] = now
    if body.risk_profile is not None and body.risk_profile != "custom":
        if body.risk_profile not in RISK_PROFILES:
            raise ApiError(400, "validation", "unknown risk profile")
        changes["risk_profile"] = body.risk_profile
        limits = RISK_PROFILES[body.risk_profile]
        changes.update({f: getattr(limits, f) for f in RISK_FIELDS})
    if body.risk is not None:
        custom = body.risk.model_dump(exclude_none=True)
        for field, value in custom.items():
            lo, hi = RISK_BOUNDS[field]
            if not lo <= value <= hi:
                raise ApiError(400, "validation", f"{field} must be between {lo} and {hi}")
        if custom:
            changes.update(custom)
            changes["risk_profile"] = "custom"
    if body.symbols is not None:
        universe = set(svc.db.config("asset_universe", []))
        symbols = list(dict.fromkeys(s.upper().strip() for s in body.symbols))
        if not symbols or any(s not in universe for s in symbols):
            raise ApiError(400, "validation", "symbols must be a non-empty subset of the asset universe")
        changes["symbols"] = json.dumps(symbols)
        svc.db.execute(
            f"delete from symbol_state where user_id = ? and asset not in ({','.join('?' * len(symbols))})",  # noqa: S608
            (user["id"], *symbols),
        )
    if body.language is not None:
        if body.language not in ("en", "sr"):
            raise ApiError(400, "validation", "language must be en or sr")
        changes["language"] = body.language
    for flag in ("bnb_discount", "trailing_stop", "entry_requires_news", "allow_entries_without_llm"):
        value = getattr(body, flag)
        if value is not None:
            changes[flag] = int(value)
    update_settings(svc.db, user["id"], now, **changes)
    return settings_json(svc, user["id"])


class ExchangeSwitch(CamelModel):
    exchange_id: str
    close_positions: bool = False


async def close_all(svc, user_id: int) -> tuple[int, int]:
    """Market-sell every open position of the active portfolio. Returns (closed, failed)."""
    portfolio = svc.portfolios.active(user_id)
    if portfolio is None:
        return 0, 0
    closed = failed = 0
    for p in svc.portfolios.open_positions(portfolio["id"]):
        try:
            await svc.broker.sell(p, "manual")
            closed += 1
        except FillError as e:
            if e.code != "already_closed":
                failed += 1
        except Exception:  # noqa: BLE001 - exchange unreachable
            failed += 1
    return closed, failed


@router.post("/settings/exchange")
async def switch_exchange(body: ExchangeSwitch, svc: Svc, user: Approved):
    profile = load_profile(svc.db, body.exchange_id)
    if profile is None or not profile.enabled:
        raise ApiError(400, "validation", "unknown exchange")
    s = load_settings(svc.db, user["id"])
    if s.exchange_id != body.exchange_id:
        portfolio = svc.portfolios.active(user["id"])
        if portfolio and svc.portfolios.open_positions(portfolio["id"]):
            if not body.close_positions:
                raise ApiError(409, "positions_open", "close the open positions first")
            _, failed = await close_all(svc, user["id"])
            if failed:
                raise ApiError(502, "exchange_error", "some positions could not be closed, try again")
        update_settings(svc.db, user["id"], svc.clock.now_ms(), exchange_id=body.exchange_id, next_run_at=0)
        await svc.portfolios.ensure(user["id"], body.exchange_id)
    return settings_json(svc, user["id"])


@router.post("/agent/start")
async def start_agent(svc: Svc, user: Approved):
    s = load_settings(svc.db, user["id"])
    await svc.portfolios.ensure(user["id"], s.exchange_id)
    update_settings(svc.db, user["id"], svc.clock.now_ms(), agent_enabled=1, stop_reason=None, next_run_at=0)
    return settings_json(svc, user["id"])


class StopIn(CamelModel):
    close_positions: bool = False


@router.post("/agent/stop")
async def stop_agent(body: StopIn, svc: Svc, user: Approved):
    update_settings(svc.db, user["id"], svc.clock.now_ms(), agent_enabled=0, stop_reason="user")
    closed = failed = 0
    if body.close_positions:
        closed, failed = await close_all(svc, user["id"])
    return {"settings": settings_json(svc, user["id"]), "closed": closed, "failed": failed}
