"""LLM model chips: the user's own models and, for the admin, the system models (SPEC §6)."""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlparse

from fastapi import APIRouter
from pydantic import Field

from tradecortex.api.common import Approved, ApiError, CamelModel, Svc
from tradecortex.clock import utc_day
from tradecortex.keybox import key_hint
from tradecortex.llm.chain import model_status

router = APIRouter(prefix="/v1")

MODEL_NAME = re.compile(r"^[A-Za-z0-9._:/@+-]{1,120}$")
ROLES = ("analysis", "decision", "both")


def validate_base_url(url: str) -> str:
    """https only, and not an internal address: the server itself sends requests there."""
    parsed = urlparse(url.strip())
    if parsed.scheme != "https" or not parsed.hostname:
        raise ApiError(400, "validation", "base URL must start with https://")
    host = parsed.hostname.lower()
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".internal"):
        raise ApiError(400, "validation", "internal addresses are not allowed")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and not ip.is_global:
        raise ApiError(400, "validation", "internal addresses are not allowed")
    return url.strip().rstrip("/")


def clean_model_name(provider: str, model: str) -> str:
    model = model.strip()
    if provider == "gemini" and model.startswith("models/"):
        model = model[len("models/") :]
    if not MODEL_NAME.match(model) or (provider == "gemini" and "/" in model):
        raise ApiError(400, "validation", "invalid model name")
    return model


def model_json(svc, row, *, admin: bool) -> dict:
    now = svc.clock.now_ms()
    usage = svc.db.one(
        "select coalesce(sum(calls), 0) as calls, coalesce(sum(errors), 0) as errors from llm_usage "
        "where day = ? and model_id = ?",
        (utc_day(now), row["id"]),
    )
    out = {
        "id": row["id"],
        "provider": row["provider"],
        "baseUrl": row["base_url"],
        "model": row["model"],
        "label": row["label"],
        "keyHint": row["key_hint"],
        "role": row["role"],
        "priority": row["priority"],
        "enabled": bool(row["enabled"]),
        "status": model_status(row, now),
        "availableAt": max(row["cooldown_until"], row["exhausted_until"]) or None,
        "exhaustedReason": row["exhausted_reason"] if row["exhausted_until"] > now else None,
        "invalidReason": row["invalid_reason"],
        "lastError": row["last_error"],
        "lastUsedAt": row["last_used_at"],
        "callsToday": usage["calls"],
        "errorsToday": usage["errors"],
    }
    if not admin:
        out.pop("role")
    return out


class ModelIn(CamelModel):
    provider: str
    model: str = Field(min_length=1, max_length=120)
    api_key: str = Field(min_length=8, max_length=500)
    base_url: str | None = Field(default=None, max_length=300)
    label: str = Field(default="", max_length=40)
    role: str = "decision"
    enabled: bool = True


class ModelUpdate(CamelModel):
    model: str | None = Field(default=None, min_length=1, max_length=120)
    api_key: str | None = Field(default=None, min_length=8, max_length=500)
    base_url: str | None = Field(default=None, max_length=300)
    label: str | None = Field(default=None, max_length=40)
    role: str | None = None
    enabled: bool | None = None


class OrderIn(CamelModel):
    ids: list[int] = Field(max_length=50)


# -- shared CRUD (owner None = system) ----------------------------------------------------------------


def _owner_clause(owner: int | None) -> tuple[str, tuple]:
    return ("owner_user_id is null", ()) if owner is None else ("owner_user_id = ?", (owner,))


def list_models(svc, owner: int | None, admin: bool) -> dict:
    where, args = _owner_clause(owner)
    rows = svc.db.all(f"select * from llm_models where {where} order by priority, id", args)  # noqa: S608
    return {"items": [model_json(svc, r, admin=admin) for r in rows]}


def create_model(svc, owner: int | None, body: ModelIn, admin: bool) -> dict:
    if body.provider not in ("gemini", "openai"):
        raise ApiError(400, "validation", "provider must be gemini or openai")
    if admin and body.role not in ROLES:
        raise ApiError(400, "validation", "role must be analysis, decision or both")
    base_url = None
    if body.provider == "openai":
        if not body.base_url:
            raise ApiError(400, "validation", "base URL is required for OpenAI-compatible providers")
        base_url = validate_base_url(body.base_url)
    where, args = _owner_clause(owner)
    count = svc.db.scalar(f"select count(*) from llm_models where {where}", args)  # noqa: S608
    if count >= 20:
        raise ApiError(400, "validation", "at most 20 models")
    priority = svc.db.scalar(f"select coalesce(max(priority), -1) + 1 from llm_models where {where}", args)  # noqa: S608
    model_id = svc.db.insert(
        "insert into llm_models(owner_user_id, provider, base_url, model, label, api_key_enc, key_hint, role, "
        "priority, enabled, created_at) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            owner,
            body.provider,
            base_url,
            clean_model_name(body.provider, body.model),
            body.label.strip(),
            svc.keybox.encrypt(body.api_key.strip()),
            key_hint(body.api_key),
            body.role if admin else "decision",
            priority,
            int(body.enabled),
            svc.clock.now_ms(),
        ),
    )
    return model_json(svc, svc.db.one("select * from llm_models where id = ?", (model_id,)), admin=admin)


