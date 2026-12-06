"""Paper execution: market orders walk the live order book and pay the real fee (SPEC §7.3)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal

from tradecortex.exchanges.market import MarketRules


class FillError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


@dataclass(frozen=True)
class Fill:
    qty: float
    price: float  # volume-weighted average
    notional: float  # qty × price, before fee
    fee: float


def floor_to_step(amount: float, step: float) -> float:
    if step <= 0:
        return amount
    d_step = Decimal(str(step))
    units = (Decimal(str(amount)) / d_step).to_integral_value(rounding=ROUND_FLOOR)
    return float(units * d_step)


def _walk_for_quote(levels: list[tuple[float, float]], quote: float) -> float:
    """Base quantity that `quote` buys walking the levels; raises if the book is too thin."""
    qty = 0.0
    remaining = quote
    for price, size in levels:
        level_cost = price * size
        if level_cost >= remaining:
            return qty + remaining / price
        qty += size
        remaining -= level_cost
    raise FillError("insufficient_liquidity", "order book too thin for this order")


def _walk_for_qty(levels: list[tuple[float, float]], qty: float) -> float:
    """Quote value of `qty` walking the levels; raises if the book is too thin."""
    notional = 0.0
    remaining = qty
    for price, size in levels:
        take = min(size, remaining)
        notional += take * price
        remaining -= take
        if remaining <= 1e-15:
            return notional
    raise FillError("insufficient_liquidity", "order book too thin for this order")


def simulate_buy(asks: list[tuple[float, float]], budget: float, fee_rate: float, rules: MarketRules) -> Fill:
    """Spend at most `budget` quote (value + fee) at market. Quantity is floored to the exchange step."""
    if budget <= 0:
        raise FillError("validation", "budget must be positive")
    raw_qty = _walk_for_quote(asks, budget / (1 + fee_rate))
    qty = floor_to_step(raw_qty, rules.amount_step)
    if qty <= 0 or qty < rules.min_amount:
        raise FillError("below_min_amount", f"{qty} < {rules.min_amount}")
    notional = _walk_for_qty(asks, qty)
    if notional < rules.min_cost:
        raise FillError("below_min_notional", f"{notional:.2f} < {rules.min_cost}")
    return Fill(qty=qty, price=notional / qty, notional=notional, fee=notional * fee_rate)


def simulate_sell(bids: list[tuple[float, float]], qty: float, fee_rate: float) -> Fill:
    """Sell `qty` at market. No minimum checks: a stop must always be able to close a position."""
    if qty <= 0:
        raise FillError("validation", "quantity must be positive")
    notional = _walk_for_qty(bids, qty)
    return Fill(qty=qty, price=notional / qty, notional=notional, fee=notional * fee_rate)


def fill_at_price(qty: float, price: float, fee_rate: float) -> Fill:
    """Fill at a known price (stop or target reached while the server was down, SPEC §7.4)."""
    notional = qty * price
    return Fill(qty=qty, price=price, notional=notional, fee=notional * fee_rate)
