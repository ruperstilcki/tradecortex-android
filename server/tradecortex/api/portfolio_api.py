"""Portfolio, history, trades, decisions, assessments, news and events (SPEC §11)."""

from __future__ import annotations

import json

from fastapi import APIRouter
from pydantic import Field

from tradecortex.agent.settings import load_settings
from tradecortex.api.account import exchange_json
from tradecortex.api.agent_api import agent_status
from tradecortex.api.common import Approved, ApiError, CamelModel, Svc, page
from tradecortex.clock import DAY
from tradecortex.exchanges.profiles import load_profiles

router = APIRouter(prefix="/v1")


async def _portfolio(svc, user_id: int):
    s = load_settings(svc.db, user_id)
    return await svc.portfolios.ensure(user_id, s.exchange_id), s


@router.get("/portfolio")
async def portfolio(svc: Svc, user: Approved):
    p, s = await _portfolio(svc, user["id"])
    val = await svc.portfolios.valuation(p)
    start = p["starting_capital"]
    return {
        "id": p["id"],
        "exchangeId": p["exchange_id"],
        "quote": p["quote"],
        "startingCapital": start,
        "cash": val.cash,
        "exposure": val.exposure,
        "equity": val.equity,
        "pnl": val.equity - start,
        "pnlPct": (val.equity - start) / start if start else 0,
        "benchmark": val.benchmark,
        "benchmarkPnlPct": (val.benchmark - start) / start if val.benchmark and start else None,
        "createdAt": p["created_at"],
        "agentStatus": agent_status(s, svc.clock.now_ms()),
        "positions": [
            {
                "id": v.row["id"],
                "asset": v.row["asset"],
                "symbol": v.row["symbol"],
                "qty": v.row["qty"],
                "entryPrice": v.row["entry_price"],
                "price": v.price,
                "value": v.value,
                "cost": v.row["cost"],
                "pnl": v.pnl,
                "pnlPct": v.pnl_pct,
                "stopLoss": v.row["stop_loss"],
                "takeProfit": v.row["take_profit"],
                "plan": v.row["plan"],
                "openedAt": v.row["opened_at"],
                "timeStopAt": v.row["time_stop_at"],
                "stale": v.stale,
            }
            for v in val.positions
        ],
    }


