"""Server settings from environment variables (SPEC §12)."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _list(value: str | None) -> tuple[str, ...]:
    return tuple(part.strip() for part in (value or "").split(",") if part.strip())


@dataclass(frozen=True)
class Settings:
    db_path: str = "/data/tradecortex.db"
    secret_key: str = ""
    google_client_ids: tuple[str, ...] = ()
    admin_emails: tuple[str, ...] = ()
    agent_enabled: bool = True
    user_agent: str = "Mozilla/5.0 (compatible; TradeCortexBot/0.1)"
    log_level: str = "INFO"

    @staticmethod
    def from_env() -> Settings:
        secret = os.environ.get("TC_SECRET_KEY", "").strip()
        if not secret:
            raise RuntimeError(
                "TC_SECRET_KEY is missing. Generate one with: "
                'python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
            )
        return Settings(
            db_path=os.environ.get("TC_DB_PATH", "/data/tradecortex.db"),
            secret_key=secret,
            google_client_ids=_list(os.environ.get("TC_GOOGLE_CLIENT_IDS")),
            admin_emails=tuple(e.lower() for e in _list(os.environ.get("TC_ADMIN_EMAILS"))),
            agent_enabled=os.environ.get("TC_AGENT_ENABLED", "1") not in ("0", "false", "no"),
            user_agent=os.environ.get("TC_USER_AGENT", Settings.user_agent),
            log_level=os.environ.get("TC_LOG_LEVEL", "INFO"),
        )
