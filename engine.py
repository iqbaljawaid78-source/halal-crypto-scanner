import time
import requests
import pandas as pd
import numpy as np
from quant_confluence import analyze_confluence_metrics
from cache_shim import cache_data

MODEL_VERSION = "v3-20261219"

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0"})

@cache_data(ttl=600)
def get_active_symbols(exchange_name):
    if exchange_name == "Binance":
        u = "https://data-api." + "binance.vision" + "/api/v3/ticker/24hr"
        try:
            r = session.get(u, timeout=6)
            if r.status_code == 200:
                out = {}
                for item in r.json():
                    sym = str(item.get("symbol", ""))
                    if sym.endswith("USDT"):
                        base = sym[:-4]
                        try:
                            qv = float(item.get("quoteVolume", 0))
                            if qv > 0:
                                out[base] = qv
                        except (ValueError, TypeError):
                            pass
                return out
        except Exception:
            return {}
    elif exchange_name == "KuCoin":
        u = "https://api." + "kucoin" + ".com/api/v1/market/allTickers"
        try:
            r = session.get(u, timeout=6)
            if r.status_code == 200:
                tickers = r.json().get("data", {}).get("ticker", [])
                out = {}
                for t in tickers:
                    sym = str(t.get("symbol", ""))
                    if sym.endswith("-USDT"):
                        base = sym[:-5]
                        try:
                            qv = float(t.get("volValue", 0))
                            if qv > 0:
                                out[base] = qv
                        except (ValueError, TypeError):
                            pass
                return out
        except Exception:
            return {}
    elif exchange_name == "MEXC":
        u = "https://api." + "mexc" + ".com/api/v3/ticker/24hr"
        try:
            r = session.get(u, timeout=6)
            if r.status_code == 200:
                out = {}
                for item in r.json():
                    sym = str(item.get("symbol", ""))
                    if sym.endswith("USDT"):
                        base = sym[:-4]
                        try:
                            qv = float(item.get("quoteVolume", 0))
                            if qv > 0:
                                out[base] = qv
                        except (ValueError, TypeError):
                            pass
                return out
        except Exception:
            return {}
    return {}

@cache_data(ttl=120)
def get_klines(symbol, interval, exchange_name="Binance", limit=120):
    sym_u = str(symbol).strip().upper()
    if exchange_name == "Binance":
        u = "https://data-api." + "binance.vision" + f"/api/v3/klines?symbol={sym_u}USDT&interval={interval}&limit={limit}"
        try:
            r = session.get(u, timeout=6)
            if r.status_code == 200:
                raw = r.json()
                if not isinstance(raw, list) or len(raw) < 10:
                    return None
                df = pd.DataFrame(raw, columns=[
                    "open_time", "open", "high", "low", "close", "volume",
                    "close_time", "q_vol", "trades", "taker_base", "taker_quote", "ignore"
                ])
                for c in ["open", "high", "low", "close", "volume", "q_vol"]:
                    df[c] = pd.to_numeric(df[c], errors="coerce")
                return df
        except Exception:
            return None
    elif exchange_name == "KuCoin":
        iv_map = {"15m": "15min", "1h": "1hour", "4h": "4hour"}
        k_iv = iv_map.get(interval, "1hour")
        u = "https://api." + "kucoin" + f".com/api/v1/market/candles?type={k_iv}&symbol={sym_u}-USDT"
        try:
            r = session.get(u, timeout=6)
            if r.status_code == 200:
                raw = r.json().get("data", [])
                if not raw or len(raw) < 10:
                    return None
                raw = list(reversed(raw))[-limit:]
                df = pd.DataFrame(raw, columns=["open_time", "open", "close", "high", "low", "volume", "q_vol"])
                for c in ["open", "high", "low", "close", "volume", "q_vol"]:
                    df[c] = pd.to_numeric(df[c], errors="coerce")
                return df
        except Exception:
            return None
    elif exchange_name == "MEXC":
        iv_map = {"15m": "15m", "1h": "60m", "4h": "4h"}
        m_iv = iv_map.get(interval, "60m")
        u = "https://api." + "mexc" + f".com/api/v3/klines?symbol={sym_u}USDT&interval={m_iv}&limit={limit}"
        try:
            r = session.get(u, timeout=6)
            if r.status_code == 200:
                raw = r.json()
                if not isinstance(raw, list) or len(raw) < 10:
                    return None
                df = pd.DataFrame(raw, columns=[
                    "open_time", "open", "high", "low", "close", "volume",
                    "close_time", "q_vol"
                ])
                for c in ["open", "high", "low", "close", "volume", "q_vol"]:
                    df[c] = pd.to_numeric(df[c], errors="coerce")
                return df
        except Exception:
            return None
    return None

