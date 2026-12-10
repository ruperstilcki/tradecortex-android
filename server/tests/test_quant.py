import math

import pytest

from tests.fakes import trending_candles
from tradecortex.clock import HOUR
from tradecortex.exchanges.market import MarketRules
from tradecortex.exchanges.paper import FillError, floor_to_step, simulate_buy, simulate_sell
from tradecortex.quant import indicators
from tradecortex.quant.model import (
    Features,
    MarketView,
    NewsScore,
    NewsSignal,
    assess_entry,
    breakeven,
    expected_value,
    news_score,
    position_notional,
    priced_in,
    probability,
    stop_distances,
)
from tradecortex.quant.plans import PLANS, RISK_PROFILES
from tradecortex.quant.risk import PortfolioState, cap_entry, daily_loss_hit, drawdown_hit

RULES = MarketRules("BTC/USDT", "BTC", "USDT", 0.00001, 0.00001, 5.0)
ZERO = Features(0, 0, 0, 0, 0, 0, 0)


# -- paper fills -------------------------------------------------------------------------------------


def test_floor_to_step_never_rounds_up():
    assert floor_to_step(0.0123456789, 0.00001) == pytest.approx(0.01234)
    assert floor_to_step(1.999999, 0.01) == pytest.approx(1.99)


def test_buy_walks_the_book_and_pays_the_fee():
    asks = [(100.0, 1.0), (101.0, 1.0), (102.0, 10.0)]
    fill = simulate_buy(asks, budget=303.0, fee_rate=0.001, rules=RULES)
    # 1 @100 + 1 @101 + rest @102
    assert fill.qty == pytest.approx(floor_to_step((303 / 1.001 - 201) / 102 + 2, 0.00001))
    assert fill.notional + fill.fee <= 303.0 + 1e-9
    assert fill.fee == pytest.approx(fill.notional * 0.001)
    assert 100 < fill.price < 102


def test_buy_rejects_small_and_thin_orders():
    with pytest.raises(FillError) as e:
        simulate_buy([(100.0, 1.0)], budget=4.0, fee_rate=0.001, rules=RULES)
    assert e.value.code == "below_min_notional"
    with pytest.raises(FillError) as e:
        simulate_buy([(100.0, 1.0)], budget=1_000.0, fee_rate=0.001, rules=RULES)
    assert e.value.code == "insufficient_liquidity"


def test_sell_walks_bids():
    fill = simulate_sell([(99.0, 1.0), (98.0, 5.0)], qty=2.0, fee_rate=0.004)
    assert fill.notional == pytest.approx(99 + 98)
    assert fill.fee == pytest.approx(197 * 0.004)


# -- indicators --------------------------------------------------------------------------------------


def test_indicators_on_an_uptrend():
    candles = trending_candles(100, 0.002, n=120)
    closes = [c[4] for c in candles]
    assert indicators.rsi(closes) == pytest.approx(100.0)
    assert indicators.atr(candles) > 0
    assert indicators.trend(candles) > 0.3
    assert indicators.trend(trending_candles(100, -0.002, n=120)) < -0.3
    assert indicators.trend(candles[:30]) == 0.0  # not enough data for EMA50


# -- model ----------------------------------------------------------------------------------------------


def test_without_any_edge_the_probability_is_the_random_walk_base():
    sl, tp = 0.01, 0.02
    p0 = sl / (sl + tp)
    assert probability(p0, ZERO) == pytest.approx(p0)
    # A random walk never pays after costs.
    cost = 0.002
    assert expected_value(p0, sl, tp, cost) == pytest.approx(-cost)
    assert breakeven(sl, tp, cost) > p0


def test_bullish_features_raise_the_probability():
    p0 = 1 / 3
    bullish = Features(0.6, 0.5, 0.5, 0.2, 0.3, 0.3, 0)
    bearish = Features(-0.6, -0.5, -0.5, -0.2, -0.3, -0.3, 0)
    assert probability(p0, bullish) > p0 > probability(p0, bearish)


