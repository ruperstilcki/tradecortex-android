-- TradeCortex schema v1 (SPEC §10). Times are epoch milliseconds (UTC).

create table users (
  id integer primary key,
  google_sub text not null unique,
  email text not null,
  name text not null default '',
  role text not null default 'user' check (role in ('user', 'admin')),
  status text not null default 'pending' check (status in ('pending', 'approved', 'blocked')),
  terms_version integer not null default 0,
  use_system_llm integer not null default 1,
  llm_daily_limit integer,
  created_at integer not null,
  last_seen_at integer not null
);

create table sessions (
  token_hash text primary key,
  user_id integer not null references users(id) on delete cascade,
  created_at integer not null,
  expires_at integer not null
);
create index sessions_user on sessions(user_id);

create table user_settings (
  user_id integer primary key references users(id) on delete cascade,
  exchange_id text not null,
  plan text not null,
  risk_profile text not null,
  risk_per_trade real not null,
  max_position real not null,
  max_open_positions integer not null,
  min_edge real not null,
  daily_loss_limit real not null,
  max_drawdown real not null,
  max_exposure real not null,
  symbols text not null,
  language text not null default 'en',
  bnb_discount integer not null default 0,
  trailing_stop integer not null default 1,
  entry_requires_news integer not null default 1,
  allow_entries_without_llm integer not null default 0,
  agent_enabled integer not null default 0,
  stop_reason text,
  paused_until integer not null default 0,
  llm_unavailable_until integer not null default 0,
  next_run_at integer not null default 0,
  last_run_at integer,
  last_triggered_at integer not null default 0,
  updated_at integer not null
);

create table portfolios (
  id integer primary key,
  user_id integer not null references users(id) on delete cascade,
  exchange_id text not null,
  quote text not null,
  starting_capital real not null,
  cash real not null,
  active integer not null default 1,
  peak_equity real not null,
  day_start_equity real not null,
  day_start_date text not null,
  btc_start_price real,
  created_at integer not null
);
create unique index portfolios_user_exchange on portfolios(user_id, exchange_id);

create table positions (
  id integer primary key,
  portfolio_id integer not null references portfolios(id) on delete cascade,
  symbol text not null,
  asset text not null,
  qty real not null,
  entry_price real not null,
  cost real not null,
  entry_fee real not null,
  stop_loss real not null,
  take_profit real not null,
  sl_distance real not null,
  highest_price real not null,
  plan text not null,
  time_stop_at integer not null,
  decision_id integer,
  opened_at integer not null,
  last_checked_at integer not null,
  status text not null default 'open' check (status in ('open', 'closed')),
  closed_at integer,
  exit_price real,
  exit_reason text,
  pnl real
);
create index positions_status on positions(status, portfolio_id);

create table trades (
  id integer primary key,
  portfolio_id integer not null references portfolios(id) on delete cascade,
  user_id integer not null references users(id) on delete cascade,
  position_id integer,
  symbol text not null,
  side text not null check (side in ('buy', 'sell')),
  qty real not null,
  price real not null,
  notional real not null,
  fee real not null,
  reason text not null,
  pnl real,
  created_at integer not null
);
create index trades_user on trades(user_id, id);

create table decisions (
  id integer primary key,
  user_id integer not null references users(id) on delete cascade,
  portfolio_id integer,
  symbol text not null,
  action text not null check (action in ('buy', 'sell')),
  status text not null,
  status_detail text,
  p real,
  p_breakeven real,
  ev real,
  sl_pct real,
  tp_pct real,
  notional real,
  features text,
  news_ids text,
  llm_model text,
  llm_reason text,
  outcome text,
  outcome_pnl real,
  created_at integer not null
);
create index decisions_user on decisions(user_id, id);

create table symbol_state (
  user_id integer not null references users(id) on delete cascade,
  asset text not null,
  symbol text not null,
  price real,
  p real,
  p_breakeven real,
  ev real,
  news real,
  features text,
  updated_at integer not null,
  primary key (user_id, asset)
);

create table equity_snapshots (
  id integer primary key,
  portfolio_id integer not null references portfolios(id) on delete cascade,
  ts integer not null,
  equity real not null,
  benchmark real
);
create index equity_snapshots_portfolio on equity_snapshots(portfolio_id, ts);

create table events (
  id integer primary key,
  user_id integer not null references users(id) on delete cascade,
  kind text not null,
  data text not null default '{}',
  created_at integer not null
);
create index events_user on events(user_id, id);

create table llm_models (
  id integer primary key,
  owner_user_id integer references users(id) on delete cascade,
  provider text not null check (provider in ('gemini', 'openai')),
  base_url text,
  model text not null,
  label text not null default '',
  api_key_enc text not null,
  key_hint text not null,
  role text not null default 'decision' check (role in ('analysis', 'decision', 'both')),
  priority integer not null default 0,
  enabled integer not null default 1,
  cooldown_until integer not null default 0,
  exhausted_until integer not null default 0,
  exhausted_reason text,
  invalid_reason text,
  last_error text,
  last_used_at integer,
  created_at integer not null
);
create index llm_models_owner on llm_models(owner_user_id, priority);

