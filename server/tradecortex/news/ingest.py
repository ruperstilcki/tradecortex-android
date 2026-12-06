"""Polls the enabled news sources when they are due and stores new items (SPEC §9)."""

from __future__ import annotations

import logging

import httpx

from tradecortex.clock import DAY, HOUR, Clock
from tradecortex.db import Database
from tradecortex.news import dedup
from tradecortex.news.sources import MarketValue, RawItem, SourceError, fetch

log = logging.getLogger(__name__)

MAX_AGE_FOR_ANALYSIS = 12 * HOUR


class NewsIngestor:
    def __init__(self, db: Database, http: httpx.AsyncClient, clock: Clock, user_agent: str) -> None:
        self.db = db
        self.http = http
        self.clock = clock
        self.user_agent = user_agent

    async def run_due(self) -> int:
        """Fetch every due source; returns how many new items were stored."""
        now = self.clock.now_ms()
        due = self.db.all(
            "select * from news_sources where enabled = 1 and "
            "(last_fetched_at is null or last_fetched_at + interval_s * 1000 <= ?)",
            (now,),
        )
        stored = 0
        for source in due:
            try:
                result = await fetch(self.http, source["kind"], source["url"], self.user_agent)
            except (SourceError, ValueError) as e:
                log.info("source %s failed: %s", source["name"], e)
                self.db.execute(
                    "update news_sources set last_fetched_at = ?, last_error = ? where id = ?",
                    (now, str(e)[:300], source["id"]),
                )
                continue
            if isinstance(result, MarketValue):
                self.db.execute(
                    "insert into market_values(key, value, label, updated_at) values (?, ?, ?, ?) "
                    "on conflict(key) do update set value = excluded.value, label = excluded.label, "
                    "updated_at = excluded.updated_at",
                    (result.key, result.value, result.label, now),
                )
            else:
                stored += self.store(source["id"], source["name"], result)
            self.db.execute(
                "update news_sources set last_fetched_at = ?, last_error = null where id = ?", (now, source["id"])
            )
        return stored

    def store(self, source_id: int | None, source_name: str, items: list[RawItem]) -> int:
        now = self.clock.now_ms()
        recent = [
            (r["id"], r["title"])
            for r in self.db.all(
                "select id, title from news_items where published_at >= ? and duplicate_of is null", (now - DAY,)
            )
        ]
        stored = 0
        with self.db.transaction():
            for item in items:
                h = dedup.title_hash(item.title)
                existing = self.db.one("select id, duplicate_of from news_items where title_hash = ?", (h,))
                if existing:
                    continue  # the same title again (re-fetch, or another source with the identical title)
                published = min(item.published_at or now, now)
                duplicate_of = dedup.find_duplicate(item.title, recent)
                too_old = now - published > MAX_AGE_FOR_ANALYSIS
                status = "skipped" if duplicate_of or too_old else "pending"
                news_id = self.db.insert(
                    "insert into news_items(source_id, source_name, url, title, summary, title_hash, "
                    "published_at, fetched_at, duplicate_of, analysis_status) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (source_id, source_name, item.url, item.title, item.summary, h, published, now, duplicate_of, status),
                )
                if duplicate_of:
                    self.db.execute(
                        "update news_items set duplicates = duplicates + 1 where id = ?", (duplicate_of,)
                    )
                else:
                    recent.append((news_id, item.title))
                stored += 1
        return stored
