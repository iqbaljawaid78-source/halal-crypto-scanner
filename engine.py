import requests
import pandas as pd
import numpy as np
import time
from datetime import datetime, timezone
from helpers import safe_sl, rr_ok
from paper_engine import fetch_candles, evaluate

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0"})

def get_active_symbols(exch):
    try:
        if exch == "Binance":
            u = "https://data-api." + "binance.vision" + "/api/v3/ticker/24hr"
            r = session.get(u, timeout=6)
            if r.status_code == 200:
                return {item['symbol'][:-4]: float(item['quoteVolume']) for item in r.json() if item['symbol'].endswith('USDT') and float(item['quoteVolume']) > 0}
        elif exch == "KuCoin":
            u = "https://api." + "kucoin.com" + "/api/v1/market/allTickers"
            r = session.get(u, timeout=6)
            if r.status_code == 200:
                tickers = r.json().get('data', {}).get('ticker', [])
                return {t['symbol'][:-5]: float(t.get('volValue', 0)) for t in tickers if t['symbol'].endswith('-USDT') and float(t.get('volValue', 0)) > 0}
        elif exch == "MEXC":
            u = "https://api." + "mexc.com" + "/api/v3/ticker/24hr"
            r = session.get(u, timeout=6)
            if r.status_code == 200:
                return {item['symbol'][:-4]: float(item.get('quoteVolume', 0)) for item in r.json() if item['symbol'].endswith('USDT') and float(item.get('quoteVolume', 0)) > 0}
    except:
        pass
    return {}

def get_klines(symbol, interval, exch="Binance", limit=65):
    s = symbol.strip().upper()
    if exch == "Binance":
        u = "https://data-api." + "binance.vision" + "/api/v3/klines"
        try:
            r = session.get(u, params={"symbol": f"{s}USDT", "interval": interval, "limit": limit}, timeout=4)
            if r.status_code == 200 and isinstance(r.json(), list) and len(r.json()) > 5:
                df = pd.DataFrame(r.json(), columns=['time','open','high','low','close','vol','ct','qv','tr','tb','tq','ig'])
                for c in ['time', 'open', 'high', 'low', 'close', 'vol', 'qv']:
                    df[c] = df[c].astype(float)
                return df
        except:
            pass
    elif exch == "KuCoin":
        m = {"15m": "15min", "30m": "30min", "1h": "1hour", "4h": "4hour", "1d": "1day"}
        u = "https://api." + "kucoin.com" + "/api/v1/market/candles"
        try:
            r = session.get(u, params={"type": m.get(interval, "15min"), "symbol": f"{s}-USDT"}, timeout=4)
            d = r.json().get("data", []) if r.status_code == 200 else []
            if isinstance(d, list) and len(d) > 5:
                df = pd.DataFrame(d[:limit][::-1], columns=['time','open','close','high','low','vol','qv'])
                for c in ['time', 'open', 'high', 'low', 'close', 'vol', 'qv']:
                    df[c] = df[c].astype(float)
                return df
        except:
            pass
    elif exch == "MEXC":
        m = {"15m": "15m", "30m": "30m", "1h": "60m", "4h": "4h", "1d": "1d"}
        u = "https://api." + "mexc.com" + "/api/v3/klines"
        try:
            r = session.get(u, params={"symbol": f"{s}USDT", "interval": m.get(interval, "15m"), "limit": limit}, timeout=4)
            if r.status_code == 200 and isinstance(r.json(), list) and len(r.json()) > 5:
                df = pd.DataFrame(r.json(), columns=['time','open','high','low','close','vol','ct','qv'])
                for c in ['time', 'open', 'high', 'low', 'close', 'vol', 'qv']:
                    df[c] = df[c].astype(float)
                return df
        except:
            pass
    return None

def calc_indicators(df):
    close, high, low = df['close'], df['high'], df['low']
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
    pdi = 100 * (pd.Series(pdm, index=df.index).ewm(alpha=1/14, adjust=False).mean() / trs)
    mdi = 100 * (pd.Series(mdm, index=df.index).ewm(alpha=1/14, adjust=False).mean() / trs)
    adx = (((np.abs(pdi - mdi) / (pdi + mdi).replace(0, np.nan)) * 100).ewm(alpha=1/14, adjust=False).mean()).fillna(15).iloc[-1]
    return close.iloc[-1], ema20, ema50, rsi, atr, adx

def check_btc_guard(exch):
    df1, df4 = get_klines("BTC", "1h", exch, 55), get_klines("BTC", "4h", exch, 55)
    if df1 is None or df4 is None:
        return True, "Feed Unavailable"
    c1, e1, _, _, _, adx1 = calc_indicators(df1)
    c4, e4, _, _, _, _ = calc_indicators(df4)
    if c1 >= e1 and c4 >= e4:
        return True, f"🟢 BULLISH | ADX {adx1:.1f}"
    return False, f"🔴 BEARISH | ADX {adx1:.1f}"

