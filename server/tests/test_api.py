import pytest
from fastapi.testclient import TestClient

from tests.conftest import ADMIN_EMAIL, token_for
from tradecortex.main import create_app


@pytest.fixture
def client(svc, market):
    market.set_price("binance", "BTC/USDT", 45_000.0)
    market.set_price("binance", "ETH/USDT", 1_400.0)
    market.set_price("kraken", "BTC/USD", 45_000.0)
    with TestClient(create_app(svc, start_agent=False)) as c:
        yield c


def sign_in(client, sub, email):
    r = client.post("/v1/auth/google", json={"idToken": token_for(sub, email)})
    assert r.status_code == 200, r.text
    return r.json()


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def onboard(client, token):
    r = client.post("/v1/me/onboarding", json={"termsVersion": 1, "adult": True}, headers=auth(token))
    assert r.status_code == 200, r.text


@pytest.fixture
def admin(client):
    data = sign_in(client, "admin-sub", ADMIN_EMAIL)
    assert data["user"]["role"] == "admin" and data["user"]["status"] == "approved"
    onboard(client, data["token"])
    return data["token"]


def test_health_and_public_config(client):
    assert client.get("/health").json()["ok"]
    cfg = client.get("/v1/config/public").json()
    assert {p["id"] for p in cfg["plans"]} == {"day", "week", "month", "quarter", "half_year"}
    assert {e["id"] for e in cfg["exchanges"]} == {"binance", "okx", "bybit", "kraken"}


def test_waiting_list_until_the_admin_approves(client, admin):
    user = sign_in(client, "u1", "tester@example.com")
    assert user["user"]["status"] == "pending"
    token = user["token"]
    assert client.get("/v1/settings", headers=auth(token)).json()["error"] == "not_approved"
    users = client.get("/v1/admin/users", headers=auth(admin)).json()["items"]
    uid = next(u["id"] for u in users if u["email"] == "tester@example.com")
    assert client.post(f"/v1/admin/users/{uid}", json={"status": "approved"}, headers=auth(admin)).status_code == 200
    assert client.get("/v1/settings", headers=auth(token)).json()["error"] == "terms_required"
    onboard(client, token)
    settings = client.get("/v1/settings", headers=auth(token)).json()
    assert settings["exchangeId"] == "binance" and settings["plan"] == "week"
    # Non-admins cannot reach admin routes.
    assert client.get("/v1/admin/users", headers=auth(token)).status_code == 403


def test_errors_have_stable_codes(client):
    assert client.get("/v1/me").json()["error"] == "unauthorized"
    assert client.get("/v1/me", headers=auth("nope")).json()["error"] == "unauthorized"
    r = client.post("/v1/auth/google", json={"idToken": "x" * 30})
    assert r.status_code == 401 and r.json()["error"] == "invalid_token"


def test_settings_validation_and_profiles(client, admin):
    h = auth(admin)
    r = client.put("/v1/settings", json={"riskProfile": "aggressive", "plan": "day", "symbols": ["btc", "ETH"]}, headers=h)
    body = r.json()
    assert body["risk"]["riskPerTrade"] == 0.02 and body["plan"] == "day" and body["symbols"] == ["BTC", "ETH"]
    body = client.put("/v1/settings", json={"risk": {"maxOpenPositions": 2}}, headers=h).json()
    assert body["riskProfile"] == "custom" and body["risk"]["maxOpenPositions"] == 2
    assert client.put("/v1/settings", json={"symbols": ["NOPE"]}, headers=h).json()["error"] == "validation"
    assert client.put("/v1/settings", json={"risk": {"riskPerTrade": 0.5}}, headers=h).json()["error"] == "validation"
    assert client.put("/v1/settings", json={"bogus": 1}, headers=h).json()["error"] == "validation"


def test_llm_models_never_return_the_key(client, admin):
    h = auth(admin)
    r = client.post("/v1/llm/models", json={"provider": "gemini", "model": "models/gemini-flash",
                                             "apiKey": "AIzaSECRETKEY1234"}, headers=h)
    model = r.json()
    assert model["model"] == "gemini-flash" and model["keyHint"] == "…1234" and "apiKey" not in model
    assert "SECRET" not in r.text
    second = client.post("/v1/llm/models", json={"provider": "openai", "model": "gpt-x", "apiKey": "sk-abcdefgh",
                                                  "baseUrl": "https://api.example.com/v1"}, headers=h).json()
    ids = [second["id"], model["id"]]
    ordered = client.post("/v1/llm/models/order", json={"ids": ids}, headers=h).json()["items"]
    assert [m["id"] for m in ordered] == ids
    bad = client.post("/v1/llm/models", json={"provider": "openai", "model": "m", "apiKey": "sk-abcdefgh",
                                               "baseUrl": "https://169.254.169.254/v1"}, headers=h)
    assert bad.json()["error"] == "validation"
    status = client.get("/v1/llm/status", headers=h).json()
    assert status["activeModel"] == "gemini-flash" or status["activeModel"] == "gpt-x"
    assert client.delete(f"/v1/llm/models/{model['id']}", headers=h).json()["ok"]


