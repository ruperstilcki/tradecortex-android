"""Hard risk rules (SPEC §8.5). No LLM answer can get around these."""

from __future__ import annotations

from dataclasses import dataclass

from tradecortex.quant.plans import RiskLimits


@dataclass(frozen=True)
class PortfolioState:
    equity: float
    cash: float
    exposure: float  # market value of open positions
    open_positions: int
    day_start_equity: float
    peak_equity: float


def daily_loss_hit(state: PortfolioState, limits: RiskLimits) -> bool:
    return state.equity <= state.day_start_equity * (1 - limits.daily_loss_limit)


def drawdown_hit(state: PortfolioState, limits: RiskLimits) -> bool:
    return state.equity <= state.peak_equity * (1 - limits.max_drawdown)


def cap_entry(notional: float, state: PortfolioState, limits: RiskLimits) -> tuple[float, str | None]:
    """Largest allowed budget (value + fee) for a new position, or 0 with the rule that blocked it."""
    if state.open_positions >= limits.max_open_positions:
        return 0.0, "max_open_positions"
    room = limits.max_exposure * state.equity - state.exposure
    if room <= 0:
        return 0.0, "max_exposure"
    if state.cash <= 0:
        return 0.0, "no_cash"
    capped = min(notional, limits.max_position * state.equity, room, state.cash)
    return capped, None