def analyze_coin(coin, exch, btc_safe, total_fee, t1_net, t2_net, capital, q_vol=0):
    ranges = {"15m": (55, 65), "30m": (53, 63), "1h": (50, 62), "4h": (48, 60), "1d": (45, 58)}
    score, tf_details, tf_ok, tf_data = 0, [], [], {}
    for tf, (low_r, high_r) in ranges.items():
        df = get_klines(coin, tf, exch, 55)
        if df is None or len(df) < 35:
            return None
        price, ema20, ema50, rsi, atr, adx = calc_indicators(df)
        tf_data[tf] = (df, price, ema20, ema50, rsi, atr, adx)
        ok = bool((low_r <= rsi <= high_r) and (price > ema20))
        tf_ok.append(ok)
        if ok:
            score += 1
            tf_details.append(f"{tf}:✅({rsi:.0f})")
        else:
            tf_details.append(f"{tf}:❌({rsi:.0f})")

    df_15, p15, e20_15, _, _, atr15, _ = tf_data["15m"]
    _, _, _, _, _, atr1h, adx1h = tf_data["1h"]
    _, p4h, e20_4h, _, _, _, _ = tf_data["4h"]
    _, p1d, e20_1d, _, _, _, _ = tf_data["1d"]

    avg_vol = df_15['vol'].iloc[-21:-1].mean()
    curr_vol = df_15['vol'].iloc[-1]
    vol_ratio = (curr_vol / avg_vol) if avg_vol > 0 else 1.0
    if q_vol == 0:
        q_vol = df_15['qv'].iloc[-96:].sum() if 'qv' in df_15 else (curr_vol * p15 * 96)

    low_vol = vol_ratio < 1.0
    if low_vol and score > 0:
        score -= 1

    body = abs(p15 - df_15['open'].iloc[-1])
    wick_ok = (df_15['high'].iloc[-1] - max(p15, df_15['open'].iloc[-1])) <= (body * 1.5 + p15 * 0.001)

    if p4h > e20_4h and p1d >= e20_1d and adx1h >= 22:
        m_state, t_bonus = f"▲ Bullish ({adx1h:.0f})", 1.0
    elif p4h < e20_4h and p1d < e20_1d:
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

    raw_sl = min(p15 - (atr15 * 1.5), df_15['low'].iloc[-6:].min() * 0.998)
    sl, sl_pct = safe_sl(p15, raw_sl)

    tp1, tp2 = p15 * (1 + t1_net + total_fee), p15 * (1 + t2_net + total_fee)
    est_h = round((tp2 - p15) / atr1h, 1) if atr1h > 0 else 0

    good_rr = rr_ok(p15, sl, tp1, total_fee * 100)
    actionable = (score >= 4) and (not low_vol) and good_rr

    if not good_rr:
        note = "⚠️ Weak R/R (Net Risk > T1 Reward)"
    elif low_vol:
        note = f"⚠️ Low Volume ({vol_ratio:.2f}x)"
    elif "Bearish" in m_state and score < 4:
        note = "HTF Bearish (1D/4H)"
    elif not wick_ok:
        note = "Upper Wick Rejection"
    elif actionable and btc_safe:
        note = "Move SL to Entry at +1%"
    else:
        note = f"Vol Ratio: {vol_ratio:.1f}x"

    now_sec = time.time()
    return {
        "coin": coin, "symbol": coin, "exchange": exch, "exch": exch,
        "tier": f"{score}/5", "score": score, "score_n": score, "score_pts": f"{pts:.1f} pts", "pct": pts,
        "q_vol": q_vol, "display": f"{coin} {score}/5 ({pts:.1f} pts)", "cap": combined_status,
        "btc_state": "BULLISH" if btc_safe else "BEARISH", "actionable": actionable, "good_rr": good_rr,
        "tf_ok": tf_ok, "vol_ratio": round(vol_ratio, 2), "fee_pct": round(total_fee * 100, 3),
        "entry": p15, "sl": sl, "sl_pct": sl_pct,
        "t1": tp1, "tp1": tp1, "tp1_pct": ((tp1-p15)/p15)*100, "tp1_net": t1_net * 100,
        "t2": tp2, "tp2": tp2, "tp2_pct": ((tp2-p15)/p15)*100, "tp2_net": t2_net * 100,
        "est_h": est_h, "est_hours": est_h, "qty": capital/p15,
        "tf": " | ".join(tf_details), "note": note, "ts": now_sec, "ts_ms": int(now_sec * 1000)
    }

def audit_signal(sig):
    try:
        opened = datetime.fromisoformat(sig['opened_at']) if 'opened_at' in sig else datetime.fromtimestamp(sig['ts'], timezone.utc)
        candles = fetch_candles(sig['coin'], sig['exch'], opened)
        tr_dict = {
            "entry": sig['entry'], "sl": sig['sl'], "t1": sig['tp1'], "t2": sig['tp2'],
            "exit_target": "T1", "fee_pct": sig.get('fee_pct', 0.2), "capital": 100,
            "est_hours": sig.get('est_hours', 2), "opened_at": opened.isoformat()
        }
        res = evaluate(tr_dict, candles, datetime.now(timezone.utc))
        st_map = {"SL": "SL Hit (-Loss)", "TP": "TP1 Hit (Win)", "EXPIRED": "Expired", "OPEN": "Active / Open"}
        return st_map.get(res['status'], res['status']), res['exit_price']
    except:
        return "Pending", 0.0
