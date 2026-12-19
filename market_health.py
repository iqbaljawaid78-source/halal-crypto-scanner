import pandas as pd
from datetime import datetime, timezone

MIN_ACTIVE_HOURS = 18
MAX_SAME_CLOSES = 3
MAX_STALE_HOURS = 3.0

def normalize_1h(df1h):
    """ایک گھنٹے کے بند کینڈلز کو مکمل گھنٹہ وار ٹائم لائن پر لاتا ہے۔"""
    if df1h is None or df1h.empty:
        return df1h
    idx = pd.date_range(start=df1h.index.min(), end=df1h.index.max(), freq="1h", tz="UTC")
    out = pd.DataFrame(index=idx)
    out["close"] = df1h["close"].reindex(idx).ffill()
    vol_col = "volume" if "volume" in df1h.columns else "vol"
    out["volume"] = df1h[vol_col].reindex(idx).fillna(0.0)
    return out

def dead_reason(df1h):
    """واپسی: None اگر مارکیٹ زندہ ہے، ورنہ وجہ کا متن۔"""
    norm = normalize_1h(df1h)
    if norm is None or norm.empty:
        return "inactive (0/24h)"

    try:
        last_ts = norm.index.max()
        if last_ts.tzinfo is None:
            last_ts = last_ts.replace(tzinfo=timezone.utc)
        age_hours = (datetime.now(timezone.utc) - last_ts).total_seconds() / 3600.0
        if age_hours > MAX_STALE_HOURS:
            return f"stale / no recent trades ({int(age_hours)}h old)"
    except Exception:
        pass

    last = norm.tail(24)
    if len(last) < 24:
        return "new listing"
    active = int((last["volume"] > 0).sum())
    if active < MIN_ACTIVE_HOURS:
        return f"inactive ({active}/24h)"
    if last["close"].nunique() <= MAX_SAME_CLOSES:
        return "price frozen"
    return None