def test_admin_system_models_have_roles(client, admin):
    h = auth(admin)
    m = client.post("/v1/admin/llm/models", json={"provider": "gemini", "model": "flash-lite", "apiKey": "AIzaKEY12345",
                                                   "role": "analysis"}, headers=h).json()
    assert m["role"] == "analysis"
    assert client.put(f"/v1/admin/llm/models/{m['id']}", json={"role": "both"}, headers=h).json()["role"] == "both"
    assert client.get("/v1/admin/overview", headers=h).json()["systemModels"] == 1


def test_portfolio_agent_and_exchange_switch(client, admin, svc):
    h = auth(admin)
    p = client.get("/v1/portfolio", headers=h).json()
    assert p["equity"] == 10_000 and p["exchangeId"] == "binance" and p["benchmark"] == pytest.approx(10_000)
    assert client.post("/v1/agent/start", headers=h).json()["agent"]["status"] == "running"
    # An open position blocks switching unless it is closed first.
    pid = p["id"]
    svc.db.execute(
        "insert into positions(portfolio_id, symbol, asset, qty, entry_price, cost, entry_fee, stop_loss, take_profit, "
        "sl_distance, highest_price, plan, time_stop_at, opened_at, last_checked_at) values "
        "(?, 'ETH/USDT', 'ETH', 1, 1400, 1401.4, 1.4, 1380, 1440, 20, 1400, 'week', 9999999999999, 0, 0)",
        (pid,),
    )
    svc.db.execute("update portfolios set cash = cash - 1401.4 where id = ?", (pid,))
    r = client.post("/v1/settings/exchange", json={"exchangeId": "kraken"}, headers=h)
    assert r.status_code == 409 and r.json()["error"] == "positions_open"
    r = client.post("/v1/settings/exchange", json={"exchangeId": "kraken", "closePositions": True}, headers=h)
    assert r.json()["exchangeId"] == "kraken"
    kraken = client.get("/v1/portfolio", headers=h).json()
    assert kraken["quote"] == "USD" and kraken["positions"] == []
    trades = svc.db.all("select * from trades where reason = 'manual'")
    assert len(trades) == 1
    stop = client.post("/v1/agent/stop", json={"closePositions": True}, headers=h).json()
    assert stop["settings"]["agent"]["status"] == "stopped"


def test_events_start_from_now(client, admin):
    h = auth(admin)
    first = client.get("/v1/events", headers=h).json()
    assert first["items"] == []
    assert client.get(f"/v1/events?after={first['latestId']}", headers=h).json()["items"] == []


def test_reset_and_delete_account(client, admin, svc):
    h = auth(admin)
    p = client.post("/v1/portfolio/reset", json={"startingCapital": 2500}, headers=h).json()
    assert p["equity"] == 2500
    assert client.delete("/v1/me", headers=h).json()["ok"]
    assert svc.db.scalar("select count(*) from users") == 0
    assert svc.db.scalar("select count(*) from portfolios") == 0
    assert client.get("/v1/me", headers=h).json()["error"] == "unauthorized"


def test_admin_config_and_sources(client, admin):
    h = auth(admin)
    cfg = client.put("/v1/admin/config", json={"systemDecisionsPerUserDay": 10, "autoApprove": True}, headers=h).json()
    assert cfg["systemDecisionsPerUserDay"] == 10 and cfg["autoApprove"] is True
    assert sign_in(client, "u2", "new@example.com")["user"]["status"] == "approved"
    sources = client.post("/v1/admin/sources", json={"name": "Blog", "url": "https://blog.example.com/feed"}, headers=h).json()
    assert sources["items"][-1]["name"] == "Blog"
    fees = client.put("/v1/admin/exchanges/kraken", json={"takerFee": 0.0035}, headers=h).json()["items"]
    assert next(e for e in fees if e["id"] == "kraken")["takerFee"] == 0.0035


def test_missing_settings_row_is_recreated(client, admin, svc):
    svc.db.execute("delete from user_settings")
    assert client.get("/v1/settings", headers=auth(admin)).json()["plan"] == "week"


def test_unexpected_errors_are_json(svc, monkeypatch):
    monkeypatch.setattr(svc.analyzer, "pending_count", lambda: 1 / 0)
    with TestClient(create_app(svc, start_agent=False), raise_server_exceptions=False) as c:
        token = sign_in(c, "admin-sub", ADMIN_EMAIL)["token"]
        onboard(c, token)
        r = c.get("/v1/admin/overview", headers=auth(token))
    assert r.status_code == 500 and r.json()["error"] == "server_error"


async def test_concurrent_requests_share_the_database_safely(svc):
    """The phone loads several screens at once; every request must see one consistent database."""
    import asyncio

    import httpx

    app = create_app(svc, start_agent=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        token = (await c.post("/v1/auth/google", json={"idToken": token_for("admin-sub", ADMIN_EMAIL)})).json()["token"]
        await c.post("/v1/me/onboarding", json={"termsVersion": 1, "adult": True}, headers=auth(token))
        paths = ["/v1/me", "/v1/settings", "/v1/llm/status", "/v1/llm/models", "/v1/news", "/v1/decisions"] * 15
        responses = await asyncio.gather(*(c.get(p, headers=auth(token)) for p in paths))
    assert [r.status_code for r in responses] == [200] * len(paths)
