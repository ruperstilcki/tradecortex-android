import json

import httpx
import pytest

from tests.fakes import gemini_quota, gemini_text, openai_text
from tradecortex.clock import next_midnight_ms
from tradecortex.llm.chain import LlmUnavailable
from tradecortex.llm.prompts import parse_analysis, parse_review
from tradecortex.llm.providers import ErrorKind, LlmRequest, classify_gemini_error, classify_openai_error, extract_json

REQ = LlmRequest(system="s", prompt="p")


def add_model(svc, owner=None, provider="gemini", model="gemini-flash", role="both", priority=0, base_url=None):
    return svc.db.insert(
        "insert into llm_models(owner_user_id, provider, base_url, model, label, api_key_enc, key_hint, role, priority, "
        "created_at) values (?, ?, ?, ?, '', ?, '…test', ?, ?, 0)",
        (owner, provider, base_url, model, svc.keybox.encrypt("secret-key-123"), role, priority),
    )


def add_user(svc, email="u@example.com", use_system=1, limit=None):
    uid = svc.db.insert(
        "insert into users(google_sub, email, status, use_system_llm, llm_daily_limit, created_at, last_seen_at) "
        "values (?, ?, 'approved', ?, ?, 0, 0)",
        (email, email, use_system, limit),
    )
    return uid


# -- classification -----------------------------------------------------------------------------------


def test_gemini_daily_vs_minute_quota():
    daily = classify_gemini_error(429, gemini_quota(per_day=True).json())
    minute = classify_gemini_error(429, gemini_quota(per_day=False).json())
    assert daily.kind == ErrorKind.DAILY_QUOTA
    assert minute.kind == ErrorKind.RATE_LIMIT and minute.retry_after_s == 36
    assert classify_gemini_error(400, {"error": {"message": "API key not valid. Please pass a valid API key."}}).kind == ErrorKind.INVALID
    assert classify_gemini_error(503, {}).kind == ErrorKind.TRANSIENT


def test_openai_compatible_errors():
    assert classify_openai_error(402, {"error": {"message": "Insufficient credits"}}).kind == ErrorKind.CREDITS
    assert classify_openai_error(429, {"error": {"code": "insufficient_quota", "message": "x"}}).kind == ErrorKind.CREDITS
    assert classify_openai_error(429, {"error": {"message": "Rate limit exceeded: free-models-per-day"}}).kind == ErrorKind.DAILY_QUOTA
    e = classify_openai_error(429, {"error": {"message": "slow down"}}, "20")
    assert e.kind == ErrorKind.RATE_LIMIT and e.retry_after_s == 20
    assert classify_openai_error(401, {"error": {"message": "bad key"}}).kind == ErrorKind.INVALID


def test_extract_json_tolerates_fences():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ValueError):
        extract_json("no json here")


# -- parsing ------------------------------------------------------------------------------------------


def test_analysis_drops_unknown_symbols_and_clamps():
    text = json.dumps(
        {
            "items": [
                {"id": 1, "relevant": True, "category": "listing", "novelty": "new", "horizon": "hours",
                 "summary": "x", "signals": [
                     {"asset": "eth", "direction": "bullish", "impact": 9, "confidence": 1.7},
                     {"asset": "FAKECOIN", "direction": "bullish", "impact": 5, "confidence": 1},
                     {"asset": "MARKET", "direction": "bearish", "impact": 2, "confidence": 0.4},
                 ]},
                {"id": 99, "relevant": True, "signals": []},  # not in the batch
                {"id": 2, "relevant": False, "signals": [{"asset": "BTC", "direction": "bullish", "impact": 5, "confidence": 1}]},
            ]
        }
    )
    out = parse_analysis(text, {1, 2}, {"BTC", "ETH"})
    assert set(out) == {1, 2}
    assets = {s.asset: s for s in out[1].signals}
    assert set(assets) == {"ETH", "MARKET"}
    assert assets["ETH"].impact == 5 and assets["ETH"].confidence == 1.0
    assert out[2].signals == ()


def test_review_only_accepts_known_ids():
    out = parse_review('{"decisions":[{"id":"BTC-buy","approve":true,"reason":"ok"},{"id":"X","approve":true}]}', {"BTC-buy"})
    assert out == {"BTC-buy": (True, "ok")}


# -- chain --------------------------------------------------------------------------------------------


async def test_falls_back_and_marks_daily_quota(svc, llm, clock):
    first = add_model(svc, priority=0, model="first")
    second = add_model(svc, priority=1, model="second")

    def respond(call):
        return gemini_quota(per_day=True) if "first" in call["url"] else gemini_text({"ok": 1})

    llm.responder = respond
    result, used = await svc.chain.complete(svc.chain.system_models("analysis"), REQ, extract_json, role="analysis")
    assert result == {"ok": 1} and used.id == second
    row = svc.db.one("select * from llm_models where id = ?", (first,))
    assert row["exhausted_until"] == next_midnight_ms(clock.now_ms(), "America/Los_Angeles")
    assert row["exhausted_reason"] == "daily_quota"
    # The exhausted model is skipped next time without a request.
    llm.calls.clear()
    await svc.chain.complete(svc.chain.system_models("analysis"), REQ, extract_json, role="analysis")
    assert len(llm.calls) == 1 and "second" in llm.calls[0]["url"]


async def test_bad_output_cools_down_and_unavailable_reports_next_time(svc, llm, clock):
    add_model(svc, model="only")
    llm.responder = lambda call: gemini_text("not json at all")
    with pytest.raises(LlmUnavailable) as e:
        await svc.chain.complete(svc.chain.system_models("analysis"), REQ, extract_json, role="analysis")
    assert e.value.next_at == clock.now_ms() + 60_000


async def test_user_models_first_then_system_within_the_daily_limit(svc, llm):
    uid = add_user(svc, limit=1)
    own = add_model(svc, owner=uid, provider="openai", model="own-model", base_url="https://llm.example.com/v1", role="decision")
    system = add_model(svc, model="sys", role="decision")
    llm.responder = lambda call: (
        httpx.Response(402, json={"error": {"message": "no credits"}}) if "llm.example.com" in call["url"]
        else gemini_text({"ok": True})
    )
    models = svc.chain.decision_models(uid)
    assert [m.id for m in models] == [own, system]
    _, used = await svc.chain.complete(models, REQ, extract_json, role="decision", user_id=uid)
    assert used.id == system
    assert svc.db.one("select exhausted_reason from llm_models where id = ?", (own,))["exhausted_reason"] == "credits"
    assert svc.chain.system_decisions_used(uid) == 1
    # Limit of 1 reached: system models are no longer offered.
    assert [m.id for m in svc.chain.decision_models(uid)] == [own]


async def test_system_models_off_when_user_opts_out(svc):
    uid = add_user(svc, use_system=0)
    add_model(svc, role="decision")
    assert svc.chain.decision_models(uid) == []


async def test_openai_retries_without_json_mode(svc, llm):
    add_model(svc, provider="openai", model="m", base_url="https://llm.example.com/v1")

    def respond(call):
        if "response_format" in call["body"]:
            return httpx.Response(400, json={"error": {"message": "response_format is not supported"}})
        return openai_text({"ok": 2})

    llm.responder = respond
    result, _ = await svc.chain.complete(svc.chain.system_models("analysis"), REQ, extract_json, role="analysis")
    assert result == {"ok": 2}
