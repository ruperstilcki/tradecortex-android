import json

import httpx

from tests.fakes import gemini_text
from tradecortex.agent.settings import ensure_settings, update_settings
from tradecortex.clock import HOUR, MINUTE
from tradecortex.news import dedup
from tradecortex.news.ingest import NewsIngestor
from tradecortex.news.sources import RawItem, parse_binance, parse_fear_greed, parse_rss

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title><![CDATA[Bitcoin ETF sees record <b>inflows</b>]]></title><link>https://x/1</link>
<pubDate>Sun, 06 Dec 2026 19:30:00 +0000</pubDate><description>Big &amp; bold</description></item>
<item><title>No date item</title></item>
</channel></rss>"""


def test_parse_rss():
    items = parse_rss(RSS)
    assert items[0].title == "Bitcoin ETF sees record inflows"
    assert items[0].summary == "Big & bold"
    assert items[0].published_at == 1796585400000
    assert items[1].published_at is None


def test_parse_binance_and_fear_greed():
    data = {"data": {"catalogs": [{"articles": [{"title": "Binance Will List Foo (FOO)", "code": "abc", "releaseDate": 5}]}]}}
    item = parse_binance(data)[0]
    assert item.url.endswith("/abc") and item.published_at == 5
    fg = parse_fear_greed({"data": [{"value": "8", "value_classification": "Extreme Fear"}]})
    assert (fg.value, fg.label) == (8.0, "Extreme Fear")


def test_duplicate_detection():
    a = "SEC approves spot Solana ETF from major issuers"
    b = "SEC approves spot Solana ETFs from major issuers, report says"
    assert dedup.title_hash("Hello, World!") == dedup.title_hash("hello world")
    assert dedup.find_duplicate(b, [(1, a), (2, "Ethereum gas fees fall")]) == 1
    assert dedup.find_duplicate("Totally different headline here", [(1, a)]) is None


def test_store_marks_duplicates_and_old_items(svc, clock):
    now = clock.now_ms()
    stored = svc.ingestor.store(None, "test", [
        RawItem("SEC approves spot Solana ETF from major issuers", None, "", now),
        RawItem("SEC approves spot Solana ETF from major issuers", None, "", now),  # identical: ignored
        RawItem("SEC approves spot Solana ETFs from major issuers, report says", None, "", now),
        RawItem("Old news about something else entirely", None, "", now - 20 * HOUR),
    ])
    assert stored == 3
    rows = {r["title"]: r for r in svc.db.all("select * from news_items")}
    original = rows["SEC approves spot Solana ETF from major issuers"]
    assert original["analysis_status"] == "pending" and original["duplicates"] == 1
    assert rows["SEC approves spot Solana ETFs from major issuers, report says"]["duplicate_of"] == original["id"]
    assert rows["Old news about something else entirely"]["analysis_status"] == "skipped"


async def test_analysis_stores_signals_and_reports_moved_assets(svc, llm, clock):
    svc.db.insert(
        "insert into llm_models(provider, model, api_key_enc, key_hint, role, created_at) values "
        "('gemini', 'flash', ?, '…', 'analysis', 0)",
        (svc.keybox.encrypt("secret-key-123"),),
    )
    now = clock.now_ms()
    svc.ingestor.store(None, "test", [RawItem("Binance will list Solana staking product", None, "", now)])
    news_id = svc.db.scalar("select id from news_items")

    def respond(call):
        prompt = json.loads(call["body"]["contents"][0]["parts"][0]["text"])
        assert prompt["items"][0]["id"] == news_id
        assert "SOL" in call["body"]["systemInstruction"]["parts"][0]["text"]
        return gemini_text({"items": [{"id": news_id, "relevant": True, "category": "listing", "novelty": "new",
                                        "horizon": "hours", "summary": "Listing.",
                                        "signals": [{"asset": "SOL", "direction": "bullish", "impact": 2, "confidence": 0.5},
                                                    {"asset": "BTC", "direction": "neutral", "impact": 1, "confidence": 0.5}]}]})

    llm.responder = respond
    analysed, strong = await svc.analyzer.run_once()
    assert (analysed, strong) == (1, {"SOL"})
    signal = svc.db.one("select * from news_signals where asset = 'SOL'")
    assert (signal["asset"], signal["direction"], signal["impact"]) == ("SOL", 1, 2)
    assert svc.db.scalar("select analysis_status from news_items") == "done"


async def test_analysis_waits_without_models(svc, clock):
    svc.ingestor.store(None, "test", [RawItem("Some crypto headline", None, "", clock.now_ms())])
    assert await svc.analyzer.run_once() == (0, set())
    assert svc.db.scalar("select analysis_status from news_items") == "pending"


def _rss_only(svc):
    svc.db.execute("update news_sources set enabled = 0")
    return svc.db.insert(
        "insert into news_sources(kind, name, url, interval_s, created_at) values ('rss', 'T', 'https://t/rss', 60, 0)"
    )


async def test_sources_are_polled_every_minute_with_conditional_requests(svc, clock):
    sid = _rss_only(svc)
    seen = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("if-none-match"))
        if request.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, content=RSS.replace(b"Sun, 06 Dec 2026 19:30:00", b"Wed, 09 Dec 2026 19:30:00"),
                              headers={"ETag": '"v1"'})

    ingestor = NewsIngestor(svc.db, httpx.AsyncClient(transport=httpx.MockTransport(handle)), clock, "test")
    assert await ingestor.run_due() == 2
    assert await ingestor.run_due() == 0  # not due yet
    clock.advance(MINUTE)
    assert await ingestor.run_due() == 0  # 304: nothing new, nothing parsed
    assert seen == [None, '"v1"']
    row = svc.db.one("select * from news_sources where id = ?", (sid,))
    assert row["last_error"] is None and row["next_fetch_at"] == clock.now_ms() + MINUTE


async def test_failing_source_backs_off(svc, clock):
    sid = _rss_only(svc)
    ingestor = NewsIngestor(
        svc.db, httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(429))), clock, "test"
    )
    delays = []
    for _ in range(7):
        await ingestor.run_due()
        row = svc.db.one("select * from news_sources where id = ?", (sid,))
        delays.append((row["next_fetch_at"] - clock.now_ms()) // MINUTE)
        clock.t = row["next_fetch_at"]
    assert delays == [2, 4, 8, 16, 30, 30, 30]
    assert row["last_error"] == "HTTP 429" and row["fail_count"] == 7


async def test_news_about_a_followed_coin_runs_the_agent_now(svc, clock):
    now = clock.now_ms()
    uid = svc.db.insert(
        "insert into users(google_sub, email, status, terms_version, created_at, last_seen_at) "
        "values ('s', 'u@example.com', 'approved', 1, ?, ?)",
        (now, now),
    )
    ensure_settings(svc.db, uid, now)
    update_settings(svc.db, uid, now, agent_enabled=1, symbols=json.dumps(["ETH"]), next_run_at=now + HOUR)
    next_run = lambda: svc.db.scalar("select next_run_at from user_settings where user_id = ?", (uid,))  # noqa: E731

    svc.scheduler.trigger({"SOL"})
    assert next_run() == now + HOUR  # not a coin the user follows
    svc.scheduler.trigger({"ETH"})
    assert next_run() == now
    update_settings(svc.db, uid, now, next_run_at=now + HOUR)
    clock.advance(30_000)
    svc.scheduler.trigger({"MARKET"})
    assert next_run() == now + HOUR  # at most once a minute
    clock.advance(30_000)
    svc.scheduler.trigger({"MARKET"})
    assert next_run() == clock.now_ms()
