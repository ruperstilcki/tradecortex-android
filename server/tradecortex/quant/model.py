"""Probability model, expected value and position size (SPEC §8.2–8.4).

Pure functions only: the agent engine gathers candles, tickers and news signals and calls these.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass

from tradecortex.exchanges.market import TIMEFRAME_MS, Candle
from tradecortex.quant import indicators
from tradecortex.quant.plans import MAX_SL_PCT, MIN_SL_PCT, Plan

WEIGHTS: dict[str, float] = {
    "news": 1.6,
    "trend": 0.5,
    "htf_trend": 0.35,
    "momentum": 0.2,
    "volume": 0.15,
    "btc_trend": 0.3,
    "fear_greed": 0.0,
}
NOVELTY_WEIGHT = {"new": 1.0, "followup": 0.6, "old": 0.2}
MARKET_WEIGHT_BTC = 1.0
MARKET_WEIGHT_ALT = 0.8
NEWS_SCALE = 1.5
MIN_NEWS_FOR_ENTRY = 0.15
EXIT_MARGIN = 0.10
KELLY_FRACTION = 0.25
P_MIN, P_MAX = 0.01, 0.99


def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def logit(p: float) -> float:
    p = clamp(p, P_MIN, P_MAX)
    return math.log(p / (1 - p))


def sigmoid(z: float) -> float:
    return 1 / (1 + math.exp(-z))


# -- news ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class NewsSignal:
    news_id: int
    asset: str  # coin symbol or "MARKET"
    direction: int  # +1 bullish, −1 bearish, 0 neutral
    impact: int  # 1..5
    confidence: float  # 0..1
    published_at: int
    novelty: str  # new / followup / old
    duplicates: int


@dataclass(frozen=True)
class NewsScore:
    value: float  # tanh-scaled, in [−1, 1]
    raw: float
    earliest_at: int | None
    news_ids: tuple[int, ...]


def news_score(signals: Sequence[NewsSignal], asset: str, now_ms: int, half_life_ms: int) -> NewsScore:
    """One signal per news item counts for a coin: its own signal if the item has one, else the MARKET signal.

    The analysis often tags a news item both with a coin and with MARKET; adding both would count the
    same news twice for that coin.
    """
    chosen: dict[int, tuple[bool, float, int]] = {}  # news_id -> (own signal, contribution, published_at)
    for s in signals:
        if s.asset == asset:
            own, w_asset = True, 1.0
        elif s.asset == "MARKET":
            own, w_asset = False, MARKET_WEIGHT_BTC if asset == "BTC" else MARKET_WEIGHT_ALT
        else:
            continue
        if s.direction == 0:
            continue
        age = max(0, now_ms - s.published_at)
        contribution = (
            s.direction
            * (s.impact / 5)
            * s.confidence
            * NOVELTY_WEIGHT.get(s.novelty, 0.6)
            * 0.5 ** (age / half_life_ms)
            * (1 + 0.1 * min(s.duplicates, 3))
            * w_asset
        )
        if abs(contribution) < 0.01:
            continue
        prev = chosen.get(s.news_id)
        if prev is None or (own, abs(contribution)) > (prev[0], abs(prev[1])):
            chosen[s.news_id] = (own, contribution, s.published_at)
    total = sum(c for _, c, _ in chosen.values())
    earliest = min((t for _, _, t in chosen.values()), default=None)
    return NewsScore(math.tanh(NEWS_SCALE * total), total, earliest, tuple(chosen))


def priced_in(news: float, price_now: float, price_at_news: float | None, atr: float | None) -> float:
    """How much of the news move already happened, 0..1 (SPEC §8.2)."""
    if not atr or price_at_news is None or news == 0:
        return 0.0
    r = (price_now - price_at_news) / atr
    if news < 0:
        r = -r
    return clamp((r - 0.5) / 2.5, 0.0, 1.0)


def price_at(candles: Sequence[Candle], timeframe: str, ts: int) -> float | None:
    """Open of the candle containing ts; the first open when ts is older than the window."""
    if not candles:
        return None
    if ts < candles[0][0]:
        return candles[0][1]
    span = TIMEFRAME_MS[timeframe]
    for c in candles:
        if c[0] <= ts < c[0] + span:
            return c[1]
    return candles[-1][4]


# -- features --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Features:
    news: float
    trend: float
    htf_trend: float
    momentum: float
    volume: float
    btc_trend: float
    fear_greed: float

    def as_dict(self) -> dict[str, float]:
        return {k: round(v, 4) for k, v in asdict(self).items()}

    def score(self) -> float:
        return sum(WEIGHTS[k] * v for k, v in asdict(self).items())


@dataclass(frozen=True)
class MarketView:
    """What the model needs about one coin, gathered by the engine."""

    asset: str
    price: float
    candles: Sequence[Candle]
    htf_candles: Sequence[Candle]
    btc_candles: Sequence[Candle] | None  # None for BTC itself
    spread_pct: float


def build_features(view: MarketView, plan: Plan, news: NewsScore, fear_greed: float | None) -> tuple[Features, float | None, float]:
    """Returns (features, ATR, priced-in share)."""
    candles = view.candles
    a = indicators.atr(candles)
    p_news = price_at(candles, plan.timeframe, news.earliest_at) if news.earliest_at else None
    already = priced_in(news.value, view.price, p_news, a)
    news_eff = news.value * (1 - already)
    closes = [c[4] for c in candles]
    r = indicators.rsi(closes)
    vz = indicators.volume_z([c[5] for c in candles])
    features = Features(
        news=news_eff,
        trend=indicators.trend(candles),
        htf_trend=indicators.trend(view.htf_candles),
        momentum=0.0 if r is None else (r - 50) / 50,
        volume=math.tanh(max(vz, 0) / 2) * (1 if news_eff > 0 else -1 if news_eff < 0 else 0),
        btc_trend=indicators.trend(view.btc_candles) if view.btc_candles is not None else 0.0,
        fear_greed=0.0 if fear_greed is None else clamp((fear_greed - 50) / 50, -1, 1),
    )
    return features, a, already


# -- decision math ---------------------------------------------------------------------------------


def stop_distances(price: float, atr: float, plan: Plan) -> tuple[float, float]:
    """(SL %, TP %) as fractions of the price."""
    sl = clamp(plan.sl_atr * atr / price, MIN_SL_PCT, MAX_SL_PCT)
    return sl, sl * plan.tp_atr / plan.sl_atr


def probability(p0: float, features: Features) -> float:
    return clamp(sigmoid(logit(p0) + features.score()), P_MIN, P_MAX)


def round_trip_cost(taker_fee: float, spread_pct: float) -> float:
    """Fees on entry and exit plus half the spread twice."""
    return 2 * taker_fee + spread_pct


def breakeven(sl_pct: float, tp_pct: float, cost: float) -> float:
    return (sl_pct + cost) / (tp_pct + sl_pct)


def expected_value(p: float, sl_pct: float, tp_pct: float, cost: float) -> float:
    return p * tp_pct - (1 - p) * sl_pct - cost


def position_notional(equity: float, p: float, sl_pct: float, tp_pct: float, risk_per_trade: float) -> float:
    """Quarter Kelly, never more than `risk_per_trade` of equity lost at the stop (SPEC §8.4)."""
    b = tp_pct / sl_pct
    kelly = p - (1 - p) / b
    if kelly <= 0:
        return 0.0
    risk_fraction = min(risk_per_trade, KELLY_FRACTION * kelly)
    return equity * risk_fraction / sl_pct


@dataclass(frozen=True)
class EntryAssessment:
    asset: str
    price: float
    atr: float | None
    sl_pct: float
    tp_pct: float
    p0: float
    p: float
    p_breakeven: float
    ev: float
    cost: float
    features: Features
    priced_in: float
    news_ids: tuple[int, ...]

    def is_entry(self, min_edge: float, requires_news: bool) -> tuple[bool, str]:
        if requires_news and self.features.news < MIN_NEWS_FOR_ENTRY:
            return False, "no_news"
        if self.p < self.p_breakeven + min_edge:
            return False, "edge_too_small"
        if self.ev <= 0:
            return False, "negative_ev"
        return True, "ok"


def assess_entry(
    view: MarketView, plan: Plan, news: NewsScore, fear_greed: float | None, taker_fee: float
) -> EntryAssessment | None:
    features, a, already = build_features(view, plan, news, fear_greed)
    if not a:
        return None
    sl, tp = stop_distances(view.price, a, plan)
    p0 = sl / (tp + sl)
    p = probability(p0, features)
    cost = round_trip_cost(taker_fee, view.spread_pct)
    return EntryAssessment(
        asset=view.asset,
        price=view.price,
        atr=a,
        sl_pct=sl,
        tp_pct=tp,
        p0=p0,
        p=p,
        p_breakeven=breakeven(sl, tp, cost),
        ev=expected_value(p, sl, tp, cost),
        cost=cost,
        features=features,
        priced_in=already,
        news_ids=news.news_ids,
    )


@dataclass(frozen=True)
class HoldAssessment:
    p0: float
    p: float
    exit: bool
    features: Features


def assess_hold(
    view: MarketView, plan: Plan, news: NewsScore, fear_greed: float | None, stop_loss: float, take_profit: float
) -> HoldAssessment:
    """Exit on signal when the model now expects much worse than a random walk (SPEC §8.3)."""
    features, _, _ = build_features(view, plan, news, fear_greed)
    span = take_profit - stop_loss
    p0 = clamp((view.price - stop_loss) / span, P_MIN, P_MAX) if span > 0 else 0.5
    p = probability(p0, features)
    return HoldAssessment(p0=p0, p=p, exit=p < p0 - EXIT_MARGIN, features=features)
