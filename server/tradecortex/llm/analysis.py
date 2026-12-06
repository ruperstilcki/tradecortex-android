"""Shared news analysis: one LLM call per batch of new items, for all users (SPEC §6.1, §9)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from tradecortex.clock import Clock
from tradecortex.db import Database
from tradecortex.llm.chain import LlmUnavailable, ModelChain
from tradecortex.llm.prompts import analysis_request, parse_analysis

log = logging.getLogger(__name__)

BATCH_SIZE = 8
MAX_ATTEMPTS = 3
STRONG_IMPACT = 4
STRONG_CONFIDENCE = 0.6


class NewsAnalyzer:
    def __init__(self, db: Database, chain: ModelChain, clock: Clock) -> None:
        self.db = db
        self.chain = chain
        self.clock = clock

    def pending_count(self) -> int:
        return int(
            self.db.scalar(
                "select count(*) from news_items where analysis_status = 'pending' and duplicate_of is null"
            )
        )

    async def run_once(self) -> tuple[int, set[str]]:
        """Analyse one batch. Returns (items analysed, assets with a strong new signal)."""
        rows = self.db.all(
            "select * from news_items where analysis_status = 'pending' and duplicate_of is null "
            "order by published_at desc limit ?",
            (BATCH_SIZE,),
        )
        if not rows:
            return 0, set()
        universe = list(self.db.config("asset_universe", []))
        items = [
            {
                "id": r["id"],
                "source": r["source_name"],
                "published": datetime.fromtimestamp(r["published_at"] / 1000, UTC).isoformat(timespec="minutes"),
                "title": r["title"],
                "summary": r["summary"][:600],
            }
            for r in rows
        ]
        ids = {r["id"] for r in rows}
        try:
            result, model = await self.chain.complete(
                self.chain.system_models("analysis"),
                analysis_request(items, universe),
                lambda text: parse_analysis(text, ids, set(universe)),
                role="analysis",
            )
        except LlmUnavailable as e:
            log.info("news analysis waits: %s", e.reason)
            return 0, set()

        now = self.clock.now_ms()
        strong: set[str] = set()
        analysed = 0
        with self.db.transaction():
            for r in rows:
                item = result.get(r["id"])
                if item is None:
                    attempts = r["analysis_attempts"] + 1
                    self.db.execute(
                        "update news_items set analysis_attempts = ?, analysis_status = ? where id = ?",
                        (attempts, "failed" if attempts >= MAX_ATTEMPTS else "pending", r["id"]),
                    )
                    continue
                analysed += 1
                self.db.execute(
                    "update news_items set analysis_status = 'done', relevant = ?, category = ?, novelty = ?, "
                    "horizon = ?, llm_summary = ?, llm_model = ?, analyzed_at = ? where id = ?",
                    (
                        int(item.relevant),
                        item.category,
                        item.novelty,
                        item.horizon,
                        item.summary,
                        model.display,
                        now,
                        r["id"],
                    ),
                )
                for s in item.signals:
                    self.db.execute(
                        "insert into news_signals(news_id, asset, direction, impact, confidence, published_at) "
                        "values (?, ?, ?, ?, ?, ?)",
                        (r["id"], s.asset, s.direction, s.impact, s.confidence, r["published_at"]),
                    )
                    if s.direction and s.impact >= STRONG_IMPACT and s.confidence >= STRONG_CONFIDENCE:
                        strong.add(s.asset)
        return analysed, strong
