"""Trading plans (horizons) and risk profiles (SPEC §8.1, §8.5)."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from tradecortex.clock import DAY, HOUR, MINUTE


@dataclass(frozen=True)
class Plan:
    id: str
    cadence_ms: int
    timeframe: str
    higher_timeframe: str
    sl_atr: float
    tp_atr: float
    time_stop_ms: int
    news_half_life_ms: int


PLANS: dict[str, Plan] = {
    p.id: p
    for p in (
        Plan("day", 15 * MINUTE, "15m", "1h", 1.5, 3.0, 1 * DAY, 3 * HOUR),
        Plan("week", 1 * HOUR, "1h", "4h", 1.5, 3.0, 7 * DAY, 12 * HOUR),
        Plan("month", 4 * HOUR, "4h", "1d", 1.5, 3.0, 30 * DAY, 2 * DAY),
        Plan("quarter", 12 * HOUR, "1d", "1w", 1.5, 3.0, 90 * DAY, 5 * DAY),
        Plan("half_year", 24 * HOUR, "1d", "1w", 2.0, 4.0, 182 * DAY, 10 * DAY),
    )
}
DEFAULT_PLAN = "week"

MIN_SL_PCT = 0.006
MAX_SL_PCT = 0.20


@dataclass(frozen=True)
class RiskLimits:
    risk_per_trade: float
    max_position: float
    max_open_positions: int
    min_edge: float
    daily_loss_limit: float
    max_drawdown: float
    max_exposure: float


RISK_PROFILES: dict[str, RiskLimits] = {
    "conservative": RiskLimits(0.005, 0.10, 3, 0.10, 0.02, 0.10, 0.50),
    "moderate": RiskLimits(0.01, 0.20, 5, 0.06, 0.03, 0.20, 0.80),
    "aggressive": RiskLimits(0.02, 0.35, 8, 0.03, 0.05, 0.30, 0.95),
}
DEFAULT_RISK_PROFILE = "moderate"

# Allowed ranges for custom values (API validation).
RISK_BOUNDS: dict[str, tuple[float, float]] = {
    "risk_per_trade": (0.001, 0.05),
    "max_position": (0.01, 1.0),
    "max_open_positions": (1, 20),
    "min_edge": (0.0, 0.30),
    "daily_loss_limit": (0.005, 0.50),
    "max_drawdown": (0.02, 0.90),
    "max_exposure": (0.05, 1.0),
}


def plans_public() -> list[dict]:
    return [asdict(p) for p in PLANS.values()]


def risk_profiles_public() -> dict[str, dict]:
    return {k: asdict(v) for k, v in RISK_PROFILES.items()}