def test_news_score_decays_and_market_news_counts_less_for_alts():
    now = 1_000 * HOUR
    fresh = NewsSignal(1, "ETH", 1, 4, 0.8, now, "new", 0)
    old = NewsSignal(2, "ETH", 1, 4, 0.8, now - 24 * HOUR, "new", 0)
    half_life = 12 * HOUR
    assert news_score([fresh], "ETH", now, half_life).value > news_score([old], "ETH", now, half_life).value > 0
    market = NewsSignal(3, "MARKET", -1, 5, 1.0, now, "new", 0)
    assert news_score([market], "BTC", now, half_life).value < news_score([market], "ETH", now, half_life).value < 0
    assert news_score([fresh], "BTC", now, half_life).value == 0


def test_news_item_tagged_with_coin_and_market_counts_once():
    now = 1_000 * HOUR
    half_life = 12 * HOUR
    btc = NewsSignal(7, "BTC", -1, 4, 0.85, now, "new", 0)
    market = NewsSignal(7, "MARKET", -1, 4, 0.85, now, "new", 0)
    alone = news_score([btc], "BTC", now, half_life)
    both = news_score([btc, market], "BTC", now, half_life)
    assert both.raw == pytest.approx(alone.raw)
    assert both.news_ids == (7,)
    # the coin's own signal wins over the MARKET signal of the same item, even when weaker
    weak_own = NewsSignal(8, "ETH", 1, 1, 0.5, now, "new", 0)
    strong_market = NewsSignal(8, "MARKET", -1, 5, 1.0, now, "new", 0)
    assert news_score([strong_market, weak_own], "ETH", now, half_life).raw > 0
    # other coins still get the item through MARKET
    market_only = news_score([market], "ETH", now, half_life).raw
    assert market_only < 0
    assert news_score([btc, market], "ETH", now, half_life).raw == pytest.approx(market_only)


def test_priced_in_discounts_news_after_the_move():
    assert priced_in(0.8, 100, 100, 1) == 0
    assert priced_in(0.8, 103, 100, 1) == pytest.approx(1.0)
    assert 0 < priced_in(0.8, 101.5, 100, 1) < 1
    assert priced_in(-0.8, 97, 100, 1) == pytest.approx(1.0)


def test_stop_distances_are_clamped_and_keep_the_ratio():
    plan = PLANS["week"]
    sl, tp = stop_distances(100.0, 0.1, plan)  # tiny ATR → minimum stop
    assert sl == pytest.approx(0.006)
    assert tp == pytest.approx(0.012)


def test_quarter_kelly_never_risks_more_than_the_limit():
    notional = position_notional(10_000, p=0.6, sl_pct=0.01, tp_pct=0.02, risk_per_trade=0.01)
    assert notional * 0.01 <= 10_000 * 0.01 + 1e-9
    assert position_notional(10_000, p=0.3, sl_pct=0.01, tp_pct=0.02, risk_per_trade=0.01) == 0


def test_entry_needs_news_and_edge():
    plan = PLANS["week"]
    candles = trending_candles(100, 0.002, n=200)
    view = MarketView("ETH", candles[-1][4], candles, candles, candles, 0.0001)
    no_news = assess_entry(view, plan, NewsScore(0, 0, None, ()), None, 0.001)
    assert no_news.is_entry(0.06, requires_news=True) == (False, "no_news")
    strong = NewsScore(math.tanh(1.2), 0.8, candles[-1][0], (7,))
    a = assess_entry(view, plan, strong, None, 0.001)
    ok, why = a.is_entry(0.06, requires_news=True)
    assert ok, why
    assert a.ev > 0 and a.p > a.p_breakeven


# -- risk ------------------------------------------------------------------------------------------------


def test_risk_rules():
    limits = RISK_PROFILES["moderate"]
    state = PortfolioState(equity=9_600, cash=9_600, exposure=0, open_positions=0, day_start_equity=10_000,
                           peak_equity=10_000)
    assert daily_loss_hit(state, limits)  # −4 % ≥ 3 %
    assert not drawdown_hit(state, limits)
    budget, reason = cap_entry(50_000, state, limits)
    assert reason is None and budget == pytest.approx(0.20 * 9_600)
    full = PortfolioState(10_000, 2_000, 8_000, 5, 10_000, 10_000)
    assert cap_entry(1_000, full, limits) == (0.0, "max_open_positions")
