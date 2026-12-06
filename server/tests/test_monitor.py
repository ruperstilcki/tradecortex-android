from tradecortex.agent.monitor import StopState, check_price, replay_candles


def state(**kw) -> StopState:
    base = dict(entry=100.0, stop_loss=98.0, take_profit=104.0, sl_distance=2.0, highest=100.0,
                time_stop_at=10**15, trailing=True)
    base.update(kw)
    return StopState(**base)


def test_live_stop_target_and_time():
    assert check_price(state(), 97.9, 0).reason == "stop_loss"
    assert check_price(state(), 104.1, 0).reason == "take_profit"
    assert check_price(state(time_stop_at=5), 100, 10).reason == "time_stop"
    assert check_price(state(), 100.5, 0) is None


def test_trailing_stop_follows_the_high_and_never_drops():
    s = state()
    assert check_price(s, 103.0, 0) is None
    assert s.stop_loss == 101.0  # 103 − 2
    assert check_price(s, 102.0, 0) is None
    assert s.stop_loss == 101.0
    exit_ = check_price(s, 100.9, 0)
    assert exit_.reason == "trailing_stop"


def test_no_trailing_below_activation():
    s = state()
    check_price(s, 101.5, 0)
    assert s.stop_loss == 98.0


def test_replay_prefers_the_stop_when_one_candle_touches_both():
    candle = (0, 100.0, 105.0, 97.0, 101.0, 1.0)
    exit_ = replay_candles(state(), [candle])
    assert (exit_.reason, exit_.price) == ("stop_loss", 98.0)


def test_replay_gap_fills_at_the_open():
    candles = [(0, 100.0, 100.5, 99.5, 100.0, 1.0), (60_000, 95.0, 96.0, 94.0, 95.0, 1.0)]
    exit_ = replay_candles(state(), candles)
    assert (exit_.reason, exit_.price) == ("stop_loss", 95.0)


def test_replay_target_and_trailing():
    up = [(0, 100.0, 103.0, 99.5, 102.5, 1.0), (60_000, 102.5, 102.6, 100.8, 101.0, 1.0)]
    exit_ = replay_candles(state(), up)
    assert (exit_.reason, exit_.price) == ("trailing_stop", 101.0)
    exit_ = replay_candles(state(), [(0, 100.0, 104.5, 99.5, 104.0, 1.0)])
    assert (exit_.reason, exit_.price) == ("take_profit", 104.0)