def _calc_rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi.fillna(50.0)

def _calc_adx_atr(df, period=14):
    high = df["high"]
    low = df["low"]
    close = df["close"]
    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs()
    ], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1.0 / period, adjust=False).mean()

    up_move = high - high.shift(1)
    down_move = low.shift(1) - low
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)

    plus_di = 100.0 * pd.Series(plus_dm, index=df.index).ewm(alpha=1.0 / period, adjust=False).mean() / atr.replace(0, np.nan)
    minus_di = 100.0 * pd.Series(minus_dm, index=df.index).ewm(alpha=1.0 / period, adjust=False).mean() / atr.replace(0, np.nan)
    dx = (100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)).fillna(0.0)
    adx = dx.ewm(alpha=1.0 / period, adjust=False).mean()
    return adx.fillna(0.0), atr.fillna(0.0)
def calc_indicators_closed(df):
    dfc = df.iloc[:-1].copy()
    close = dfc["close"]
    ema20 = close.ewm(span=20, adjust=False).mean()
    ema50 = close.ewm(span=50, adjust=False).mean()
    rsi = _calc_rsi(close, 14)
    adx, atr = _calc_adx_atr(dfc, 14)
    return (
        float(close.iloc[-1]),
        float(ema20.iloc[-1]),
        float(ema50.iloc[-1]),
        float(rsi.iloc[-1]),
        float(adx.iloc[-1]),
        float(atr.iloc[-1]),
    )

BTC_TIER_PROFILE = "live"

BTC_TIER_CONFIGS = {
    "live": {
        "TIER3_DROP_24H": -6.0,
        "TIER3_DROP_4H": -3.5,
        "TIER3_RSI_4H": 34.0,
        "TIER2_DROP_24H": -2.5,
        "TIER2_RSI_4H": 42.0,
        "TIER2_ADX_4H_MIN": None,
        "BULL_RSI_4H": 48.0,
        "BULL_EXIT_RSI_4H": 45.0,
        "BULL_DROP_24H": -1.5,
        "BULL_EXIT_DROP_24H": -2.0,
    },
    "approved": {
        "TIER3_DROP_24H": -4.5,
        "TIER3_DROP_4H": None,
        "TIER3_RSI_4H": 30.0,
        "TIER3_EXIT_DROP_24H": -3.8,
        "TIER3_EXIT_RSI_4H": 34.0,
        "TIER2_DROP_24H": -2.5,
        "TIER2_RSI_4H": None,
        "TIER2_ADX_4H_MIN": 25.0,
        "TIER2_EXIT_DROP_24H": -2.0,
        "TIER2_EXIT_ADX_4H": 22.0,
        "BULL_RSI_4H": 48.0,
        "BULL_EXIT_RSI_4H": 45.0,
        "BULL_DROP_24H": -1.5,
        "BULL_EXIT_DROP_24H": -2.0,
    },
}

