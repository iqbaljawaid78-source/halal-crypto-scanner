import requests
import pandas as pd
import numpy as np
import time
from helpers import safe_sl, rr_ok
from market_health import dead_reason, normalize_1h

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0"})
MODEL_VERSION = "v3-20261219"

def get_active_symbols(exch):
    try:
        if exch == "Binance":
            u = "https://data-api." + "binance.vision" + "/api/v3/ticker/24hr"
            r = session.get(u, timeout=6)
            if r.status_code == 200:
                return {item['symbol'][:-4]: float(item['quoteVolume']) for item in r.json() if item['symbol'].endswith('USDT') and float(item['quoteVolume']) > 0}
        elif exch == "KuCoin":
            u = "https://api." + "kucoin" + ".com/api/v1/market/allTickers"
            r = session.get(u, timeout=6)
            if r.status_code == 200:
                tickers = r.json().get('data', {}).get('ticker', [])
                return {t['symbol'][:-5]: float(t.get('volValue', 0)) for t in tickers if t['symbol'].endswith('-USDT') and float(t.get('volValue', 0)) > 0}
        elif exch == "MEXC":
            u = "https://api." + "mexc" + ".com/api/v3/ticker/24hr"
            r = session.get(u, timeout=6)
            if r.status_code == 200:
                return {item['symbol'][:-4]: float(item['quoteVolume']) for item in r.json() if item['symbol'].endswith('USDT') and float(item['quoteVolume']) > 0}
    except:
        pass
    return {}

def get_klines(symbol, interval, exch="Binance", limit=75):
    s = symbol.strip().upper()
    if exch == "Binance":
        u = "https://data-api." + "binance.vision" + "/api/v3/klines"
        try:
            r = session.get(u, params={"symbol": f"{s}USDT", "interval": interval, "limit": limit}, timeout=4)
            if r.status_code == 200 and isinstance(r.json(), list) and len(r.json()) > 10:
                df = pd.DataFrame(r.json(), columns=['time','open','high','low','close','vol','ct','qv','tr','tb','tq','ig'])
                for c in ['time', 'open', 'high', 'low', 'close', 'vol', 'qv']:
                    df[c] = df[c].astype(float)
                df.index = pd.to_datetime(df['time'], unit='ms', utc=True)
                return df
        except:
            pass
    elif exch == "KuCoin":
        m = {"15m": "15min", "30m": "30min", "1h": "1hour", "4h": "4hour", "1d": "1day"}
        u = "https://api." + "kucoin" + ".com/api/v1/market/candles"
        try:
            r = session.get(u, params={"type": m.get(interval, "15min"), "symbol": f"{s}-USDT"}, timeout=4)
            d = r.json().get("data", []) if r.status_code == 200 else []
            if isinstance(d, list) and len(d) > 10:
                df = pd.DataFrame(d[:limit][::-1], columns=['time','open','close','high','low','vol','qv'])
                for c in ['time', 'open', 'high', 'low', 'close', 'vol', 'qv']:
                    df[c] = df[c].astype(float)
                df['time'] = df['time'] * 1000
                df.index = pd.to_datetime(df['time'], unit='ms', utc=True)
                return df
        except:
            pass
    elif exch == "MEXC":
        m = {"15m": "15m", "30m": "30m", "1h": "60m", "4h": "4h", "1d": "1d"}
        u = "https://api." + "mexc" + ".com/api/v3/klines"
        try:
            r = session.get(u, params={"symbol": f"{s}USDT", "interval": m.get(interval, "15m"), "limit": limit}, timeout=4)
            if r.status_code == 200 and isinstance(r.json(), list) and len(r.json()) > 10:
                df = pd.DataFrame(r.json(), columns=['time','open','high','low','close','vol','ct','qv'])
                for c in ['time', 'open', 'high', 'low', 'close', 'vol', 'qv']:
                    df[c] = df[c].astype(float)
                df.index = pd.to_datetime(df['time'], unit='ms', utc=True)
                return df
        except:
            pass
    return None

