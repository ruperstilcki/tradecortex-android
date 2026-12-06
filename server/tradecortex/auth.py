"""Google sign-in, sessions, roles and the waiting list (SPEC §5)."""

from __future__ import annotations

import asyncio
import hashlib
import secrets
from collections.abc import Callable
from dataclasses import dataclass

from tradecortex.agent.settings import ensure_settings
from tradecortex.clock import DAY, Clock
from tradecortex.config import Settings
from tradecortex.db import Database

SESSION_TTL = 180 * DAY


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    email: str
    name: str


class AuthError(Exception):
    pass


def google_verifier(client_ids: tuple[str, ...]) -> Callable[[str], GoogleIdentity]:
    """Checks a Google ID token's signature, expiry, issuer and audience (the OAuth Web client ID)."""

    def verify(token: str) -> GoogleIdentity:
        if not client_ids:
            raise AuthError("server has no TC_GOOGLE_CLIENT_IDS")
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token

        try:
            info = id_token.verify_oauth2_token(token, google_requests.Request(), audience=list(client_ids))
        except ValueError as e:
            raise AuthError(f"invalid token: {e}") from e
        if not info.get("email") or not info.get("email_verified"):
            raise AuthError("email not verified")
        return GoogleIdentity(str(info["sub"]), str(info["email"]).lower(), str(info.get("name") or ""))

    return verify


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AuthService:
    def __init__(
        self, db: Database, clock: Clock, settings: Settings, verify: Callable[[str], GoogleIdentity]
    ) -> None:
        self.db = db
        self.clock = clock
        self.settings = settings
        self.verify = verify

    async def sign_in(self, id_token: str) -> tuple[str, int]:
        identity = await asyncio.to_thread(self.verify, id_token)
        now = self.clock.now_ms()
        is_admin = identity.email in self.settings.admin_emails
        row = self.db.one("select * from users where google_sub = ?", (identity.sub,))
        with self.db.transaction():
            if row is None:
                status = "approved" if is_admin or self.db.config("auto_approve", False) else "pending"
                user_id = self.db.insert(
                    "insert into users(google_sub, email, name, role, status, created_at, last_seen_at) "
                    "values (?, ?, ?, ?, ?, ?, ?)",
                    (identity.sub, identity.email, identity.name, "admin" if is_admin else "user", status, now, now),
                )
            else:
                user_id = row["id"]
                self.db.execute(
                    "update users set email = ?, name = ?, last_seen_at = ? where id = ?",
                    (identity.email, identity.name or row["name"], now, user_id),
                )
                if is_admin:  # admin emails are always admins and approved
                    self.db.execute("update users set role = 'admin', status = 'approved' where id = ?", (user_id,))
            ensure_settings(self.db, user_id, now)
            token = secrets.token_urlsafe(32)
            self.db.execute(
                "insert into sessions(token_hash, user_id, created_at, expires_at) values (?, ?, ?, ?)",
                (_hash(token), user_id, now, now + SESSION_TTL),
            )
        return token, user_id

    def user_for_token(self, token: str):
        now = self.clock.now_ms()
        row = self.db.one(
            "select u.* from sessions s join users u on u.id = s.user_id where s.token_hash = ? and s.expires_at > ?",
            (_hash(token), now),
        )
        return row

    def sign_out(self, token: str) -> None:
        self.db.execute("delete from sessions where token_hash = ?", (_hash(token),))
