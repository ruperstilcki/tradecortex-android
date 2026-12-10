"""Fetching news sources: RSS, Binance announcements, Fear & Greed index (SPEC §9)."""

from __future__ import annotations

import calendar
import html
import re
from dataclasses import dataclass

import feedparser
import httpx

TIMEOUT = httpx.Timeout(20.0, connect=10.0)


@dataclass(frozen=True)
class RawItem:
    title: str
    url: str | None
    summary: str
    published_at: int | None  # ms; None when the feed gives no date


@dataclass(frozen=True)
class MarketValue:
    key: str
    value: float
    label: str | None


@dataclass(frozen=True)
class Fetched:
    data: list[RawItem] | MarketValue | None  # None: not modified since the last fetch (HTTP 304)
    etag: str | None = None
    last_modified: str | None = None


class SourceError(Exception):
    def __init__(self, message: str, retry_after_s: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_s = retry_after_s


async def fetch(
    http: httpx.AsyncClient,
    kind: str,
    url: str,
    user_agent: str,
    etag: str | None = None,
    last_modified: str | None = None,
) -> Fetched:
    """One request; with the validators of the previous answer the source can say "nothing new" (304)."""
    headers = {"User-Agent": user_agent}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified
    try:
        r = await http.get(url, headers=headers, timeout=TIMEOUT, follow_redirects=True)
    except httpx.HTTPError as e:
        raise SourceError(f"network: {e}") from e
    if r.status_code == 304:
        return Fetched(None, etag, last_modified)
    if r.status_code != 200:
        raise SourceError(f"HTTP {r.status_code}", _retry_after(r.headers.get("retry-after")))
    if kind == "rss":
        data: list[RawItem] | MarketValue = parse_rss(r.content)
    elif kind == "binance_announcements":
        data = parse_binance(r.json())
    elif kind == "fear_greed":
        data = parse_fear_greed(r.json())
    else:
        raise SourceError(f"unknown kind {kind}")
    return Fetched(data, r.headers.get("etag"), r.headers.get("last-modified"))


def _retry_after(value: str | None) -> float | None:
    """Retry-After in seconds; the HTTP-date form is ignored (the backoff covers it)."""
    try:
        return max(0.0, float(value)) if value else None
    except ValueError:
        return None


def parse_rss(content: bytes) -> list[RawItem]:
    feed = feedparser.parse(content)
    if feed.bozo and not feed.entries:
        raise SourceError(f"not a feed: {feed.bozo_exception}")
    items = []
    for e in feed.entries:
        title = clean_text(e.get("title", ""))
        if not title:
            continue
        parsed = e.get("published_parsed") or e.get("updated_parsed")
        published = calendar.timegm(parsed) * 1000 if parsed else None
        items.append(RawItem(title, e.get("link"), clean_text(e.get("summary", ""))[:1000], published))
    return items


def parse_binance(data: dict) -> list[RawItem]:
    catalogs = ((data or {}).get("data") or {}).get("catalogs") or []
    items = []
    for catalog in catalogs:
        for a in catalog.get("articles") or []:
            title = clean_text(str(a.get("title", "")))
            code = a.get("code")
            if not title:
                continue
            url = f"https://www.binance.com/en/support/announcement/detail/{code}" if code else None
            items.append(RawItem(title, url, "", int(a["releaseDate"]) if a.get("releaseDate") else None))
    return items


def parse_fear_greed(data: dict) -> MarketValue:
    try:
        entry = data["data"][0]
        return MarketValue("fear_greed", float(entry["value"]), entry.get("value_classification"))
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise SourceError(f"bad fear & greed answer: {e}") from e


_TAGS = re.compile(r"<[^>]+>")


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAGS.sub(" ", text or ""))).strip()
