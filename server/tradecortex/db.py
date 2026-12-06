"""SQLite access: one connection, used only from the event loop thread (SPEC §4)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from importlib import resources
from typing import Any


class Database:
    def __init__(self, path: str) -> None:
        self.conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("pragma foreign_keys = on")
        self.conn.execute("pragma busy_timeout = 5000")
        if path != ":memory:":
            self.conn.execute("pragma journal_mode = wal")
            self.conn.execute("pragma synchronous = normal")
        self._depth = 0

    # -- migrations ---------------------------------------------------------------------------

    def migrate(self) -> None:
        self.conn.execute(
            "create table if not exists schema_migrations (name text primary key, applied_at text not null)"
        )
        done = {r["name"] for r in self.all("select name from schema_migrations")}
        files = sorted(
            f for f in resources.files("tradecortex.migrations").iterdir() if f.name.endswith(".sql")
        )
        for f in files:
            if f.name in done:
                continue
            with self.transaction():
                for statement in _split_sql(f.read_text(encoding="utf-8")):
                    self.conn.execute(statement)
                self.execute(
                    "insert into schema_migrations(name, applied_at) values (?, datetime('now'))", (f.name,)
                )

    # -- queries ------------------------------------------------------------------------------

    def execute(self, sql: str, params: Sequence[Any] | dict[str, Any] = ()) -> sqlite3.Cursor:
        return self.conn.execute(sql, params)

    def insert(self, sql: str, params: Sequence[Any] | dict[str, Any] = ()) -> int:
        cur = self.conn.execute(sql, params)
        return int(cur.lastrowid or 0)

    def one(self, sql: str, params: Sequence[Any] | dict[str, Any] = ()) -> sqlite3.Row | None:
        return self.conn.execute(sql, params).fetchone()

    def all(self, sql: str, params: Sequence[Any] | dict[str, Any] = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, params).fetchall()

    def scalar(self, sql: str, params: Sequence[Any] | dict[str, Any] = ()) -> Any:
        row = self.conn.execute(sql, params).fetchone()
        return None if row is None else row[0]

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Re-entrant: nested blocks join the outer transaction."""
        if self._depth == 0:
            self.conn.execute("begin immediate")
        self._depth += 1
        try:
            yield
        except BaseException:
            self._depth -= 1
            if self._depth == 0:
                self.conn.execute("rollback")
            raise
        else:
            self._depth -= 1
            if self._depth == 0:
                self.conn.execute("commit")

    # -- app_config -----------------------------------------------------------------------------

    def config(self, key: str, default: Any = None) -> Any:
        raw = self.scalar("select value from app_config where key = ?", (key,))
        return default if raw is None else json.loads(raw)

    def set_config(self, key: str, value: Any) -> None:
        self.execute(
            "insert into app_config(key, value) values (?, ?) "
            "on conflict(key) do update set value = excluded.value",
            (key, json.dumps(value)),
        )


def _split_sql(script: str) -> list[str]:
    """Split a migration into statements (no semicolons inside strings in our migrations)."""
    lines = [line for line in script.splitlines() if not line.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
