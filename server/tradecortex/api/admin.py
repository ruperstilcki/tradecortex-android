"""Admin: users and waiting list, system models, usage, exchange fees, news sources, config (SPEC §11)."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import Field

from tradecortex.api.account import exchange_json
from tradecortex.api.common import Admin, ApiError, CamelModel, Svc
from tradecortex.api.llm_api import (
    ModelIn,
    ModelUpdate,
    OrderIn,
    create_model,
    delete_model,
    list_models,
    order_models,
    update_model,
)
from tradecortex.clock import DAY, utc_day
from tradecortex.exchanges.profiles import load_profiles

router = APIRouter(prefix="/v1/admin")


@router.get("/overview")
async def overview(svc: Svc, admin: Admin):
    db = svc.db
    now = svc.clock.now_ms()
    return {
        "usersPending": db.scalar("select count(*) from users where status = 'pending'"),
        "usersApproved": db.scalar("select count(*) from users where status = 'approved'"),
        "agentsRunning": db.scalar("select count(*) from user_settings where agent_enabled = 1"),
        "newsPending": svc.analyzer.pending_count(),
        "newsToday": db.scalar("select count(*) from news_items where fetched_at >= ?", (now - DAY,)),
        "systemModels": db.scalar("select count(*) from llm_models where owner_user_id is null"),
        "systemModelsAvailable": db.scalar(
            "select count(*) from llm_models where owner_user_id is null and enabled = 1 and invalid_reason is null "
            "and cooldown_until <= ? and exhausted_until <= ?",
            (now, now),
        ),
    }


@router.get("/users")
async def users(svc: Svc, admin: Admin):
    day = utc_day(svc.clock.now_ms())
    rows = svc.db.all(
        "select u.*, coalesce(s.agent_enabled, 0) as agent_enabled, "
        "(select coalesce(sum(calls), 0) from llm_usage l where l.user_id = u.id and l.day = ? and l.is_system = 1 "
        " and l.role = 'decision') as system_calls_today "
        "from users u left join user_settings s on s.user_id = u.id order by u.status = 'pending' desc, u.id",
        (day,),
    )
    limit = int(svc.db.config("system_decisions_per_user_day", 48))
    return {
        "items": [
            {
                "id": r["id"],
                "email": r["email"],
                "name": r["name"],
                "role": r["role"],
                "status": r["status"],
                "createdAt": r["created_at"],
                "lastSeenAt": r["last_seen_at"],
                "agentEnabled": bool(r["agent_enabled"]),
                "llmDailyLimit": r["llm_daily_limit"],
                "effectiveLimit": r["llm_daily_limit"] if r["llm_daily_limit"] is not None else limit,
                "systemCallsToday": r["system_calls_today"],
            }
            for r in rows
        ]
    }


class UserUpdate(CamelModel):
    status: str | None = None
    role: str | None = None
    llm_daily_limit: int | None = Field(default=None, ge=0, le=10_000)
    reset_llm_daily_limit: bool = False


@router.post("/users/{user_id}")
async def update_user(user_id: int, body: UserUpdate, svc: Svc, admin: Admin):
    row = svc.db.one("select * from users where id = ?", (user_id,))
    if row is None:
        raise ApiError(404, "not_found", "user not found")
    if user_id == admin["id"] and (body.status not in (None, "approved") or body.role not in (None, "admin")):
        raise ApiError(400, "validation", "you cannot block or demote yourself")
    with svc.db.transaction():
        if body.status is not None:
            if body.status not in ("pending", "approved", "blocked"):
                raise ApiError(400, "validation", "bad status")
            svc.db.execute("update users set status = ? where id = ?", (body.status, user_id))
            if body.status == "blocked":
                svc.db.execute("delete from sessions where user_id = ?", (user_id,))
                svc.db.execute("update user_settings set agent_enabled = 0, stop_reason = 'user' where user_id = ?", (user_id,))
        if body.role is not None:
            if body.role not in ("user", "admin"):
                raise ApiError(400, "validation", "bad role")
            svc.db.execute("update users set role = ? where id = ?", (body.role, user_id))
        if body.reset_llm_daily_limit:
            svc.db.execute("update users set llm_daily_limit = null where id = ?", (user_id,))
        elif body.llm_daily_limit is not None:
            svc.db.execute("update users set llm_daily_limit = ? where id = ?", (body.llm_daily_limit, user_id))
    return await users(svc, admin)


# -- system models ------------------------------------------------------------------------------------


@router.get("/llm/models")
async def system_models(svc: Svc, admin: Admin):
    return list_models(svc, None, admin=True)


@router.post("/llm/models")
async def add_system_model(body: ModelIn, svc: Svc, admin: Admin):
    return create_model(svc, None, body, admin=True)


@router.put("/llm/models/{model_id}")
async def edit_system_model(model_id: int, body: ModelUpdate, svc: Svc, admin: Admin):
    return update_model(svc, None, model_id, body, admin=True)


@router.delete("/llm/models/{model_id}")
async def delete_system_model(model_id: int, svc: Svc, admin: Admin):
    return delete_model(svc, None, model_id)


@router.post("/llm/models/order")
async def order_system_models(body: OrderIn, svc: Svc, admin: Admin):
    return order_models(svc, None, body.ids, admin=True)


@router.get("/usage")
async def usage(svc: Svc, admin: Admin, days: int = 7):
    since = utc_day(svc.clock.now_ms() - (max(1, min(days, 90)) - 1) * DAY)
    rows = svc.db.all(
        "select l.day, l.role, l.is_system, l.model_id, coalesce(m.label, '') as label, coalesce(m.model, '?') as model, "
        "coalesce(u.email, '') as email, sum(l.calls) as calls, sum(l.errors) as errors, "
        "sum(l.input_tokens) as input_tokens, sum(l.output_tokens) as output_tokens "
        "from llm_usage l left join llm_models m on m.id = l.model_id left join users u on u.id = l.user_id "
        "where l.day >= ? group by l.day, l.role, l.is_system, l.model_id, l.user_id order by l.day desc, calls desc",
        (since,),
    )
    return {
        "items": [
            {
                "day": r["day"],
                "role": r["role"],
                "system": bool(r["is_system"]),
                "model": r["label"] or r["model"],
                "user": r["email"] or None,
                "calls": r["calls"],
                "errors": r["errors"],
                "inputTokens": r["input_tokens"],
                "outputTokens": r["output_tokens"],
            }
            for r in rows
        ]
    }


# -- exchanges ----------------------------------------------------------------------------------------


@router.get("/exchanges")
async def exchanges(svc: Svc, admin: Admin):
    return {"items": [exchange_json(p) for p in load_profiles(svc.db).values()]}


class ExchangeUpdate(CamelModel):
    maker_fee: float | None = Field(default=None, ge=0, le=0.02)
    taker_fee: float | None = Field(default=None, ge=0, le=0.02)
    discount_rate: float | None = Field(default=None, ge=0, le=0.9)
    enabled: bool | None = None


@router.put("/exchanges/{exchange_id}")
async def update_exchange(exchange_id: str, body: ExchangeUpdate, svc: Svc, admin: Admin):
    if not svc.db.scalar("select 1 from exchange_profiles where id = ?", (exchange_id,)):
        raise ApiError(404, "not_found", "exchange not found")
    changes = body.model_dump(exclude_none=True)
    if "enabled" in changes:
        changes["enabled"] = int(changes["enabled"])
    if changes:
        columns = ", ".join(f"{k} = ?" for k in changes)
        svc.db.execute(
            f"update exchange_profiles set {columns}, updated_at = ? where id = ?",  # noqa: S608
            (*changes.values(), svc.clock.now_ms(), exchange_id),
        )
    return await exchanges(svc, admin)


# -- news sources ---------------------------------------------------------------------------------------


def _source_json(r) -> dict:
    return {
        "id": r["id"],
        "kind": r["kind"],
        "name": r["name"],
        "url": r["url"],
        "enabled": bool(r["enabled"]),
        "intervalS": r["interval_s"],
        "lastFetchedAt": r["last_fetched_at"],
        "lastError": r["last_error"],
    }


@router.get("/sources")
async def sources(svc: Svc, admin: Admin):
    return {"items": [_source_json(r) for r in svc.db.all("select * from news_sources order by id")]}


class SourceIn(CamelModel):
    name: str = Field(min_length=1, max_length=60)
    url: str = Field(min_length=10, max_length=500)
    interval_s: int = Field(default=60, ge=60, le=86_400)


class SourceUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    url: str | None = Field(default=None, min_length=10, max_length=500)
    interval_s: int | None = Field(default=None, ge=60, le=86_400)
    enabled: bool | None = None


@router.post("/sources")
async def add_source(body: SourceIn, svc: Svc, admin: Admin):
    if not body.url.startswith("https://"):
        raise ApiError(400, "validation", "RSS address must start with https://")
    svc.db.insert(
        "insert into news_sources(kind, name, url, interval_s, created_at) values ('rss', ?, ?, ?, ?)",
        (body.name.strip(), body.url.strip(), body.interval_s, svc.clock.now_ms()),
    )
    return await sources(svc, admin)


@router.put("/sources/{source_id}")
async def update_source(source_id: int, body: SourceUpdate, svc: Svc, admin: Admin):
    if not svc.db.scalar("select 1 from news_sources where id = ?", (source_id,)):
        raise ApiError(404, "not_found", "source not found")
    changes = body.model_dump(exclude_none=True)
    if "url" in changes and not changes["url"].startswith("https://"):
        raise ApiError(400, "validation", "address must start with https://")
    if "enabled" in changes:
        changes["enabled"] = int(changes["enabled"])
    if changes:
        changes.update(fail_count=0, next_fetch_at=None)  # an edited source is fetched on the next tick
        if "url" in changes:
            changes.update(etag=None, last_modified=None)
        columns = ", ".join(f"{k} = ?" for k in changes)
        svc.db.execute(f"update news_sources set {columns} where id = ?", (*changes.values(), source_id))  # noqa: S608
    return await sources(svc, admin)


@router.delete("/sources/{source_id}")
async def delete_source(source_id: int, svc: Svc, admin: Admin):
    if not svc.db.execute("delete from news_sources where id = ?", (source_id,)).rowcount:
        raise ApiError(404, "not_found", "source not found")
    return await sources(svc, admin)


# -- config ----------------------------------------------------------------------------------------------

CONFIG_KEYS = {
    "autoApprove": "auto_approve",
    "systemDecisionsPerUserDay": "system_decisions_per_user_day",
    "assetUniverse": "asset_universe",
    "defaultSymbols": "default_symbols",
    "defaultStartingCapital": "default_starting_capital",
    "termsVersion": "terms_version",
    "minAppVersion": "min_app_version",
}


def _config(svc) -> dict:
    return {api: svc.db.config(key) for api, key in CONFIG_KEYS.items()}


@router.get("/config")
async def get_config(svc: Svc, admin: Admin):
    return _config(svc)


class ConfigIn(CamelModel):
    auto_approve: bool | None = None
    system_decisions_per_user_day: int | None = Field(default=None, ge=0, le=10_000)
    asset_universe: list[str] | None = Field(default=None, min_length=1, max_length=100)
    default_symbols: list[str] | None = Field(default=None, min_length=1, max_length=24)
    default_starting_capital: float | None = Field(default=None, ge=100, le=10_000_000)
    terms_version: int | None = Field(default=None, ge=1)
    min_app_version: int | None = Field(default=None, ge=1)


@router.put("/config")
async def put_config(body: ConfigIn, svc: Svc, admin: Admin):
    values = body.model_dump(exclude_none=True)
    universe = values.get("asset_universe")
    if universe is not None:
        universe = list(dict.fromkeys(a.upper().strip() for a in universe if a.strip()))
        if any(not a.isalnum() or len(a) > 12 for a in universe):
            raise ApiError(400, "validation", "symbols must be letters and digits")
        values["asset_universe"] = universe
    effective_universe = set(universe or svc.db.config("asset_universe", []))
    if "default_symbols" in values:
        values["default_symbols"] = [a.upper().strip() for a in values["default_symbols"]]
        if any(a not in effective_universe for a in values["default_symbols"]):
            raise ApiError(400, "validation", "default symbols must be in the universe")
    with svc.db.transaction():
        for key, value in values.items():
            svc.db.set_config(key, value)
    return _config(svc)
