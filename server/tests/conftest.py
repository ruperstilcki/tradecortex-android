from __future__ import annotations

import httpx
import pytest
from cryptography.fernet import Fernet

from tests.fakes import FakeLlm, FakeMarket
from tradecortex.auth import AuthError, GoogleIdentity
from tradecortex.clock import FakeClock
from tradecortex.config import Settings
from tradecortex.services import build_services

ADMIN_EMAIL = "admin@example.com"


def fake_verify(token: str) -> GoogleIdentity:
    # Token format in tests: "google:<sub>:<email>" padded to the minimum length.
    if not token.startswith("google:"):
        raise AuthError("bad token")
    _, sub, email = token.split(":", 2)
    return GoogleIdentity(sub, email.strip().lower(), email.split("@")[0])


def token_for(sub: str, email: str) -> str:
    return f"google:{sub}:{email}".ljust(24)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(1_796_000_000_000)


@pytest.fixture
def market() -> FakeMarket:
    return FakeMarket()


@pytest.fixture
def llm() -> FakeLlm:
    return FakeLlm()


@pytest.fixture
def svc(clock, market, llm):
    settings = Settings(
        db_path=":memory:",
        secret_key=Fernet.generate_key().decode(),
        google_client_ids=("test-client",),
        admin_emails=(ADMIN_EMAIL,),
        agent_enabled=False,
    )
    http = httpx.AsyncClient(transport=llm.transport())
    return build_services(settings, clock=clock, market=market, http=http, verify=fake_verify)