def evaluate_btc_guard(exchange_name="Binance", previous_tier=None):
    df1 = get_klines("BTC", "1h", exchange_name, 100)
    df4 = get_klines("BTC", "4h", exchange_name, 100)

    if df1 is None or len(df1) < 60 or df4 is None or len(df4) < 60:
        return (
            False,
            "TIER3_CRASH",
            "BTC Feed Unavailable — Tier 3 Crash Lock",
            {"btc_24h_change": "", "btc_rsi_4h": "", "btc_adx_4h": "", "btc_ema_state_1h": "", "btc_ema_state_4h": ""},
            df1,
        )

    c1, e20_1, e50_1, rsi1, adx1, _ = calc_indicators_closed(df1)
    c4, e20_4, e50_4, rsi4, adx4, _ = calc_indicators_closed(df4)

    dfc1 = df1.iloc[:-1]
    pct_24h = ((float(dfc1["close"].iloc[-1]) / float(dfc1["close"].iloc[-25])) - 1.0) * 100.0 if len(dfc1) >= 25 else 0.0
    pct_4h = ((float(dfc1["close"].iloc[-1]) / float(dfc1["close"].iloc[-5])) - 1.0) * 100.0 if len(dfc1) >= 5 else 0.0

    ema_1h_state = "ABOVE_20_50" if (c1 > e20_1 and e20_1 > e50_1) else ("BELOW_20_50" if c1 < e50_1 else "MIXED")
    ema_4h_state = "ABOVE_20_50" if (c4 > e20_4 and e20_4 > e50_4) else ("BELOW_20_50" if c4 < e50_4 else "MIXED")

    metrics = {
        "btc_24h_change": round(pct_24h, 2),
        "btc_rsi_4h": round(rsi4, 1),
        "btc_adx_4h": round(adx4, 1),
        "btc_ema_state_1h": ema_1h_state,
        "btc_ema_state_4h": ema_4h_state,
    }

    cfg = BTC_TIER_CONFIGS[BTC_TIER_PROFILE]
    if BTC_TIER_PROFILE == "approved":
        t3_hit = (pct_24h <= cfg["TIER3_DROP_24H"]) or (rsi4 <= cfg["TIER3_RSI_4H"])
        if previous_tier == "TIER3_CRASH":
            t3_hit = (pct_24h <= cfg["TIER3_EXIT_DROP_24H"]) or (rsi4 <= cfg["TIER3_EXIT_RSI_4H"])
        if t3_hit:
            return False, "TIER3_CRASH", f"TIER 3 CRASH ({pct_24h:+.2f}% 24h | 4h RSI {rsi4:.1f}) — Entries Locked", metrics, df1
        both_ema_broken = (c4 < e20_4) and (c4 < e50_4)
        t2_hit = (pct_24h <= cfg["TIER2_DROP_24H"]) or (both_ema_broken and adx4 >= cfg["TIER2_ADX_4H_MIN"])
        if previous_tier == "TIER2_SEVERE":
            t2_hit = (pct_24h <= cfg["TIER2_EXIT_DROP_24H"]) or (both_ema_broken and adx4 >= cfg["TIER2_EXIT_ADX_4H"])
        if t2_hit:
            return False, "TIER2_SEVERE", f"TIER 2 SEVERE BEARISH ({pct_24h:+.2f}% 24h | 4h ADX {adx4:.1f})", metrics, df1
    else:
        if pct_24h <= cfg["TIER3_DROP_24H"] or pct_4h <= cfg["TIER3_DROP_4H"] or (c4 < e50_4 and rsi4 < cfg["TIER3_RSI_4H"]):
            return False, "TIER3_CRASH", f"TIER 3 CRASH ({pct_24h:+.2f}% 24h | 4h RSI {rsi4:.1f}) — Entries Locked", metrics, df1
        if c4 < e50_4 and (pct_24h <= cfg["TIER2_DROP_24H"] or rsi4 < cfg["TIER2_RSI_4H"]):
            return False, "TIER2_SEVERE", f"TIER 2 SEVERE BEARISH ({pct_24h:+.2f}% 24h | 4h RSI {rsi4:.1f})", metrics, df1

    bull_cond = (c1 > e20_1) and (c4 > e20_4) and (rsi4 >= cfg["BULL_RSI_4H"]) and (pct_24h > cfg["BULL_DROP_24H"])
    if previous_tier == "BULLISH":
        bull_cond = (c1 > e50_1) and (c4 > e50_4) and (rsi4 >= cfg["BULL_EXIT_RSI_4H"]) and (pct_24h > cfg["BULL_EXIT_DROP_24H"])

    if bull_cond:
        return True, "BULLISH", f"BULLISH ({pct_24h:+.2f}% 24h | 4h RSI {rsi4:.1f} | ADX {adx4:.1f})", metrics, df1

    return False, "TIER1_MILD", f"TIER 1 MILD BEARISH ({pct_24h:+.2f}% 24h | 4h RSI {rsi4:.1f})", metrics, df1

def _calc_freshness_metrics(dfc15, dfc1, live_price, e20_15, pct_24h):
    rsi15_series = _calc_rsi(dfc15["close"], 14)
    rsi_now = float(rsi15_series.iloc[-1])
    rsi_prev3 = float(rsi15_series.iloc[-4]) if len(rsi15_series) >= 4 else rsi_now
    rsi_slope3 = round((rsi_now - rsi_prev3) / 3.0, 2)

    ema20_dist_pct = round(((live_price - e20_15) / e20_15) * 100.0, 2) if e20_15 > 0 else 0.0

    last24_1h = dfc1.tail(24) if len(dfc1) >= 24 else dfc1
    hi24 = float(last24_1h["high"].max()) if not last24_1h.empty else live_price
    hi24_dist_pct = round(((hi24 - live_price) / hi24) * 100.0, 2) if hi24 > 0 else 0.0

    candles_since_cross = 999
    if rsi_now >= 65.0:
        vals = rsi15_series.tolist()
        for back in range(1, min(30, len(vals))):
            if vals[-1 - back] < 65.0:
                candles_since_cross = back - 1
                break
        else:
            candles_since_cross = 30

    return {
        "rsi_15m_slope3": rsi_slope3,
        "ema20_dist_15m_pct": ema20_dist_pct,
        "chg_24h_pct": round(pct_24h, 2),
        "hi24_dist_pct": hi24_dist_pct,
        "candles_since_rsi65_cross": int(candles_since_cross),
    }