def calc_indicators_closed(df):
    dfc = df.iloc[:-1]
    close, high, low = dfc['close'], dfc['high'], dfc['low']
    ema20 = close.ewm(span=20, adjust=False).mean().iloc[-1]
    ema50 = close.ewm(span=50, adjust=False).mean().iloc[-1]
    delta = close.diff()
    gain = (delta.where(delta > 0, 0)).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0)).ewm(alpha=1/14, adjust=False).mean()
    rsi = (100 - (100 / (1 + (gain / loss.replace(0, np.nan))))).fillna(50).iloc[-1]
    tr = pd.concat([high - low, np.abs(high - close.shift()), np.abs(low - close.shift())], axis=1).max(axis=1)
    atr = tr.rolling(14).mean().iloc[-1]
    up, dn = high.diff(), -low.diff()
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    trs = tr.ewm(alpha=1/14, adjust=False).mean()
    pdi = 100 * (pd.Series(pdm, index=dfc.index).ewm(alpha=1/14, adjust=False).mean() / trs)
    mdi = 100 * (pd.Series(mdm, index=dfc.index).ewm(alpha=1/14, adjust=False).mean() / trs)
    adx = (((np.abs(pdi - mdi) / (pdi + mdi).replace(0, np.nan)) * 100).ewm(alpha=1/14, adjust=False).mean()).fillna(15).iloc[-1]
    return close.iloc[-1], ema20, ema50, rsi, atr, adx

def check_btc_guard(exch, btc_1h_df=None):
    df1 = btc_1h_df if btc_1h_df is not None else get_klines("BTC", "1h", exch, 75)
    df4 = get_klines("BTC", "4h", exch, 60)
    if df1 is None or df4 is None or len(df1) < 35 or len(df4) < 35:
        return True, "Feed Unavailable", df1
    c1, e1, _, _, _, adx1 = calc_indicators_closed(df1)
    c4, e4, _, _, _, _ = calc_indicators_closed(df4)
    if c1 >= e1 and c4 >= e4:
        return True, f"🟢 BULLISH | ADX {adx1:.1f}", df1
    return False, f"🔴 BEARISH | ADX {adx1:.1f}", df1
