"""Wiring of all server parts (manual DI, like AppContainer in the Android app)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import httpx

from tradecortex.agent.engine import AgentEngine
from tradecortex.agent.monitor import PositionMonitor
from tradecortex.agent.portfolio import PaperBroker, Portfolios
from tradecortex.agent.scheduler import Scheduler
from tradecortex.auth import AuthService, GoogleIdentity, google_verifier
from tradecortex.clock import Clock
from tradecortex.config import Settings
from tradecortex.db import Database
from tradecortex.exchanges.market import CcxtMarketData, MarketData
from tradecortex.keybox import KeyBox
from tradecortex.llm.analysis import NewsAnalyzer
from tradecortex.llm.chain import ModelChain
from tradecortex.news.ingest import NewsIngestor


@dataclass
class Services:
    settings: Settings
    db: Database
    clock: Clock
    keybox: KeyBox
    http: httpx.AsyncClient
    market: MarketData
    chain: ModelChain
    portfolios: Portfolios
    broker: PaperBroker
    monitor: PositionMonitor
    engine: AgentEngine
    ingestor: NewsIngestor
    analyzer: NewsAnalyzer
    scheduler: Scheduler
    auth: AuthService

    async def close(self) -> None:
        await self.scheduler.stop()
        close = getattr(self.market, "close", None)
        if close:
            await close()
        await self.http.aclose()


def build_services(
    settings: Settings,
    *,
    clock: Clock | None = None,
    market: MarketData | None = None,
    http: httpx.AsyncClient | None = None,
    verify: Callable[[str], GoogleIdentity] | None = None,
) -> Services:
    clock = clock or Clock()
    db = Database(settings.db_path)
    db.migrate()
    keybox = KeyBox(settings.secret_key)
    http = http or httpx.AsyncClient()
    market = market or CcxtMarketData(clock)
    chain = ModelChain(db, keybox, http, clock)
    portfolios = Portfolios(db, market, clock)
    broker = PaperBroker(db, market, clock)
    monitor = PositionMonitor(db, market, broker, clock)
    engine = AgentEngine(db, market, chain, portfolios, broker, clock)
    ingestor = NewsIngestor(db, http, clock, settings.user_agent)
    analyzer = NewsAnalyzer(db, chain, clock)
    scheduler = Scheduler(db, clock, ingestor, analyzer, monitor, engine, portfolios)
    auth = AuthService(db, clock, settings, verify or google_verifier(settings.google_client_ids))
    return Services(
        settings, db, clock, keybox, http, market, chain, portfolios, broker, monitor, engine, ingestor, analyzer,
        scheduler, auth,
    )
