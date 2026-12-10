import json

import pytest

from tests.fakes import gemini_text, trending_candles
from tradecortex.agent.settings import ensure_settings, update_settings
from tradecortex.clock import HOUR, MINUTE


def setup_user(svc, clock, market, *, symbols=("ETH",), allow_without_llm=False):
    now = clock.now_ms()
    uid = svc.db.insert(
        "insert into users(google_sub, email, status, terms_version, created_at, last_seen_at) "
        "values ('s', 'u@example.com', 'approved', 1, ?, ?)",
        (now, now),
    )
    ensure_settings(svc.db, uid, now)
    update_settings(svc.db, uid, now, agent_enabled=1, symbols=json.dumps(list(symbols)),
                    allow_entries_without_llm=int(allow_without_llm))
    for asset, start in (("BTC", 40_000.0), ("ETH", 1_400.0)):
        symbol = f"{asset}/USDT"
        candles = trending_candles(start, 0.001, n=200, timeframe="1h", end_ms=now)
        market.candle_data[("binance", symbol, "1h")] = candles
        market.candle_data[("binance", symbol, "4h")] = trending_candles(start * 0.9, 0.002, 200, "4h", now)
        market.set_price("binance", symbol, candles[-1][4])
    return uid


def bullish_news(svc, clock, asset="ETH"):
    now = clock.now_ms()
    nid = svc.db.insert(
        "insert into news_items(source_name, title, title_hash, published_at, fetched_at, analysis_status, relevant, "
        "novelty, llm_summary) values ('t', 'Big ETH news', 'h1', ?, ?, 'done', 1, 'new', 'Very bullish.')",
        (now - 10 * MINUTE, now),
    )
    svc.db.insert(
        "insert into news_signals(news_id, asset, direction, impact, confidence, published_at) values (?, ?, 1, 5, 0.9, ?)",
        (nid, asset, now - 10 * MINUTE),
    )
    return nid


def add_decision_model(svc):
    svc.db.insert(
        "insert into llm_models(provider, model, api_key_enc, key_hint, role, created_at) values "
        "('gemini', 'pro', ?, '…', 'decision', 0)",
        (svc.keybox.encrypt("secret-key-123"),),
    )


async def test_bullish_news_opens_a_position_after_llm_approval(svc, clock, market, llm):
    uid = setup_user(svc, clock, market)
    bullish_news(svc, clock)
    add_decision_model(svc)
    seen = {}

    def respond(call):
        prompt = json.loads(call["body"]["contents"][0]["parts"][0]["text"])
        seen["prompt"] = prompt
        return gemini_text({"decisions": [{"id": p["id"], "approve": True, "reason": "Fresh catalyst."}
                                          for p in prompt["proposals"]]})

    llm.responder = respond
    await svc.engine.evaluate(uid)

    proposal = seen["prompt"]["proposals"][0]
    assert proposal["id"] == "ETH-buy" and proposal["news"][0]["title"] == "Big ETH news"
    decision = svc.db.one("select * from decisions")
    assert decision["status"] == "executed" and decision["llm_reason"] == "Fresh catalyst."
    pos = svc.db.one("select * from positions")
    portfolio = svc.db.one("select * from portfolios")
    assert pos["asset"] == "ETH" and pos["status"] == "open"
    assert pos["stop_loss"] < pos["entry_price"] < pos["take_profit"]
    assert portfolio["cash"] == pytest.approx(10_000 - pos["cost"])
    assert pos["entry_fee"] == pytest.approx((pos["cost"] - pos["entry_fee"]) * 0.001)
    # Never risks more than 1 % of equity at the stop.
    assert pos["qty"] * (pos["entry_price"] - pos["stop_loss"]) <= 10_000 * 0.01 + 1e-6
    trade_event = svc.db.one("select * from events where kind = 'trade'")
    assert json.loads(trade_event["data"])["side"] == "buy"
    assert svc.db.one("select * from symbol_state where asset = 'ETH'")["p"] > 0


async def test_llm_veto_blocks_the_trade(svc, clock, market, llm):
    uid = setup_user(svc, clock, market)
    bullish_news(svc, clock)
    add_decision_model(svc)
    llm.responder = lambda call: gemini_text({"decisions": [{"id": "ETH-buy", "approve": False, "reason": "Priced in."}]})
    await svc.engine.evaluate(uid)
    assert svc.db.scalar("select status from decisions") == "vetoed"
    assert svc.db.scalar("select count(*) from positions") == 0


