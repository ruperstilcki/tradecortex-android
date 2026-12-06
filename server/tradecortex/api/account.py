"""Sign-in, account, onboarding, deletion, public config (SPEC §5, §11)."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import Field

from tradecortex.api.common import ApiError, CamelModel, Svc, Token, User
from tradecortex.auth import AuthError
from tradecortex.exchanges.profiles import load_profiles
from tradecortex.quant.plans import plans_public, risk_profiles_public

router = APIRouter(prefix="/v1")


def me_json(svc, user) -> dict:
    terms = int(svc.db.config("terms_version", 1))
    return {
        "id": user["id"],
        "email": user["email"],
        "name": user["name"],
        "role": user["role"],
        "status": user["status"],
        "termsVersion": terms,
        "termsAccepted": user["terms_version"] >= terms,
        "useSystemLlm": bool(user["use_system_llm"]),
    }


class GoogleSignIn(CamelModel):
    id_token: str = Field(min_length=20, max_length=5000)


@router.post("/auth/google")
async def sign_in(body: GoogleSignIn, svc: Svc):
    try:
        token, user_id = await svc.auth.sign_in(body.id_token)
    except AuthError as e:
        raise ApiError(401, "invalid_token", str(e)) from e
    user = svc.db.one("select * from users where id = ?", (user_id,))
    if user["status"] == "blocked":
        svc.auth.sign_out(token)
        raise ApiError(403, "blocked", "account blocked")
    return {"token": token, "user": me_json(svc, user)}


@router.post("/auth/logout")
async def sign_out(svc: Svc, token: Token):
    svc.auth.sign_out(token)
    return {"ok": True}


@router.get("/me")
async def me(svc: Svc, user: User):
    return me_json(svc, user)


class Onboarding(CamelModel):
    terms_version: int
    adult: bool


@router.post("/me/onboarding")
async def onboarding(body: Onboarding, svc: Svc, user: User):
    current = int(svc.db.config("terms_version", 1))
    if not body.adult:
        raise ApiError(400, "adult_required", "the app is for adults only")
    if body.terms_version != current:
        raise ApiError(409, "terms_changed", "terms changed, reload them")
    svc.db.execute("update users set terms_version = ? where id = ?", (current, user["id"]))
    return me_json(svc, svc.db.one("select * from users where id = ?", (user["id"],)))


class MeUpdate(CamelModel):
    use_system_llm: bool | None = None


@router.put("/me")
async def update_me(body: MeUpdate, svc: Svc, user: User):
    if body.use_system_llm is not None:
        svc.db.execute("update users set use_system_llm = ? where id = ?", (int(body.use_system_llm), user["id"]))
    return me_json(svc, svc.db.one("select * from users where id = ?", (user["id"],)))


@router.delete("/me")
async def delete_me(svc: Svc, user: User):
    """Deletes the account and every row that belongs to it (Play account deletion rule)."""
    with svc.db.transaction():
        svc.db.execute("delete from llm_usage where user_id = ?", (user["id"],))
        svc.db.execute("delete from users where id = ?", (user["id"],))  # the rest cascades
    return {"ok": True}


@router.get("/config/public")
async def public_config(svc: Svc):
    return {
        "termsVersion": int(svc.db.config("terms_version", 1)),
        "minAppVersion": int(svc.db.config("min_app_version", 1)),
        "assetUniverse": svc.db.config("asset_universe", []),
        "plans": [
            {
                "id": p["id"],
                "cadenceMs": p["cadence_ms"],
                "timeframe": p["timeframe"],
                "timeStopMs": p["time_stop_ms"],
            }
            for p in plans_public()
        ],
        "riskProfiles": {
            k: {
                "riskPerTrade": v["risk_per_trade"],
                "maxPosition": v["max_position"],
                "maxOpenPositions": v["max_open_positions"],
                "minEdge": v["min_edge"],
                "dailyLossLimit": v["daily_loss_limit"],
                "maxDrawdown": v["max_drawdown"],
                "maxExposure": v["max_exposure"],
            }
            for k, v in risk_profiles_public().items()
        },
        "exchanges": [exchange_json(p) for p in load_profiles(svc.db).values() if p.enabled],
    }


def exchange_json(p) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "makerFee": p.maker_fee,
        "takerFee": p.taker_fee,
        "discountName": p.discount_name,
        "discountRate": p.discount_rate,
        "quote": p.quote,
        "enabled": p.enabled,
    }
