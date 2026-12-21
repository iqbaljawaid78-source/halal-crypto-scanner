from engine import compute_btc_tier

def _base_metrics(**overrides):
    m = {
        "feed_ok": True,
        "btc_24h_change": 0.5,
        "prev_btc_24h_change": 0.4,
        "btc_rsi_4h": 55.0,
        "prev_btc_rsi_4h": 54.0,
        "btc_adx_4h": 18.0,
        "btc_ema_1h_above": True,
        "btc_ema_4h_above": True,
    }
    m.update(overrides)
    return m

def run_all_tests():
    # 1. Feed unavailable always returns TIER3_CRASH
    assert compute_btc_tier({"feed_ok": False}, previous_tier="BULLISH") == "TIER3_CRASH"

    # 2. Explicit BULLISH vs TIER1_MILD
    assert compute_btc_tier(_base_metrics(btc_ema_1h_above=True, btc_ema_4h_above=True)) == "BULLISH"
    assert compute_btc_tier(_base_metrics(btc_ema_1h_above=False, btc_ema_4h_above=True)) == "TIER1_MILD"
    assert compute_btc_tier(_base_metrics(btc_ema_1h_above=False, btc_ema_4h_above=False, btc_adx_4h=20.0)) == "TIER1_MILD"

    # 3. Flicker hysteresis around -2.5%
    t_enter = compute_btc_tier(_base_metrics(btc_24h_change=-2.6), previous_tier="TIER1_MILD")
    assert t_enter == "TIER2_SEVERE"

    # Bounces to -2.2% (above -2.5% trigger, still below -2.0% exit) -> must stay TIER2_SEVERE
    t_hold = compute_btc_tier(_base_metrics(btc_24h_change=-2.2), previous_tier=t_enter)
    assert t_hold == "TIER2_SEVERE"

    # Recovers above -2.0% -> exits Tier 2 to BULLISH
    t_exit = compute_btc_tier(_base_metrics(btc_24h_change=-1.8), previous_tier=t_hold)
    assert t_exit == "BULLISH"

    # 4. Tier 3 recovery requires 2 consecutive closed 1h bars AND steps down to Tier 2 first
    t3_in = compute_btc_tier(_base_metrics(btc_24h_change=-4.8, btc_rsi_4h=28.0), previous_tier="TIER2_SEVERE")
    assert t3_in == "TIER3_CRASH"

    # Only 1 bar above exit thresholds (-3.8% and RSI 34) -> stays TIER3_CRASH
    t3_one_bar = compute_btc_tier(
        _base_metrics(btc_24h_change=-3.2, prev_btc_24h_change=-4.1, btc_rsi_4h=36.0, prev_rsi_4h=31.0),
        previous_tier=t3_in,
    )
    assert t3_one_bar == "TIER3_CRASH"

    # 2 consecutive closed 1h bars above exit thresholds -> steps down to TIER2_SEVERE (never directly TIER1/BULLISH)
    t3_two_bars = compute_btc_tier(
        _base_metrics(btc_24h_change=-1.0, prev_btc_24h_change=-3.2, btc_rsi_4h=42.0, prev_rsi_4h=36.0),
        previous_tier=t3_one_bar,
    )
    assert t3_two_bars == "TIER2_SEVERE"

    print("ALL BTC TIER UNIT TESTS PASSED.")

if __name__ == "__main__":
    run_all_tests()