@router.get("/portfolio/history")
async def history(svc: Svc, user: Approved, days: int = 30):
    p, _ = await _portfolio(svc, user["id"])
    since = svc.clock.now_ms() - max(1, min(days, 365)) * DAY
    rows = svc.db.all(
        "select ts, equity, benchmark from equity_snapshots where portfolio_id = ? and ts >= ? order by ts",
        (p["id"], since),
    )
    step = max(1, len(rows) // 500)
    points = [{"ts": r["ts"], "equity": r["equity"], "benchmark": r["benchmark"]} for r in rows[::step]]
    return {"startingCapital": p["starting_capital"], "points": points}


class ResetIn(CamelModel):
    starting_capital: float = Field(ge=100, le=10_000_000)


@router.post("/portfolio/reset")
async def reset(body: ResetIn, svc: Svc, user: Approved):
    p, _ = await _portfolio(svc, user["id"])
    await svc.portfolios.reset(p["id"], body.starting_capital)
    return await portfolio(svc, user)


@router.get("/trades")
async def trades(svc: Svc, user: Approved, before: int | None = None, limit: int = 50):
    p, _ = await _portfolio(svc, user["id"])
    b, n = page(before, limit)
    rows = svc.db.all(
        "select * from trades where portfolio_id = ? and id < ? order by id desc limit ?", (p["id"], b, n)
    )
    return {
        "items": [
            {
                "id": r["id"],
                "symbol": r["symbol"],
                "side": r["side"],
                "qty": r["qty"],
                "price": r["price"],
                "notional": r["notional"],
                "fee": r["fee"],
                "reason": r["reason"],
                "pnl": r["pnl"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]
    }


@router.get("/decisions")
async def decisions(svc: Svc, user: Approved, before: int | None = None, limit: int = 50):
    b, n = page(before, limit)
    rows = svc.db.all(
        "select * from decisions where user_id = ? and id < ? order by id desc limit ?", (user["id"], b, n)
    )
    return {
        "items": [
            {
                "id": r["id"],
                "symbol": r["symbol"],
                "action": r["action"],
                "status": r["status"],
                "statusDetail": r["status_detail"],
                "p": r["p"],
                "pBreakeven": r["p_breakeven"],
                "ev": r["ev"],
                "slPct": r["sl_pct"],
                "tpPct": r["tp_pct"],
                "notional": r["notional"],
                "features": json.loads(r["features"] or "{}"),
                "news": _news_titles(svc, json.loads(r["news_ids"] or "[]")),
                "llmModel": r["llm_model"],
                "llmReason": r["llm_reason"],
                "outcome": r["outcome"],
                "outcomePnl": r["outcome_pnl"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]
    }


def _news_titles(svc, ids: list[int]) -> list[dict]:
    out = []
    for nid in ids[:5]:
        n = svc.db.one("select id, title, url, source_name, published_at from news_items where id = ?", (nid,))
        if n:
            out.append(
                {"id": n["id"], "title": n["title"], "url": n["url"], "source": n["source_name"],
                 "publishedAt": n["published_at"]}
            )
    return out


@router.get("/assessments")
async def assessments(svc: Svc, user: Approved):
    s = load_settings(svc.db, user["id"])
    rows = svc.db.all("select * from symbol_state where user_id = ? order by asset", (user["id"],))
    order = {a: i for i, a in enumerate(s.symbols)}
    rows = sorted(rows, key=lambda r: order.get(r["asset"], 999))
    return {
        "items": [
            {
                "asset": r["asset"],
                "symbol": r["symbol"],
                "price": r["price"],
                "p": r["p"],
                "pBreakeven": r["p_breakeven"],
                "ev": r["ev"],
                "news": r["news"],
                "features": json.loads(r["features"] or "{}"),
                "updatedAt": r["updated_at"],
            }
            for r in rows
        ]
    }


@router.get("/news")
async def news(svc: Svc, user: Approved, before: int | None = None, limit: int = 30, all: bool = False):  # noqa: A002
    b, n = page(before, limit)
    where = "" if all else "and analysis_status = 'done' and relevant = 1"
    rows = svc.db.all(
        f"select * from news_items where id < ? and duplicate_of is null {where} order by id desc limit ?",  # noqa: S608
        (b, n),
    )
    signals: dict[int, list[dict]] = {}
    if rows:
        ids = [r["id"] for r in rows]
        for s in svc.db.all(
            f"select * from news_signals where news_id in ({','.join('?' * len(ids))})",  # noqa: S608
            ids,
        ):
            signals.setdefault(s["news_id"], []).append(
                {"asset": s["asset"], "direction": s["direction"], "impact": s["impact"], "confidence": s["confidence"]}
            )
    return {
        "items": [
            {
                "id": r["id"],
                "source": r["source_name"],
                "title": r["title"],
                "url": r["url"],
                "publishedAt": r["published_at"],
                "status": r["analysis_status"],
                "relevant": None if r["relevant"] is None else bool(r["relevant"]),
                "category": r["category"],
                "novelty": r["novelty"],
                "summary": r["llm_summary"],
                "duplicates": r["duplicates"],
                "signals": signals.get(r["id"], []),
            }
            for r in rows
        ],
        "fearGreed": _fear_greed(svc),
    }


def _fear_greed(svc) -> dict | None:
    r = svc.db.one("select value, label, updated_at from market_values where key = 'fear_greed'")
    return {"value": r["value"], "label": r["label"], "updatedAt": r["updated_at"]} if r else None


@router.get("/events")
async def events(svc: Svc, user: Approved, after: int = 0):
    latest = svc.db.scalar("select coalesce(max(id), 0) from events where user_id = ?", (user["id"],))
    if after <= 0:
        return {"items": [], "latestId": latest}  # first call: start from now, no flood of old events
    rows = svc.db.all(
        "select * from events where user_id = ? and id > ? order by id limit 50", (user["id"], after)
    )
    return {
        "items": [
            {"id": r["id"], "kind": r["kind"], "data": json.loads(r["data"]), "createdAt": r["created_at"]}
            for r in rows
        ],
        "latestId": latest,
    }


@router.get("/exchanges")
async def exchanges(svc: Svc, user: Approved):
    return {"items": [exchange_json(p) for p in load_profiles(svc.db).values() if p.enabled]}


def not_found() -> ApiError:
    return ApiError(404, "not_found", "not found")
