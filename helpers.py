MIN_SL_PCT = 0.80
MAX_SL_PCT = 1.50

def fmt_price(p: float) -> str:
    if p >= 1:
        return f"${p:,.4f}"
    if p >= 0.01:
        return f"${p:.5f}"
    if p >= 0.0001:
        return f"${p:.6f}"
    return f"${p:.8f}"

def safe_sl(entry: float, raw_sl: float) -> tuple:
    sl_pct = (entry - raw_sl) / entry * 100
    sl_pct = max(MIN_SL_PCT, min(MAX_SL_PCT, sl_pct))
    sl_price = entry * (1 - sl_pct / 100)
    return sl_price, sl_pct

def rr_ok(entry: float, sl: float, t1: float, fee_pct: float = 0.0) -> bool:
    net_risk = ((entry - sl) / entry * 100) + fee_pct
    net_reward = ((t1 - entry) / entry * 100) - fee_pct
    return net_risk > 0 and net_reward >= net_risk
