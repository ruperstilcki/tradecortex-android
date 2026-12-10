-- News every minute: conditional requests (ETag / Last-Modified) and backoff for failing sources.
alter table news_sources add column etag text;
alter table news_sources add column last_modified text;
alter table news_sources add column fail_count integer not null default 0;
alter table news_sources add column next_fetch_at integer;

update news_sources set interval_s = 60 where kind in ('rss', 'binance_announcements') and interval_s > 60;