def analyze_coin(
    symbol,
    exchange_name="Binance",
    btc_safe=True,
    total_fee=0.002,
    t1_net=0.014,
    t2_net=0.02,
    capital=100.0,
    q_vol_24h=0.0,
    btc_tier="BULLISH",
    custom_sl_pct=0.0,
):
    sym = str(symbol).strip().upper()
    df15 = get_klines(sym, "15m", exchange_name, 100)
    df1 = get_klines(sym, "1h", exchange_name, 100)
    df4 = get_klines(sym, "4h", exchange_name, 80)

    if df15 is None or df1 is None or df4 is None:
        return {"symbol": sym, "dead": True, "status_type": "failed", "dead_reason": "Feed unavailable"}
    if len(df15) < 55 or len(df1) < 55 or len(df4) < 55:
        return {"symbol": sym, "dead": True, "status_type": "new listing", "dead_reason": "Insufficient candle history"}

    c15, e20_15, e50_15, rsi15, adx15, atr15 = calc_indicators_closed(df15)
    c1, e20_1, e50_1, rsi1, adx1, atr1 = calc_indicators_closed(df1)
    c4, e20_4, e50_4, rsi4, adx4, atr4 = calc_indicators_closed(df4)

    live_price = float(df15["close"].iloc[-1])
    if live_price <= 0:
        return {"symbol": sym, "dead": True, "status_type": "dead", "dead_reason": "Zero price"}

    dfc15 = df15.iloc[:-1]
    dfc1 = df1.iloc[:-1]
    vol_now_15 = float(dfc15["volume"].iloc[-1])
    vol_avg_15 = float(dfc15["volume"].iloc[-21:-1].mean()) if len(dfc15) >= 21 else vol_now_15
    vol_ratio = round(vol_now_15 / vol_avg_15, 2) if vol_avg_15 > 0 else 1.0

    vol_now_1h = float(dfc1["volume"].iloc[-1])
    vol_avg_1h = float(dfc1["volume"].iloc[-21:-1].mean()) if len(dfc1) >= 21 else vol_now_1h
    vol_ratio_1h = round(vol_now_1h / vol_avg_1h, 2) if vol_avg_1h > 0 else 1.0
    vol_pct_1h = round(float((dfc1["volume"].iloc[-20:] <= vol_now_1h).mean() * 100.0), 1) if len(dfc1) >= 20 else 50.0

    pct_24h = ((float(dfc1["close"].iloc[-1]) / float(dfc1["close"].iloc[-25])) - 1.0) * 100.0 if len(dfc1) >= 25 else 0.0
    fresh_m = _calc_freshness_metrics(dfc15, dfc1, live_price, e20_15, pct_24h)

    score = 0
    pts = 0
    if c15 > e20_15 and e20_15 > e50_15:
        score += 1
        pts += 20
    if c1 > e20_1 and e20_1 > e50_1:
        score += 1
        pts += 25
    if c4 > e20_4 and e20_4 > e50_4:
        score += 1
        pts += 20
    if 48.0 <= rsi1 <= 68.0 and 45.0 <= rsi15 <= 68.0:
        score += 1
        pts += 15
    if vol_ratio >= 1.3 and adx1 >= 20.0:
        score += 1
        pts += 20

    atr1h_pct = (atr1 / live_price) * 100.0 if live_price > 0 else 1.5
    if custom_sl_pct and float(custom_sl_pct) > 0.0:
        sl_pct_val = round(float(custom_sl_pct), 2)
    else:
        sl_pct_val = round(min(2.6, max(1.1, atr1h_pct * 1.15)), 2)

    entry = live_price
    sl = entry * (1.0 - (sl_pct_val / 100.0))
    tp1_pct_val = round((t1_net + total_fee) * 100.0, 2)
    tp2_pct_val = round((t2_net + total_fee) * 100.0, 2)
    tp1 = entry * (1.0 + (tp1_pct_val / 100.0))
    tp2 = entry * (1.0 + (tp2_pct_val / 100.0))

    mom_sl = entry * (1.0 - 0.015)
    mom_t1 = entry * (1.0 + 0.010 + total_fee)
    mom_t2 = entry * (1.0 + 0.015 + total_fee)
    mom2_sl = entry * (1.0 - 0.010)
    mom2_t1 = entry * (1.0 + 0.012 + total_fee)
    mom2_t2 = entry * (1.0 + 0.018 + total_fee)

    rr_ratio = (t1_net * 100.0) / sl_pct_val if sl_pct_val > 0 else 0.0
    good_rr = rr_ratio >= 0.70

    is_momentum = (vol_ratio >= 2.0) and (62.0 <= rsi15 <= 71.0) and (c1 > e20_1) and (adx1 >= 22.0)
    mom_fresh_dist = abs(rsi15 - 65.0) if is_momentum else 999.0
    is_bull_runner = (c1 > e20_1) and (c4 > e20_4) and (adx1 >= 25.0)
    bearish_smart_ok = (score >= 4) and (vol_ratio_1h >= 1.8) and (adx1 >= 24.0) and (c4 > e20_4)

    reasons = []
    if score < 4 and not is_momentum:
        reasons.append("score<4")
    if vol_ratio < 1.2:
        reasons.append("low_vol")
    if not good_rr:
        reasons.append("weak_rr")
    if rsi1 > 72.0 or rsi15 > 73.0:
        reasons.append("overbought_rsi")

    passed = (len(reasons) == 0)
    actionable = passed and (score >= 4 or is_momentum)

    est_h = round(max(1.5, min(12.0, (tp1_pct_val / max(0.35, atr1h_pct)) * 1.4)), 1)
    est_h_alt = round(est_h * 1.35, 1)
    qty = round(capital / entry, 4) if entry > 0 else 0.0

    return {
        "symbol": sym,
        "exchange": exchange_name,
        "display": f"{sym}/USDT",
        "cap": f"ADX {adx1:.1f} · Vol {vol_ratio:.2f}x",
        "tf": f"15m:{rsi15:.0f} | 1h:{rsi1:.0f} | 4h:{rsi4:.0f}",
        "price": live_price,
        "pct": round(pct_24h, 2),
        "q_vol": q_vol_24h,
        "score": score,
        "score_n": score,
        "score_pts": f"{pts} pts",
        "tier": f"{score}/5",
        "entry": entry,
        "sl": sl,
        "sl_pct": sl_pct_val,
        "tp1": tp1,
        "t1": tp1,
        "tp1_pct": tp1_pct_val,
        "tp1_net": round(t1_net * 100.0, 2),
        "tp2": tp2,
        "t2": tp2,
        "tp2_pct": tp2_pct_val,
        "tp2_net": round(t2_net * 100.0, 2),
        "mom_sl": mom_sl,
        "mom_t1": mom_t1,
        "mom_t2": mom_t2,
        "mom2_sl": mom2_sl,
        "mom2_t1": mom2_t1,
        "mom2_t2": mom2_t2,
        "qty": qty,
        "est_h": est_h,
        "est_hours": est_h,
        "est_hours_alt": est_h_alt,
        "vol_ratio": vol_ratio,
        "vol_ratio_1h": vol_ratio_1h,
        "vol_pct_1h": vol_pct_1h,
        "rsi_15m": round(rsi15, 1),
        "rsi_1h": round(rsi1, 1),
        "rsi_15m_slope3": fresh_m["rsi_15m_slope3"],
        "ema20_dist_15m_pct": fresh_m["ema20_dist_15m_pct"],
        "chg_24h_pct": fresh_m["chg_24h_pct"],
        "hi24_dist_pct": fresh_m["hi24_dist_pct"],
        "candles_since_rsi65_cross": fresh_m["candles_since_rsi65_cross"],
        "adx_1h": round(adx1, 1),
        "atr1h_pct": round(atr1h_pct, 2),
        "good_rr": good_rr,
        "is_momentum": is_momentum,
        "mom_fresh_dist": round(mom_fresh_dist, 2),
        "is_bull_runner": is_bull_runner,
        "bearish_smart_ok": bearish_smart_ok,
        "passed_filters": "yes" if passed else "no",
        "filter_reason": "passed" if passed else ";".join(reasons),
        "actionable": actionable,
        "note": f"SL {sl_pct_val:.2f}% ({'Custom' if custom_sl_pct > 0 else 'ATR'}) · R:R {rr_ratio:.2f}x",
        "model_version": MODEL_VERSION,
        "h1_closed": dfc1,
        "m15_df": df15,
    }