def analyze_coin(coin, exch, btc_safe, total_fee, t1_net, t2_net, capital, q_vol=0):
    df_1h = get_klines(coin, "1h", exch, 75)
    if df_1h is None or len(df_1h) < 15:
        return {"coin": coin, "symbol": coin, "dead": True, "dead_reason": "inactive (no 1h feed)"}

    h1_closed = normalize_1h(df_1h.iloc[:-1])
    d_reason = dead_reason(h1_closed)
    if d_reason and d_reason != "new listing":
        return {"coin": coin, "symbol": coin, "dead": True, "dead_reason": d_reason}

    ranges = {"15m": (55, 65), "30m": (53, 63), "1h": (50, 62), "4h": (48, 60), "1d": (45, 58)}
    score, tf_details, tf_ok, tf_data = 0, [], [], {}
    for tf, (low_r, high_r) in ranges.items():
        df = df_1h if tf == "1h" else get_klines(coin, tf, exch, 55)
        if df is None or len(df) < 35:
            return None
        c_closed, ema20, ema50, rsi, atr, adx = calc_indicators_closed(df)
        tf_data[tf] = (df, c_closed, ema20, ema50, rsi, atr, adx)
        ok = bool((low_r <= rsi <= high_r) and (c_closed > ema20))
        tf_ok.append(ok)
        if ok:
            score += 1
            tf_details.append(f"{tf}:✅({rsi:.0f})")
        else:
            tf_details.append(f"{tf}:❌({rsi:.0f})")

    df_15, c15, e20_15, _, rsi15, atr15, _ = tf_data["15m"]
    _, c1h, e20_1h, _, rsi1h, atr1h, adx1h = tf_data["1h"]
    _, c4h, e20_4h, _, _, _, _ = tf_data["4h"]
    _, c1d, e20_1d, _, _, _, _ = tf_data["1d"]

    live_entry = float(df_15['close'].iloc[-1])
    dfc_15 = df_15.iloc[:-1]
    avg_vol = dfc_15['vol'].iloc[-21:-1].mean()
    curr_vol = dfc_15['vol'].iloc[-1]
    vol_ratio = (curr_vol / avg_vol) if avg_vol > 0 else 1.0
    if q_vol == 0:
        q_vol = dfc_15['qv'].iloc[-96:].sum() if 'qv' in dfc_15 else (curr_vol * live_entry * 96)

    low_vol = vol_ratio < 1.0
    if low_vol and score > 0:
        score -= 1

    body = abs(c15 - dfc_15['open'].iloc[-1])
    wick_ok = (dfc_15['high'].iloc[-1] - max(c15, dfc_15['open'].iloc[-1])) <= (body * 1.5 + c15 * 0.001)

    if c4h > e20_4h and c1d >= e20_1d and adx1h >= 22:
        m_state, t_bonus = f"▲ Bullish ({adx1h:.0f})", 1.0
    elif c4h < e20_4h and c1d < e20_1d:
        m_state, t_bonus = f"▼ Bearish ({adx1h:.0f})", 0.2
    else:
        m_state, t_bonus = f"↔️ Sideways ({adx1h:.0f})", 0.6

    tier_bounds = {5: (85.0, 99.8), 4: (70.0, 84.9), 3: (55.0, 69.9), 2: (35.0, 54.9), 1: (15.0, 34.9), 0: (2.0, 14.9)}
    low_b, high_b = tier_bounds[score]
    quality = (min(vol_ratio / 2.5, 1.0) * 0.45) + (min(adx1h / 35.0, 1.0) * 0.30) + (t_bonus * 0.25)
    if not wick_ok:
        quality *= 0.65
    pts = round(low_b + (high_b - low_b) * min(quality, 1.0), 1)

    captions = {5: "🟢 Optimal", 4: "🔵 Strong", 3: "🟡 Watch", 2: "🟠 Weak", 1: "🟤 Caution", 0: "🔴 Avoid"}
    combined_status = f"{captions[score]} | {m_state}"

    raw_sl = min(live_entry - (atr15 * 1.5), dfc_15['low'].iloc[-6:].min() * 0.998)
    sl, sl_pct = safe_sl(live_entry, raw_sl)

    tp1, tp2 = live_entry * (1 + t1_net + total_fee), live_entry * (1 + t2_net + total_fee)
    tp2_dist_pct = ((tp2 - live_entry) / live_entry) * 100
    est_h = round((tp2 - live_entry) / atr1h, 1) if atr1h > 0 else 0

    rets_48 = h1_closed['close'].pct_change().dropna().tail(48) * 100
    h_vol_std = float(rets_48.std()) if len(rets_48) >= 10 else 0.0
    est_h_alt = round((tp2_dist_pct * sl_pct) / (h_vol_std ** 2), 1) if h_vol_std > 0.05 else est_h

    good_rr = rr_ok(live_entry, sl, tp1, total_fee * 100)

    bearish_smart_ok = bool(
        (score >= 4) and (vol_ratio >= 2.0) and (adx1h >= 25.0) and (c1h > e20_1h) and wick_ok
    )
    if btc_safe:
        actionable = (score >= 4) and (not low_vol) and good_rr
    else:
        actionable = bearish_smart_ok and good_rr

    atr1h_pct = round((atr1h / live_entry) * 100, 3) if live_entry > 0 else 0.0
    is_bull_runner = bool(
        btc_safe and (c4h > e20_4h) and (c1d > e20_1d) and (adx1h >= 28.0) and (atr1h_pct >= 1.2) and (vol_ratio >= 1.5)
    )

    is_momentum = bool(
        (65.0 <= rsi15 <= 80.0) and
        (65.0 <= rsi1h <= 80.0) and
        (vol_ratio >= 2.0) and
        (c15 > e20_15) and
        (c1h > e20_1h) and
        wick_ok
    )
    # MOM (سابقہ اصول: SL زیادہ سے زیادہ 1.5%, ٹارگٹ 1.0% خالص)
    mom_t1 = live_entry * (1 + 0.01 + total_fee)
    # MOM2 (نیا اصول: SL زیادہ سے زیادہ 1.0%, ٹارگٹ 1.2% خالص)
    mom2_sl = live_entry * (1 - min(sl_pct, 1.0) / 100.0)
    mom2_t1 = live_entry * (1 + 0.012 + total_fee)

    mom_fresh_dist = round(abs(float(rsi15) - 65.0), 2) if is_momentum else 999.0

    flag_list = []
    if is_bull_runner:
        flag_list.append("strong_trend")
    if bearish_smart_ok:
        flag_list.append("bear_smart")
    if is_momentum and rsi15 <= 70.0:
        flag_list.append("fresh_mom")
    elif is_momentum:
        flag_list.append("late_mom")
    if low_vol:
        flag_list.append("low_vol")
    flags_str = ";".join(flag_list)

    if is_momentum:
        fresh_tag = "Fresh <70" if rsi15 <= 70.0 else "Late >70"
        note = f"⚡ Momentum 1% ({fresh_tag}, RSI {rsi15:.0f})"
        combined_status = f"⚡ Momentum | {m_state}"
    elif is_bull_runner and score >= 3:
        note = "Strong trend (unvalidated) | Move SL to Entry at T1"
        combined_status = f"Strong trend (unvalidated) | {m_state}"
    elif not btc_safe and not bearish_smart_ok:
        note = "🛡️ Blocked by Smart Bearish Filter"
    elif not good_rr:
        note = "⚠️ Weak R/R (Net Risk > T1 Reward)"
    elif low_vol:
        note = f"⚠️ Low Volume ({vol_ratio:.2f}x)"
    elif "Bearish" in m_state and score < 4:
        note = "HTF Bearish (1D/4H)"
    elif not wick_ok:
        note = "Upper Wick Rejection"
    elif actionable and btc_safe:
        note = "Move SL to Entry+Fee at T1"
    else:
        note = f"Vol Ratio: {vol_ratio:.1f}x"

    now_sec = time.time()
    return {
        "coin": coin, "symbol": coin, "exchange": exch, "exch": exch, "dead": False,
        "source": "MOM" if is_momentum else "auto",
        "tier": f"{score}/5", "score": score, "score_n": score, "score_pts": f"{pts:.1f} pts", "pct": pts,
        "q_vol": q_vol, "display": f"{coin} {score}/5 ({pts:.1f} pts)", "cap": combined_status,
        "btc_state": "BULLISH" if btc_safe else "BEARISH", "actionable": actionable, "good_rr": good_rr,
        "is_momentum": is_momentum, "mom_t1": mom_t1, "mom2_sl": mom2_sl, "mom2_t1": mom2_t1,
        "mom_fresh_dist": mom_fresh_dist,
        "is_bull_runner": is_bull_runner, "bearish_smart_ok": bearish_smart_ok,
        "tf_ok": tf_ok, "vol_ratio": round(vol_ratio, 2), "fee_pct": round(total_fee * 100, 3),
        "entry": live_entry, "sl": sl, "sl_pct": sl_pct,
        "t1": tp1, "tp1": tp1, "tp1_pct": ((tp1-live_entry)/live_entry)*100, "tp1_net": t1_net * 100,
        "t2": tp2, "tp2": tp2, "tp2_pct": tp2_dist_pct, "tp2_net": t2_net * 100,
        "est_h": est_h, "est_hours": est_h, "est_hours_alt": est_h_alt,
        "qty": capital/live_entry, "tf": " | ".join(tf_details), "note": note,
        "ts": now_sec, "model_version": MODEL_VERSION, "h1_closed": h1_closed,
        "m15_df": df_15, "rsi_15m": round(float(rsi15), 1),
        "adx_1h": round(float(adx1h), 1), "atr1h_pct": atr1h_pct, "flags": flags_str
    }
