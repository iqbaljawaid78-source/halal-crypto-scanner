import math
import numpy as np
import pandas as pd

MODEL_VERSION = "v2.4-hardened"

def compute_rsi_series(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return (100.0 - (100.0 / (1.0 + rs))).fillna(50.0)

def compute_mfi_series(df: pd.DataFrame, period: int = 14) -> pd.Series:
    tp = (df["high"] + df["low"] + df["close"]) / 3.0
    rmf = tp * df["volume"]
    pos_mf = np.where(tp > tp.shift(1), rmf, 0.0)
    neg_mf = np.where(tp < tp.shift(1), rmf, 0.0)
    pos_sum = pd.Series(pos_mf, index=df.index).rolling(period).sum()
    neg_sum = pd.Series(neg_mf, index=df.index).rolling(period).sum().replace(0, np.nan)
    mfi = 100.0 - (100.0 / (1.0 + (pos_sum / neg_sum)))
    return mfi.fillna(50.0)

def wilson_ci_95(hits: int, n: int) -> tuple:
    if n <= 0:
        return 0.0, 0.0
    z = 1.96
    p = hits / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return round(max(0.0, (center - half) * 100.0), 1), round(min(100.0, (center + half) * 100.0), 1)

def find_3touch_support(df: pd.DataFrame, current_price: float) -> float:
    lows = df["low"].tail(120).values
    if len(lows) < 20:
        return round(current_price * 0.985, 8)
    candidates = sorted([x for x in lows if x < current_price * 0.996], reverse=True)
    for lvl in candidates:
        touches = sum(1 for x in lows if abs(x - lvl) / lvl <= 0.004)
        if touches >= 3:
            return round(float(lvl), 8)
    return round(float(np.percentile(lows, 18)), 8)

def walk_forward_oos_eval(df: pd.DataFrame) -> dict:
    """
    Out-of-sample (walk-forward) evaluation on the second half of history using parameters
    calibrated strictly on the prior window. Enforces pessimistic SL-first resolution
    on same-candle touches, round-trip fee (0.20%) + slippage (0.10%), and hides stats when N < 30.
    """
    if df is None or len(df) < 120:
        return {"oos_visible": False, "oos_n": 0, "oos_label": "Insufficient sample (N < 30)"}

    close = df["close"].astype(float).reset_index(drop=True)
    high = df["high"].astype(float).reset_index(drop=True)
    low = df["low"].astype(float).reset_index(drop=True)

    rsi7 = compute_rsi_series(close, 7)
    sma20 = close.rolling(20).mean()
    std20 = close.rolling(20).std().fillna(0.0)
    bb_lower = sma20 - (2.0 * std20)

    # Walk-forward split: first 50% calibration window, second 50% strictly out-of-sample
    split_idx = len(df) // 2
    calib_rsi_thresh = float(np.nanpercentile(rsi7.iloc[20:split_idx], 25))
    calib_rsi_thresh = min(42.0, max(28.0, calib_rsi_thresh))

    hits, total, candles_taken = 0, 0, []
    cost_drag = 0.0030  # 0.20% exchange fees + 0.10% slippage

    for i in range(split_idx, len(df) - 16):
        if close.iloc[i] <= bb_lower.iloc[i] * 1.005 or rsi7.iloc[i] <= calib_rsi_thresh:
            total += 1
            entry_p = close.iloc[i]
            tp_p = entry_p * (1.015 + cost_drag)
            sl_p = entry_p * 0.986
            for fwd in range(1, 17):
                c_hi = high.iloc[i + fwd]
                c_lo = low.iloc[i + fwd]
                # Pessimistic rule: if same candle touches both SL and TP -> resolves as SL
                if c_lo <= sl_p:
                    break
                if c_hi >= tp_p:
                    hits += 1
                    candles_taken.append(fwd)
                    break

    if total < 30:
        return {
            "oos_visible": False,
            "oos_n": total,
            "oos_win_rate": None,
            "oos_ci_low": None,
            "oos_ci_high": None,
            "oos_avg_candles": None,
            "oos_label": f"Hidden (OOS N={total} < 30 minimum)"
        }

    wr = round((hits / total) * 100.0, 1)
    ci_lo, ci_hi = wilson_ci_95(hits, total)
    avg_c = round(float(np.mean(candles_taken)), 1) if candles_taken else None

    return {
        "oos_visible": True,
        "oos_n": total,
        "oos_win_rate": wr,
        "oos_ci_low": ci_lo,
        "oos_ci_high": ci_hi,
        "oos_avg_candles": avg_c,
        "oos_label": f"Historical OOS: {wr}% (95% CI: {ci_lo}%–{ci_hi}%, N={total}) — historical, not a prediction"
    }

def analyze_confluence_metrics(df: pd.DataFrame) -> dict:
    if df is None or len(df) < 35:
        return {
            "model_version": MODEL_VERSION,
            "rsi7": 50.0, "rsi14": 50.0, "mfi14": 50.0,
            "confluence": "EMA-RSI", "dot_color": "BLUE",
            "oos_visible": False, "oos_n": 0,
            "oos_label": "Hidden (OOS N=0 < 30 minimum)",
            "support_3touch": 0.0, "safe_sl": 0.0,
            "strict_filter_pass": False,
            "trap_flag": "INSUFFICIENT_DATA",
            "indicator_warning": "Educational analysis only — not financial advice. Confirm higher-timeframe structure."
        }

    close = df["close"].astype(float)
    highs = df["high"].astype(float)
    lows = df["low"].astype(float)
    opens = df["open"].astype(float)
    price = float(close.iloc[-1])

    rsi7_s = compute_rsi_series(close, 7)
    rsi14_s = compute_rsi_series(close, 14)
    mfi14_s = compute_mfi_series(df, 14)

    sma20 = close.rolling(20).mean()
    std20 = close.rolling(20).std().fillna(0.0)
    bb_lower = sma20 - (2.0 * std20)

    r7 = round(float(rsi7_s.iloc[-1]), 1)
    r14 = round(float(rsi14_s.iloc[-1]), 1)
    mfi = round(float(mfi14_s.iloc[-1]), 1)
    bbl = float(bb_lower.iloc[-1]) if not np.isnan(bb_lower.iloc[-1]) else price * 0.985
    bbm = float(sma20.iloc[-1]) if not np.isnan(sma20.iloc[-1]) else price

    rsi_ok = (35.0 <= r7 <= 67.0) and (44.0 <= r14 <= 66.0)
    bb_mfi_ok = (price >= bbl * 0.998) and (price <= bbm * 1.015) and (mfi >= 42.0)

    if rsi_ok and bb_mfi_ok:
        conf, dot = "BOTH (RSI+BB+MFI)", "GREEN"
    elif bb_mfi_ok:
        conf, dot = "BB+MFI", "GOLD"
    else:
        conf, dot = "RSI+EMA", "BLUE"

    sup3 = find_3touch_support(df, price)
    tr = pd.concat([
        highs - lows,
        (highs - close.shift(1)).abs(),
        (lows - close.shift(1)).abs()
    ], axis=1).max(axis=1)
    atr14 = float(tr.rolling(14).mean().iloc[-1]) if len(tr) >= 14 else price * 0.01

    safe_sl = round(max(min(sup3 - (0.45 * atr14), price - (1.35 * atr14)), price * 0.979), 8)

    last_range = max(float(highs.iloc[-1] - lows.iloc[-1]), 1e-9)
    upper_wick = float(highs.iloc[-1] - max(opens.iloc[-1], close.iloc[-1]))
    wick_trap = (upper_wick / last_range) > 0.45
    spike_trap = last_range > (2.8 * atr14)
    green_streak = sum(1 for k in range(-5, 0) if close.iloc[k] > opens.iloc[k])
    exhausted = green_streak >= 5

    strict_pass = (not wick_trap) and (not spike_trap) and (not exhausted) and (conf == "BOTH (RSI+BB+MFI)")
    oos_stats = walk_forward_oos_eval(df)

    return {
        "model_version": MODEL_VERSION,
        "rsi7": r7,
        "rsi14": r14,
        "mfi14": mfi,
        "confluence": conf,
        "dot_color": dot,
        "support_3touch": sup3,
        "safe_sl": safe_sl,
        "strict_filter_pass": strict_pass,
        "trap_flag": "TRAP_FILTERED" if (wick_trap or spike_trap or exhausted) else "CLEAN",
        "indicator_warning": "Educational setup only — not financial advice. Past indicators do not guarantee outcomes.",
        **oos_stats,
    }