create table llm_usage (
  day text not null,
  model_id integer not null,
  user_id integer not null default 0,
  role text not null,
  is_system integer not null,
  calls integer not null default 0,
  errors integer not null default 0,
  input_tokens integer not null default 0,
  output_tokens integer not null default 0,
  primary key (day, model_id, user_id, role)
);

create table news_sources (
  id integer primary key,
  kind text not null check (kind in ('rss', 'binance_announcements', 'fear_greed')),
  name text not null,
  url text not null,
  enabled integer not null default 1,
  interval_s integer not null,
  last_fetched_at integer,
  last_error text,
  created_at integer not null
);

create table news_items (
  id integer primary key,
  source_id integer references news_sources(id) on delete set null,
  source_name text not null,
  url text,
  title text not null,
  summary text not null default '',
  title_hash text not null,
  published_at integer not null,
  fetched_at integer not null,
  duplicate_of integer references news_items(id) on delete set null,
  duplicates integer not null default 0,
  analysis_status text not null default 'pending'
    check (analysis_status in ('pending', 'done', 'skipped', 'failed')),
  analysis_attempts integer not null default 0,
  relevant integer,
  category text,
  novelty text,
  horizon text,
  llm_summary text,
  llm_model text,
  analyzed_at integer
);
create unique index news_items_hash on news_items(title_hash);
create index news_items_published on news_items(published_at);
create index news_items_status on news_items(analysis_status, published_at);

create table news_signals (
  id integer primary key,
  news_id integer not null references news_items(id) on delete cascade,
  asset text not null,
  direction integer not null check (direction in (-1, 0, 1)),
  impact integer not null check (impact between 1 and 5),
  confidence real not null check (confidence between 0 and 1),
  published_at integer not null
);
create index news_signals_asset on news_signals(asset, published_at);

create table market_values (
  key text primary key,
  value real not null,
  label text,
  updated_at integer not null
);

create table exchange_profiles (
  id text primary key,
  name text not null,
  maker_fee real not null,
  taker_fee real not null,
  discount_name text,
  discount_rate real not null default 0,
  quote text not null,
  enabled integer not null default 1,
  updated_at integer not null
);

create table app_config (
  key text primary key,
  value text not null
);

-- Seeds -------------------------------------------------------------------------------------

insert into exchange_profiles (id, name, maker_fee, taker_fee, discount_name, discount_rate, quote, updated_at) values
  ('binance', 'Binance', 0.001, 0.001, 'BNB', 0.25, 'USDT', 0),
  ('okx', 'OKX', 0.0008, 0.001, null, 0, 'USDT', 0),
  ('bybit', 'Bybit', 0.001, 0.001, null, 0, 'USDT', 0),
  ('kraken', 'Kraken Pro', 0.0025, 0.004, null, 0, 'USD', 0);

insert into news_sources (kind, name, url, interval_s, created_at) values
  ('rss', 'CoinDesk', 'https://www.coindesk.com/arc/outboundfeeds/rss/', 300, 0),
  ('rss', 'Cointelegraph', 'https://cointelegraph.com/rss', 300, 0),
  ('rss', 'Decrypt', 'https://decrypt.co/feed', 300, 0),
  ('rss', 'The Block', 'https://www.theblock.co/rss.xml', 300, 0),
  ('rss', 'Bitcoin Magazine', 'https://bitcoinmagazine.com/.rss/full/', 300, 0),
  ('rss', 'CryptoSlate', 'https://cryptoslate.com/feed/', 300, 0),
  ('rss', 'Kraken Blog', 'https://blog.kraken.com/feed', 900, 0),
  ('binance_announcements', 'Binance: new listings',
   'https://www.binance.com/bapi/composite/v1/public/cms/article/list/query?type=1&catalogId=48&pageNo=1&pageSize=20', 120, 0),
  ('fear_greed', 'Fear & Greed Index', 'https://api.alternative.me/fng/?limit=1', 3600, 0);

insert into app_config (key, value) values
  ('auto_approve', 'false'),
  ('system_decisions_per_user_day', '48'),
  ('asset_universe', '["BTC","ETH","SOL","BNB","XRP","ADA","DOGE","TRX","AVAX","LINK","DOT","LTC","BCH","SUI","NEAR","APT","ARB","OP","UNI","ATOM","XLM","TON","HBAR","AAVE"]'),
  ('default_symbols', '["BTC","ETH","SOL","BNB","XRP"]'),
  ('default_starting_capital', '10000'),
  ('terms_version', '1'),
  ('min_app_version', '1');
