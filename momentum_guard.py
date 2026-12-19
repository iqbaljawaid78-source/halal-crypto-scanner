import pandas as pd

# 15m EMA20 سے دوری (%) نکالنے کا فنکشن
def calc_ema20_distance_pct(df_15m, current_price):
    try:
        if df_15m is None or len(df_15m) < 20 or current_price <= 0:
            return 0.0
        closes = df_15m["close"].astype(float)
        ema20 = closes.ewm(span=20, adjust=False).mean().iloc[-1]
        if ema20 <= 0:
            return 0.0
        return round(((float(current_price) - float(ema20)) / float(ema20)) * 100, 2)
    except Exception:
        return 0.0

# فیس کے بعد خالص رسک/ریوارڈ (Net R/R) نکالنے کا فنکشن
def calc_net_rr(tp1_net_pct, sl_pct, round_trip_fee_pct):
    try:
        net_reward = float(tp1_net_pct)
        net_risk = float(sl_pct) + float(round_trip_fee_pct)
        if net_risk <= 0:
            return 0.0
        return round(net_reward / net_risk, 2)
    except Exception:
        return 0.0

# مومنٹم سگنل پر تمام حفاظتی چیکس لگانے کا مین فنکشن
def apply_momentum_safeguards(signal_dict, round_trip_fee_pct, df_15m=None, rsi_15m=None, max_ema_dist=2.5, min_net_rr=1.0):
    if not signal_dict or not signal_dict.get("is_momentum"):
        return signal_dict

    sig = signal_dict.copy()
    sig["source"] = "MOM"

    warnings = []

    # 1. Net R/R چیک (فیس سمیت)
    tp1_net = float(sig.get("tp1_net", 0))
    sl_pct = float(sig.get("sl_pct", 0))
    net_rr = calc_net_rr(tp1_net, sl_pct, round_trip_fee_pct)
    sig["net_rr"] = net_rr
    if net_rr < min_net_rr:
        warnings.append(f"⚠️ Low Net R/R ({net_rr}x < {min_net_rr}x)")

    # 2. 15m EMA20 سے دوری (%) چیک
    entry_price = float(sig.get("entry", 0))
    ema_dist = calc_ema20_distance_pct(df_15m, entry_price)
    sig["ema20_dist_pct"] = ema_dist
    if ema_dist > max_ema_dist:
        warnings.append(f"⚠️ Stretched +{ema_dist:.2f}% above 15m EMA20")

    # 3. RSI > 70 پر Late Entry وارننگ
    rsi_val = rsi_15m if rsi_15m is not None else sig.get("rsi_15m")
    if rsi_val is not None:
        try:
            r_num = float(rsi_val)
            sig["rsi_15m"] = round(r_num, 1)
            if r_num > 70:
                warnings.append(f"🚨 Late Entry Warning (RSI {r_num:.1f} > 70)")
        except Exception:
            pass

    sig["mom_warnings"] = warnings
    sig["mom_safe"] = len(warnings) == 0

    # موجودہ note میں وارننگز شامل کریں
    base_note = sig.get("note", "")
    tag_str = f"[MOM | Net R/R: {net_rr}x | EMA20: {ema_dist:+.2f}%]"
    if warnings:
        warn_str = " | ".join(warnings)
        sig["note"] = f"{tag_str} {warn_str} — {base_note}".strip(" —")
    else:
        sig["note"] = f"{tag_str} ✅ Clean Momentum — {base_note}".strip(" —")

    return sig
