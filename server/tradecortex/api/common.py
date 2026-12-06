"""Shared API pieces: errors, authentication dependencies, request models (SPEC §11).

Every dependency is `async def`: FastAPI runs plain `def` dependencies in a thread pool, and the
single SQLite connection must only be used from the event loop thread.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, Request
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from tradecortex.agent.settings import ensure_settings
from tradecortex.services import Services


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.status = status
        self.code = code
        self.message = message or code


class CamelModel(BaseModel):
    """Request bodies use camelCase like the Kotlin client."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


async def services(request: Request) -> Services:
    return request.app.state.services


Svc = Annotated[Services, Depends(services)]


async def bearer_token(authorization: Annotated[str | None, Header()] = None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ApiError(401, "unauthorized", "sign in first")
    return authorization[7:].strip()


Token = Annotated[str, Depends(bearer_token)]


async def current_user(svc: Svc, token: Token):
    user = svc.auth.user_for_token(token)
    if user is None:
        raise ApiError(401, "unauthorized", "session expired")
    if user["status"] == "blocked":
        raise ApiError(403, "blocked", "account blocked")
    return user


User = Annotated[object, Depends(current_user)]


async def approved_user(svc: Svc, user: User):
    if user["status"] != "approved":
        raise ApiError(403, "not_approved", "waiting for approval")
    if user["terms_version"] < int(svc.db.config("terms_version", 1)):
        raise ApiError(403, "terms_required", "accept the terms first")
    ensure_settings(svc.db, user["id"], svc.clock.now_ms())  # normally made at sign-in; never fail without it
    return user


Approved = Annotated[object, Depends(approved_user)]


async def admin_user(user: Approved):
    if user["role"] != "admin":
        raise ApiError(403, "forbidden", "admin only")
    return user


Admin = Annotated[object, Depends(admin_user)]


def page(before: int | None, limit: int) -> tuple[int, int]:
    return (before if before and before > 0 else 2**62), max(1, min(limit, 100))