async def test_vetoed_buy_is_not_asked_again_until_new_news(svc, clock, market, llm):
    uid = setup_user(svc, clock, market)
    bullish_news(svc, clock)
    add_decision_model(svc)
    llm.responder = lambda call: gemini_text({"decisions": [{"id": "ETH-buy", "approve": False, "reason": "Priced in."}]})
    await svc.engine.evaluate(uid)
    calls = len(llm.calls)

    clock.advance(2 * MINUTE)  # a news-triggered run with nothing new about ETH
    await svc.engine.evaluate(uid)
    assert len(llm.calls) == calls
    assert svc.db.scalar("select count(*) from decisions") == 1

    clock.advance(2 * MINUTE)
    nid = svc.db.insert(
        "insert into news_items(source_name, title, title_hash, published_at, fetched_at, analysis_status, relevant, "
        "novelty, llm_summary) values ('t', 'More ETH news', 'h2', ?, ?, 'done', 1, 'new', 'Bullish.')",
        (clock.now_ms(), clock.now_ms()),
    )
    svc.db.insert(
        "insert into news_signals(news_id, asset, direction, impact, confidence, published_at) values (?, 'ETH', 1, 3, 0.8, ?)",
        (nid, clock.now_ms()),
    )
    await svc.engine.evaluate(uid)
    assert len(llm.calls) == calls + 1
    assert svc.db.scalar("select count(*) from decisions") == 2


async def test_without_llm_entries_wait_and_the_user_is_told(svc, clock, market):
    uid = setup_user(svc, clock, market)
    bullish_news(svc, clock)
    await svc.engine.evaluate(uid)
    assert svc.db.scalar("select status from decisions") == "skipped"
    assert svc.db.scalar("select count(*) from positions") == 0
    assert svc.db.scalar("select kind from events") == "llm_unavailable"
    assert svc.db.scalar("select llm_unavailable_until from user_settings") > clock.now_ms()


async def test_entries_without_llm_when_allowed(svc, clock, market):
    uid = setup_user(svc, clock, market, allow_without_llm=True)
    bullish_news(svc, clock)
    await svc.engine.evaluate(uid)
    assert svc.db.scalar("select status from decisions") == "executed"


async def test_no_news_no_trade(svc, clock, market):
    uid = setup_user(svc, clock, market, allow_without_llm=True)
    await svc.engine.evaluate(uid)
    assert svc.db.scalar("select count(*) from decisions") == 0
    assert svc.db.scalar("select next_run_at from user_settings") == clock.now_ms() + HOUR


async def test_drawdown_stops_the_agent(svc, clock, market):
    uid = setup_user(svc, clock, market)
    await svc.portfolios.ensure(uid, "binance")
    svc.db.execute("update portfolios set cash = 7000, peak_equity = 10000")
    await svc.engine.evaluate(uid)
    row = svc.db.one("select agent_enabled, stop_reason from user_settings")
    assert (row["agent_enabled"], row["stop_reason"]) == (0, "drawdown")


async def test_monitor_takes_profit_and_records_the_outcome(svc, clock, market):
    uid = setup_user(svc, clock, market, allow_without_llm=True)
    bullish_news(svc, clock)
    await svc.engine.evaluate(uid)
    pos = svc.db.one("select * from positions")
    market.set_price("binance", "ETH/USDT", pos["take_profit"] * 1.001)
    clock.advance(20_000)
    assert await svc.monitor.check() == 1
    closed = svc.db.one("select * from positions")
    assert closed["status"] == "closed" and closed["exit_reason"] == "take_profit" and closed["pnl"] > 0
    assert svc.db.one("select outcome from decisions")["outcome"] == "take_profit"
    cash = svc.db.scalar("select cash from portfolios")
    assert cash == pytest.approx(10_000 + closed["pnl"])


async def test_monitor_catches_up_after_downtime(svc, clock, market):
    uid = setup_user(svc, clock, market, allow_without_llm=True)
    bullish_news(svc, clock)
    await svc.engine.evaluate(uid)
    pos = svc.db.one("select * from positions")
    start = clock.now_ms()
    clock.advance(30 * MINUTE)
    sl = pos["stop_loss"]
    market.since_candles[("binance", "ETH/USDT")] = [
        (start + 60_000, pos["entry_price"], pos["entry_price"] * 1.001, sl * 0.999, sl, 1.0),
    ]
    assert await svc.monitor.check() == 1
    closed = svc.db.one("select * from positions")
    assert closed["exit_reason"] == "stop_loss" and closed["exit_price"] == pytest.approx(sl)
