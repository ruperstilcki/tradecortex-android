"""Polls the enabled news sources when they are due and stores new items (SPEC §9)."""

from __future__ import annotations

import asyncio
import logging

import httpx

from tradecortex.clock import DAY, HOUR, MINUTE, Clock
from tradecortex.db import Database
from tradecortex.news import dedup
from tradecortex.news.sources import Fetched, MarketValue, RawItem, SourceError, fetch

log = logging.getLogger(__name__)

MAX_AGE_FOR_ANALYSIS = 12 * HOUR
MAX_BACKOFF = 30 * MINUTE


class NewsIngestor:
    def __init__(self, db: Database, http: httpx.AsyncClient, clock: Clock, user_agent: str) -> None:
        self.db = db
        self.http = http
        self.clock = clock
        self.user_agent = user_agent

    async def run_due(self) -> int:
        """Fetch every due source at once; returns how many new items were stored."""
        now = self.clock.now_ms()
        due = self.db.all(
            "select * from news_sources where enabled = 1 and (next_fetch_at is null or next_fetch_at <= ?)", (now,)
        )
        outcomes = await asyncio.gather(*(self._fetch(source) for source in due))
        stored = 0
        for source, outcome in zip(due, outcomes, strict=True):
            interval = source["interval_s"] * 1000
            if isinstance(outcome, Exception):
                fails = source["fail_count"] + 1
                delay = min(interval * 2 ** min(fails, 6), max(MAX_BACKOFF, interval))
                retry_after = getattr(outcome, "retry_after_s", None)
                if retry_after:
                    delay = max(delay, int(retry_after * 1000))
                if fails == 1 or source["last_error"] != str(outcome)[:300]:
                    log.info("source %s failed: %s", source["name"], outcome)
                self.db.execute(
                    "update news_sources set last_fetched_at = ?, last_error = ?, fail_count = ?, next_fetch_at = ? "
                    "where id = ?",
                    (now, str(outcome)[:300], fails, now + delay, source["id"]),
                )
                continue
            if isinstance(outcome.data, MarketValue):
                self.db.execute(
                    "insert into market_values(key, value, label, updated_at) values (?, ?, ?, ?) "
                    "on conflict(key) do update set value = excluded.value, label = excluded.label, "
                    "updated_at = excluded.updated_at",
                    (outcome.data.key, outcome.data.value, outcome.data.label, now),
                )
            elif outcome.data is not None:
                stored += self.store(source["id"], source["name"], outcome.data)
            self.db.execute(
                "update news_sources set last_fetched_at = ?, last_error = null, fail_count = 0, next_fetch_at = ?, "
                "etag = ?, last_modified = ? where id = ?",
                (now, now + interval, outcome.etag, outcome.last_modified, source["id"]),
            )
        return stored

    async def _fetch(self, source) -> Fetched | SourceError | ValueError:
        try:
            return await fetch(
                self.http, source["kind"], source["url"], self.user_agent, source["etag"], source["last_modified"]
            )
        except (SourceError, ValueError) as e:
            return e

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
