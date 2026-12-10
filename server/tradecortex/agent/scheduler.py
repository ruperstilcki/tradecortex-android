"""Background loops: news, analysis, monitor, agent runs, snapshots (SPEC §8.1, §9)."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable

from tradecortex.agent.engine import AgentEngine
from tradecortex.agent.monitor import PositionMonitor
from tradecortex.agent.portfolio import Portfolios
from tradecortex.clock import MINUTE, Clock
from tradecortex.db import Database
from tradecortex.llm.analysis import NewsAnalyzer
from tradecortex.news.ingest import NewsIngestor

log = logging.getLogger(__name__)

TRIGGER_COOLDOWN = 1 * MINUTE


class Scheduler:
    def __init__(
        self,
        db: Database,
        clock: Clock,
        ingestor: NewsIngestor,
        analyzer: NewsAnalyzer,
        monitor: PositionMonitor,
        engine: AgentEngine,
        portfolios: Portfolios,
    ) -> None:
        self.db = db
        self.clock = clock
        self.ingestor = ingestor
        self.analyzer = analyzer
        self.monitor = monitor
        self.engine = engine
        self.portfolios = portfolios
        self._tasks: list[asyncio.Task] = []
        # set to run a loop now instead of after its pause: new news → analysis → agent
        self._wake = {"analysis": asyncio.Event(), "agent": asyncio.Event()}

    def start(self) -> None:
        self._tasks = [
            asyncio.create_task(self._loop("news", self.news_tick, 60)),
            asyncio.create_task(self._loop("analysis", self.analysis_tick, 60)),
            asyncio.create_task(self._loop("monitor", self.monitor.check, 20)),
            asyncio.create_task(self._loop("agent", self.agent_tick, 30)),
            asyncio.create_task(self._loop("snapshots", self.snapshot_tick, 3600)),
        ]

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks = []

    async def _loop(self, name: str, tick: Callable[[], Awaitable[object]], every_s: float) -> None:
        while True:
            try:
                await tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - a loop must survive any single failure
                log.exception("%s loop failed", name)
            wake = self._wake.get(name)
            if wake is None:
                await asyncio.sleep(every_s)
                continue
            try:
                await asyncio.wait_for(wake.wait(), every_s)
            except TimeoutError:
                pass
            wake.clear()

    # -- ticks ---------------------------------------------------------------------------------------

    async def news_tick(self) -> None:
        stored = await self.ingestor.run_due()
        if stored:
            log.info("stored %d news items", stored)
            self._wake["analysis"].set()

    async def analysis_tick(self) -> None:
        for _ in range(5):  # catch up after a burst: a few batches per minute at most
            analysed, moved = await self.analyzer.run_once()
            if moved:
                self.trigger(moved)
            if not analysed:
                return

    def trigger(self, assets: set[str]) -> None:
        """New bullish or bearish news: evaluate users following these coins now (at most once a minute per user)."""
        now = self.clock.now_ms()
        rows = self.db.all(
            "select s.user_id, s.symbols, s.last_triggered_at from user_settings s join users u on u.id = s.user_id "
            "where s.agent_enabled = 1 and u.status = 'approved'"
        )
        for r in rows:
            follows = set(json.loads(r["symbols"]))
            if ("MARKET" in assets or follows & assets) and now - r["last_triggered_at"] >= TRIGGER_COOLDOWN:
                self.db.execute(
                    "update user_settings set next_run_at = ?, last_triggered_at = ? where user_id = ?",
                    (now, now, r["user_id"]),
                )
                self._wake["agent"].set()

    async def agent_tick(self) -> None:
        now = self.clock.now_ms()
        due = self.db.all(
            "select s.user_id from user_settings s join users u on u.id = s.user_id "
            "where s.agent_enabled = 1 and u.status = 'approved' and s.next_run_at <= ? order by s.next_run_at",
            (now,),
        )
        for r in due:
            try:
                await self.engine.evaluate(r["user_id"])
            except Exception:  # noqa: BLE001 - one user's failure must not stop the others
                log.exception("evaluation for user %s failed", r["user_id"])

    async def snapshot_tick(self) -> None:
        for p in self.db.all(
            "select p.* from portfolios p join users u on u.id = p.user_id where p.active = 1 and u.status = 'approved'"
        ):
            val = await self.portfolios.valuation(p)
            self.portfolios.roll(p, val.equity)
            self.portfolios.snapshot(val)