def update_model(svc, owner: int | None, model_id: int, body: ModelUpdate, admin: bool) -> dict:
    where, args = _owner_clause(owner)
    row = svc.db.one(f"select * from llm_models where id = ? and {where}", (model_id, *args))  # noqa: S608
    if row is None:
        raise ApiError(404, "not_found", "model not found")
    changes: dict = {}
    if body.model is not None:
        changes["model"] = clean_model_name(row["provider"], body.model)
    if body.api_key is not None:
        changes["api_key_enc"] = svc.keybox.encrypt(body.api_key.strip())
        changes["key_hint"] = key_hint(body.api_key)
    if body.base_url is not None and row["provider"] == "openai":
        changes["base_url"] = validate_base_url(body.base_url)
    if body.label is not None:
        changes["label"] = body.label.strip()
    if body.role is not None and admin:
        if body.role not in ROLES:
            raise ApiError(400, "validation", "role must be analysis, decision or both")
        changes["role"] = body.role
    if body.enabled is not None:
        changes["enabled"] = int(body.enabled)
    # Any edit gives the model a fresh chance; a new key or model also clears quota marks.
    changes["invalid_reason"] = None
    changes["cooldown_until"] = 0
    if "api_key_enc" in changes or "model" in changes:
        changes["exhausted_until"] = 0
        changes["exhausted_reason"] = None
    columns = ", ".join(f"{k} = ?" for k in changes)
    svc.db.execute(f"update llm_models set {columns} where id = ?", (*changes.values(), model_id))  # noqa: S608
    return model_json(svc, svc.db.one("select * from llm_models where id = ?", (model_id,)), admin=admin)


def delete_model(svc, owner: int | None, model_id: int) -> dict:
    where, args = _owner_clause(owner)
    deleted = svc.db.execute(f"delete from llm_models where id = ? and {where}", (model_id, *args)).rowcount  # noqa: S608
    if not deleted:
        raise ApiError(404, "not_found", "model not found")
    return {"ok": True}


def order_models(svc, owner: int | None, ids: list[int], admin: bool) -> dict:
    where, args = _owner_clause(owner)
    mine = {r["id"] for r in svc.db.all(f"select id from llm_models where {where}", args)}  # noqa: S608
    if set(ids) != mine:
        raise ApiError(400, "validation", "send every model id exactly once")
    with svc.db.transaction():
        for i, model_id in enumerate(ids):
            svc.db.execute("update llm_models set priority = ? where id = ?", (i, model_id))
    return list_models(svc, owner, admin)


# -- the user's own models -------------------------------------------------------------------------


@router.get("/llm/models")
async def my_models(svc: Svc, user: Approved):
    return list_models(svc, user["id"], admin=False)


@router.post("/llm/models")
async def add_my_model(body: ModelIn, svc: Svc, user: Approved):
    return create_model(svc, user["id"], body, admin=False)


@router.put("/llm/models/{model_id}")
async def edit_my_model(model_id: int, body: ModelUpdate, svc: Svc, user: Approved):
    return update_model(svc, user["id"], model_id, body, admin=False)


@router.delete("/llm/models/{model_id}")
async def delete_my_model(model_id: int, svc: Svc, user: Approved):
    return delete_model(svc, user["id"], model_id)


@router.post("/llm/models/order")
async def order_my_models(body: OrderIn, svc: Svc, user: Approved):
    return order_models(svc, user["id"], body.ids, admin=False)


@router.get("/llm/status")
async def llm_status(svc: Svc, user: Approved):
    now = svc.clock.now_ms()
    own = svc.chain.user_models(user["id"])
    system = svc.chain.system_models("decision")
    own_ready = [m for m in own if (at := m.available_at()) is not None and at <= now]
    system_ready = [m for m in system if (at := m.available_at()) is not None and at <= now]
    used = svc.chain.system_decisions_used(user["id"])
    limit = svc.chain.system_decision_limit(user["id"])
    use_system = bool(user["use_system_llm"])
    if own_ready:
        active = own_ready[0].display
    elif use_system and system_ready and used < limit:
        active = "TradeCortex"
    else:
        active = None
    return {
        "activeModel": active,
        "ownModels": len(own),
        "ownAvailable": len(own_ready),
        "useSystemLlm": use_system,
        "systemAvailable": bool(system_ready),
        "systemDecisionsUsed": used,
        "systemDecisionLimit": limit,
    }
