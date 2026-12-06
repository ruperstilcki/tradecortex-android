"""Model chain: try models in priority order, track quotas and usage (SPEC §6.1, §6.3)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

import httpx

from tradecortex.clock import DAY, MINUTE, Clock, next_midnight_ms, utc_day
from tradecortex.db import Database
from tradecortex.keybox import KeyBox
from tradecortex.llm.providers import ErrorKind, LlmError, LlmRequest, ModelSpec, call_model

log = logging.getLogger(__name__)
T = TypeVar("T")

RESET_TZ = {"gemini": "America/Los_Angeles", "openai": "UTC"}
DEFAULT_COOLDOWN_MS = 1 * MINUTE


class LlmUnavailable(Exception):
    """No model could answer. `next_at` is when the earliest one becomes usable again (if known)."""

    def __init__(self, next_at: int | None, reason: str = "no_model") -> None:
        super().__init__(reason)
        self.next_at = next_at
        self.reason = reason


@dataclass(frozen=True)
class ModelRow:
    id: int
    owner_user_id: int | None
    provider: str
    base_url: str | None
    model: str
    label: str
    api_key_enc: str
    role: str
    priority: int
    enabled: bool
    cooldown_until: int
    exhausted_until: int
    invalid_reason: str | None

    @property
    def is_system(self) -> bool:
        return self.owner_user_id is None

    @property
    def display(self) -> str:
        return self.label or self.model

    def available_at(self) -> int | None:
        """When the model can be used, or None if it is off or invalid."""
        if not self.enabled or self.invalid_reason:
            return None
        return max(self.cooldown_until, self.exhausted_until)


def model_row(r) -> ModelRow:
    return ModelRow(
        id=r["id"],
        owner_user_id=r["owner_user_id"],
        provider=r["provider"],
        base_url=r["base_url"],
        model=r["model"],
        label=r["label"],
        api_key_enc=r["api_key_enc"],
        role=r["role"],
        priority=r["priority"],
        enabled=bool(r["enabled"]),
        cooldown_until=r["cooldown_until"],
        exhausted_until=r["exhausted_until"],
        invalid_reason=r["invalid_reason"],
    )


class ModelChain:
    def __init__(self, db: Database, keybox: KeyBox, http: httpx.AsyncClient, clock: Clock) -> None:
        self.db = db
        self.keybox = keybox
        self.http = http
        self.clock = clock

    # -- which models -----------------------------------------------------------------------------

    def system_models(self, role: str) -> list[ModelRow]:
        rows = self.db.all(
            "select * from llm_models where owner_user_id is null and role in (?, 'both') "
            "order by priority, id",
            (role,),
        )
        return [model_row(r) for r in rows]

    def user_models(self, user_id: int) -> list[ModelRow]:
        rows = self.db.all(
            "select * from llm_models where owner_user_id = ? order by priority, id", (user_id,)
        )
        return [model_row(r) for r in rows]

    def system_decisions_used(self, user_id: int) -> int:
        return int(
            self.db.scalar(
                "select coalesce(sum(calls), 0) from llm_usage "
                "where day = ? and user_id = ? and role = 'decision' and is_system = 1",
                (utc_day(self.clock.now_ms()), user_id),
            )
        )

    def system_decision_limit(self, user_id: int) -> int:
        own = self.db.scalar("select llm_daily_limit from users where id = ?", (user_id,))
        return int(own if own is not None else self.db.config("system_decisions_per_user_day", 48))

    def decision_models(self, user_id: int) -> list[ModelRow]:
        """The user's own models first; system models after them if allowed and quota is left."""
        models = self.user_models(user_id)
        use_system = self.db.scalar("select use_system_llm from users where id = ?", (user_id,))
        if use_system and self.system_decisions_used(user_id) < self.system_decision_limit(user_id):
            models += self.system_models("decision")
        return models

    # -- calling ----------------------------------------------------------------------------------

    async def complete(
        self,
        models: list[ModelRow],
        request: LlmRequest,
        parse: Callable[[str], T],
        *,
        role: str,
        user_id: int = 0,
    ) -> tuple[T, ModelRow]:
        """First model that answers with output `parse` accepts. Raises LlmUnavailable otherwise."""
        now = self.clock.now_ms()
        tried = False
        for m in models:
            at = m.available_at()
            if at is None or at > now:
                continue
            if m.is_system and role == "decision" and user_id:
                if self.system_decisions_used(user_id) >= self.system_decision_limit(user_id):
                    continue
            tried = True
            try:
                key = self.keybox.decrypt(m.api_key_enc)
            except ValueError:
                self._mark(m, LlmError(ErrorKind.INVALID, "stored key cannot be decrypted; enter it again"))
                continue
            try:
                response = await call_model(
                    self.http, ModelSpec(m.provider, m.model, key, m.base_url), request
                )
                try:
                    result = parse(response.text)
                except (ValueError, TypeError, KeyError) as e:
                    raise LlmError(ErrorKind.TRANSIENT, f"unusable answer: {e}") from e
            except LlmError as e:
                log.info("model %s (%s) failed: %s", m.id, m.model, e)
                self._mark(m, e)
                self._usage(m, role, user_id, error=True)
                continue
            self._usage(m, role, user_id, tokens=(response.input_tokens, response.output_tokens))
            self.db.execute(
                "update llm_models set last_used_at = ?, last_error = null where id = ?", (now, m.id)
            )
            return result, m
        raise LlmUnavailable(self._next_available(models, now), "all_failed" if tried else "no_model")

    def _next_available(self, models: list[ModelRow], now: int) -> int | None:
        # Re-read: states may have changed during this call.
        times = []
        for m in models:
            row = self.db.one("select * from llm_models where id = ?", (m.id,))
            if row is None:
                continue
            at = model_row(row).available_at()
            if at is not None:
                times.append(max(at, now))
        return min(times) if times else None

    def _mark(self, m: ModelRow, e: LlmError) -> None:
        now = self.clock.now_ms()
        if e.kind == ErrorKind.DAILY_QUOTA:
            until = next_midnight_ms(now, RESET_TZ.get(m.provider, "UTC"))
            self.db.execute(
                "update llm_models set exhausted_until = ?, exhausted_reason = 'daily_quota', last_error = ? "
                "where id = ?",
                (until, e.detail, m.id),
            )
        elif e.kind == ErrorKind.CREDITS:
            self.db.execute(
                "update llm_models set exhausted_until = ?, exhausted_reason = 'credits', last_error = ? "
                "where id = ?",
                (now + DAY, e.detail, m.id),
            )
        elif e.kind == ErrorKind.INVALID:
            self.db.execute(
                "update llm_models set invalid_reason = ?, last_error = ? where id = ?",
                (e.detail or "invalid", e.detail, m.id),
            )
        else:  # rate limit or transient
            wait_ms = int((e.retry_after_s or 0) * 1000) or DEFAULT_COOLDOWN_MS
            self.db.execute(
                "update llm_models set cooldown_until = ?, last_error = ? where id = ?",
                (now + wait_ms, e.detail, m.id),
            )

    def _usage(self, m: ModelRow, role: str, user_id: int, *, error: bool = False, tokens=(0, 0)) -> None:
        self.db.execute(
            "insert into llm_usage(day, model_id, user_id, role, is_system, calls, errors, input_tokens, "
            "output_tokens) values (?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "on conflict(day, model_id, user_id, role) do update set calls = calls + excluded.calls, "
            "errors = errors + excluded.errors, input_tokens = input_tokens + excluded.input_tokens, "
            "output_tokens = output_tokens + excluded.output_tokens",
            (
                utc_day(self.clock.now_ms()),
                m.id,
                user_id,
                role,
                int(m.is_system),
                0 if error else 1,
                1 if error else 0,
                tokens[0],
                tokens[1],
            ),
        )


def model_status(row: Any, now: int) -> str:
    """available | cooldown | exhausted | invalid | off (for the app's chips)."""
    if not row["enabled"]:
        return "off"
    if row["invalid_reason"]:
        return "invalid"
    if row["exhausted_until"] > now:
        return "exhausted"
    if row["cooldown_until"] > now:
        return "cooldown"
    return "available"
