import numpy as np
import pandas as pd

# ابتدائی اندازے ہیں، آڈٹ کے بعد ٹیون ہوں گے
RS24_MIN = 2.0
RS6_MIN = 0.5
CAPTURE_MAX = 0.3
RSI_HOT = 72
GAIN24_HOT = 20.0
VOL_SPIKE = 5.0

def _ema(s, n):
    return s.ewm(span=n, adjust=False).mean()

def _rsi(s, n=14):
    d = s.diff()
    up = d.clip(lower=0.0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0.0)).ewm(alpha=1 / n, adjust=False).mean()
    rsi = 100.0 - 100.0 / (1.0 + up / dn.replace(0.0, np.nan))
    rsi = rsi.fillna(100.0)
    both_zero = (up == 0.0) & (dn == 0.0)
    return rsi.where(~both_zero, 50.0)

def _ret(s, h):
    return (s.iloc[-1] / s.iloc[-1 - h] - 1) * 100

def analyze(coin, btc):
    """coin, btc: 1h DataFrames (closed candles only), index = candle open time."""
    if btc is None or len(btc) < 60 or coin is None or len(coin) < 20:
        return None
    b = btc["close"].dropna()
    if len(b) < 60:
        return None

    # کوائن کو BTC کے exact گھنٹہ وار ٹائم انڈیکس پر الائن کریں تاکہ غائب کینڈلز سے 24h وقت نہ بدلے
    c = coin["close"].reindex(b.index).ffill()
    v = coin["volume"].reindex(b.index).fillna(0.0)
    if c.isna().sum() > len(b) * 0.25:
        return None
    c = c.bfill()

    rs24 = _ret(c, 24) - _ret(b, 24)
    rs6 = _ret(c, 6) - _ret(b, 6)
    ratio = c / b
    ratio_up = ratio.iloc[-1] > _ema(ratio, 20).iloc[-1]
    trend_up = c.iloc[-1] > _ema(c, 20).iloc[-1] > _ema(c, 50).iloc[-1]

    rc, rb = c.pct_change().tail(48), b.pct_change().tail(48)
    down = rb < 0
    capture = (rc[down].mean() / rb[down].mean()) if down.sum() >= 8 else np.nan

    vol_ratio = v.tail(3).mean() / max(v.iloc[-27:-3].mean(), 1e-12)
    rsi = float(_rsi(c).iloc[-1])
    gain24 = _ret(c, 24)

    checks = {
        f"RS 24h ≥ +{RS24_MIN:.0f}% vs BTC": bool(rs24 >= RS24_MIN),
        f"RS 6h ≥ +{RS6_MIN}% vs BTC": bool(rs6 >= RS6_MIN),
        "Coin/BTC ratio above EMA20": bool(ratio_up),
        "1h trend up (price > EMA20 > EMA50)": bool(trend_up),
        "Holds up when BTC falls": bool(capture <= CAPTURE_MAX),
    }
    flags = []
    if rsi > RSI_HOT or gain24 > GAIN24_HOT:
        flags.append("overheated")
    if vol_ratio < 1.0:
        flags.append("low volume")
    if vol_ratio > VOL_SPIKE:
        flags.append("volume spike")

    return {
        "score": sum(checks.values()), "checks": checks,
        "price": float(c.iloc[-1]), "ret24": float(gain24),
        "btc24": float(_ret(b, 24)), "rs24": float(rs24), "rs6": float(rs6),
        "capture": None if np.isnan(capture) else float(capture),
        "rsi": rsi, "vol_ratio": float(vol_ratio), "flags": flags
    }

def scan(coin_frames, btc):
    """coin_frames: {'ALGO': df, ...}"""
    out = []
    for sym, df in coin_frames.items():
        try:
            r = analyze(df, btc)
        except Exception:
            r = None
        if r:
            r["symbol"] = sym
            out.append(r)
    out.sort(key=lambda x: (-x["score"], -x["rs24"]))
    return out
