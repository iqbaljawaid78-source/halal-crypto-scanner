import requests
import pandas as pd
import numpy as np
import time
import streamlit as st
from helpers import safe_sl, rr_ok
from market_health import dead_reason, normalize_1h

session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0"})
MODEL_VERSION = "v3-20261219"

BTC_TIER_CONFIG = {
    "TIER2_DROP_24H": -2.5,
    "TIER2_EXIT_DROP_24H": -2.0,
    "TIER2_ADX_4H": 25.0,
    "TIER2_EXIT_ADX_4H": 22.0,
    "TIER3_DROP_24H": -4.5,
    "TIER3_EXIT_DROP_24H": -3.8,
    "TIER3_RSI_4H": 30.0,
    "TIER3_EXIT_RSI_4H": 34.0,
}

CACHE_TTL_MAP = {
    "15m": 300,
    "30m": 300,
    "1h": 600,
    "4h": 1800,
    "1d": 21600,
}

def _get_with_retry(url, params=None, timeout=5, retries=2):
    last_err = "api error"
    for attempt in range(retries + 1):
        try:
            r = session.get(url, params=params, timeout=timeout)
            if r.status_code == 200:
                return r, None
            if r.status_code == 429:
                last_err = "rate limited"
                if attempt < retries:
                    time.sleep(0.8 * (2 ** attempt))
                    continue
                return None, "rate limited"
            last_err = "api error"
        except requests.Timeout:
            last_err = "api error"
        except requests.RequestException:
            last_err = "api error"
        if attempt < retries:
            time.sleep(0.4 * (2 ** attempt))
    return None, last_err

@st.cache_data(ttl=120)
def get_active_symbols(exch):
    if exch == "Binance":
        u = "https://data-api." + "binance.vision" + "/api/v3/ticker/24hr"
        r, err = _get_with_retry(u, timeout=6, retries=2)
        if r is not None:
            try:
                return {item['symbol'][:-4]: float(item['quoteVolume']) for item in r.json() if item['symbol'].endswith('USDT') and float(item['quoteVolume']) > 0}
            except (ValueError, TypeError, KeyError):
                return {}
    elif exch == "KuCoin":
        u = "https://api." + "kucoin" + ".com/api/v1/market/allTickers"
        r, err = _get_with_retry(u, timeout=6, retries=2)
        if r is not None:
            try:
                tickers = r.json().get('data', {}).get('ticker', [])
                return {t['symbol'][:-5]: float(t.get('volValue', 0)) for t in tickers if t['symbol'].endswith('-USDT') and float(t.get('volValue', 0)) > 0}
            except (ValueError, TypeError, KeyError):
                return {}
    elif exch == "MEXC":
        u = "https://api." + "mexc" + ".com/api/v3/ticker/24hr"
        r, err = _get_with_retry(u, timeout=6, retries=2)
        if r is not None:
            try:
                return {item['symbol'][:-4]: float(item['quoteVolume']) for item in r.json() if item['symbol'].endswith('USDT') and float(item['quoteVolume']) > 0}
            except (ValueError, TypeError, KeyError):
                return {}
    return {}

@st.cache_data(ttl=300)
def _fetch_klines_5m_cache(s, interval, exch, limit):
    return _fetch_klines_raw(s, interval, exch, limit)

@st.cache_data(ttl=600)
def _fetch_klines_1h_cache(s, interval, exch, limit):
    return _fetch_klines_raw(s, interval, exch, limit)

@st.cache_data(ttl=1800)
def _fetch_klines_4h_cache(s, interval, exch, limit):
    return _fetch_klines_raw(s, interval, exch, limit)

@st.cache_data(ttl=21600)
def _fetch_klines_1d_cache(s, interval, exch, limit):
    return _fetch_klines_raw(s, interval, exch, limit)

def _fetch_klines_raw(s, interval, exch, limit):
    if exch == "Binance":
        u = "https://data-api." + "binance.vision" + "/api/v3/klines"
        r, err = _get_with_retry(u, params={"symbol": f"{s}USDT", "interval": interval, "limit": limit}, timeout=5, retries=2)
        if err:
            return None, err
        try:
            data = r.json()
            if not isinstance(data, list) or len(data) == 0:
                return None, "no feed"
            if len(data) <= 10:
                return None, "new listing"
            df = pd.DataFrame(data, columns=['time','open','high','low','close','vol','ct','qv','tr','tb','tq','ig'])
            for c in ['time', 'open', 'high', 'low', 'close', 'vol', 'qv']:
                df[c] = df[c].astype(float)
            df.index = pd.to_datetime(df['time'], unit='ms', utc=True)
            return df, None
        except (ValueError, TypeError, KeyError):
            return None, "api error"

    elif exch == "KuCoin":
        m = {"15m": "15min", "30m": "30min", "1h": "1hour", "4h": "4hour", "1d": "1day"}
        u = "https://api." + "kucoin" + ".com/api/v1/market/candles"
        r, err = _get_with_retry(u, params={"type": m.get(interval, "15min"), "symbol": f"{s}-USDT"}, timeout=5, retries=2)
        if err:
            return None, err
        try:
            d = r.json().get("data", [])
            if not isinstance(d, list) or len(d) == 0:
                return None, "no feed"
            if len(d) <= 10:
                return None, "new listing"
            df = pd.DataFrame(d[:limit][::-1], columns=['time','open','close','high','low','vol','qv'])
            for c in ['time', 'open', 'high', 'low', 'close', 'vol', 'qv']:
                df[c] = df[c].astype(float)
            df['time'] = df['time'] * 1000
            df.index = pd.to_datetime(df['time'], unit='ms', utc=True)
            return df, None
        except (ValueError, TypeError, KeyError):
            return None, "api error"

    elif exch == "MEXC":
        m = {"15m": "15m", "30m": "30m", "1h": "60m", "4h": "4h", "1d": "1d"}
        u = "https://api." + "mexc" + ".com/api/v3/klines"
        r, err = _get_with_retry(u, params={"symbol": f"{s}USDT", "interval": m.get(interval, "15m"), "limit": limit}, timeout=5, retries=2)
        if err:
            return None, err
        try:
            data = r.json()
            if not isinstance(data, list) or len(data) == 0:
                return None, "no feed"
            if len(data) <= 10:
                return None, "new listing"
            df = pd.DataFrame(data, columns=['time','open','high','low','close','vol','ct','qv'])
            for c in ['time', 'open', 'high', 'low', 'close', 'vol', 'qv']:
                df[c] = df[c].astype(float)
            df.index = pd.to_datetime(df['time'], unit='ms', utc=True)
            return df, None
        except (ValueError, TypeError, KeyError):
            return None, "api error"

    return None, "no feed"
def get_klines_with_reason(symbol, interval, exch="Binance", limit=75):
    s = symbol.strip().upper()
    if interval in ("15m", "30m"):
        return _fetch_klines_5m_cache(s, interval, exch, limit)
    elif interval == "1h":
        return _fetch_klines_1h_cache(s, interval, exch, limit)
    elif interval == "4h":
        return _fetch_klines_4h_cache(s, interval, exch, limit)
    elif interval == "1d":
        return _fetch_klines_1d_cache(s, interval, exch, limit)
    return _fetch_klines_raw(s, interval, exch, limit)

def get_klines(symbol, interval, exch="Binance", limit=75):
    df, _ = get_klines_with_reason(symbol, interval, exch, limit)
    return df

def calc_rsi_wilder(close, period=14):
    delta = close.diff()
    gain = (delta.where(delta > 0, 0.0)).ewm(alpha=1/period, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0.0)).ewm(alpha=1/period, adjust=False).mean()
    g = float(gain.iloc[-1])
    l = float(loss.iloc[-1])
    if g == 0.0 and l == 0.0:
        return 50.0
    if l == 0.0:
        return 100.0
    rs_val = g / l
    return 100.0 - (100.0 / (1.0 + rs_val))

def calc_indicators_closed(df):
    dfc = df.iloc[:-1]
    close, high, low = dfc['close'], dfc['high'], dfc['low']
    ema20 = close.ewm(span=20, adjust=False).mean().iloc[-1]
    ema50 = close.ewm(span=50, adjust=False).mean().iloc[-1]
    rsi = calc_rsi_wilder(close, 14)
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

def compute_btc_tier(metrics, previous_tier=None):
    """Pure hysteresis function: evaluates Tier 3 -> Tier 2 -> Tier 1 / BULLISH."""
    cfg = BTC_TIER_CONFIG
    prev = str(previous_tier or "").strip().upper()

    if not metrics or not metrics.get("feed_ok", False):
        return "TIER3_CRASH"

    drop_24h = float(metrics.get("btc_24h_change", 0.0))
    prev_drop_24h = float(metrics.get("prev_btc_24h_change", drop_24h))
    rsi_4h = float(metrics.get("btc_rsi_4h", 50.0))
    prev_rsi_4h = float(metrics.get("prev_btc_rsi_4h", rsi_4h))
    adx_4h = float(metrics.get("btc_adx_4h", 0.0))
    ema_1h_above = bool(metrics.get("btc_ema_1h_above", False))
    ema_4h_above = bool(metrics.get("btc_ema_4h_above", False))

    t3_trigger = (drop_24h <= cfg["TIER3_DROP_24H"]) or (rsi_4h <= cfg["TIER3_RSI_4H"])
    if t3_trigger:
        return "TIER3_CRASH"

    if prev == "TIER3_CRASH":
        exit_bar1 = (drop_24h > cfg["TIER3_EXIT_DROP_24H"]) and (rsi_4h > cfg["TIER3_EXIT_RSI_4H"])
        exit_bar2 = (prev_drop_24h > cfg["TIER3_EXIT_DROP_24H"]) and (prev_rsi_4h > cfg["TIER3_EXIT_RSI_4H"])
        if exit_bar1 and exit_bar2:
            return "TIER2_SEVERE"
        return "TIER3_CRASH"

    t2_trigger = (drop_24h <= cfg["TIER2_DROP_24H"]) or ((not ema_1h_above) and (not ema_4h_above) and (adx_4h >= cfg["TIER2_ADX_4H"]))
    if t2_trigger:
        return "TIER2_SEVERE"

    if prev == "TIER2_SEVERE":
        stay_drop = drop_24h <= cfg["TIER2_EXIT_DROP_24H"]
        stay_trend = (not ema_1h_above) and (not ema_4h_above) and (adx_4h >= cfg["TIER2_EXIT_ADX_4H"])
        if stay_drop or stay_trend:
            return "TIER2_SEVERE"

    if ema_1h_above and ema_4h_above:
        return "BULLISH"
    return "TIER1_MILD"

@st.cache_data(ttl=60)
def fetch_btc_metrics(exch):
    df1, err1 = get_klines_with_reason("BTC", "1h", exch, 75)
    df4, err4 = get_klines_with_reason("BTC", "4h", exch, 60)
    if df1 is None or df4 is None or len(df1) < 35 or len(df4) < 35:
        reason = err1 or err4 or "insufficient candles"
        return {"feed_ok": False, "error": reason}, df1

    c1, e1, _, _, _, adx1 = calc_indicators_closed(df1)
    c4, e4, _, rsi4, _, adx4 = calc_indicators_closed(df4)

    dfc1 = df1.iloc[:-1]
    drop_24h = ((float(dfc1["close"].iloc[-1]) / float(dfc1["close"].iloc[-25])) - 1.0) * 100.0 if len(dfc1) >= 25 else 0.0
    prev_drop_24h = ((float(dfc1["close"].iloc[-2]) / float(dfc1["close"].iloc[-26])) - 1.0) * 100.0 if len(dfc1) >= 26 else drop_24h

    dfc4 = df4.iloc[:-1]
    prev_rsi4 = calc_rsi_wilder(dfc4["close"].iloc[:-1], 14) if len(dfc4) >= 16 else float(rsi4)

    metrics = {
        "feed_ok": True,
        "btc_24h_change": round(float(drop_24h), 2),
        "prev_btc_24h_change": round(float(prev_drop_24h), 2),
        "btc_rsi_4h": round(float(rsi4), 1),
        "prev_btc_rsi_4h": round(float(prev_rsi4), 1),
        "btc_adx_1h": round(float(adx1), 1),
        "btc_adx_4h": round(float(adx4), 1),
        "btc_ema_1h_above": bool(c1 >= e1),
        "btc_ema_4h_above": bool(c4 >= e4),
        "btc_ema_state_1h": "ABOVE" if c1 >= e1 else "BELOW",
        "btc_ema_state_4h": "ABOVE" if c4 >= e4 else "BELOW",
    }
    return metrics, df1

def evaluate_btc_guard(exch, previous_tier=None):
    metrics, df1 = fetch_btc_metrics(exch)
    tier = compute_btc_tier(metrics, previous_tier=previous_tier)
    metrics["btc_tier"] = tier

    if not metrics.get("feed_ok"):
        status = f"🔴 TIER 3 — FEED UNAVAILABLE ({metrics.get('error', 'no feed')}) — Locked"
        return False, tier, status, metrics, df1

    d24 = metrics["btc_24h_change"]
    adx1 = metrics["btc_adx_1h"]
    adx4 = metrics["btc_adx_4h"]
    rsi4 = metrics["btc_rsi_4h"]

    if tier == "BULLISH":
        status = f"🟢 BULLISH | 24h {d24:+.1f}% | ADX(1h) {adx1:.0f} · ADX(4h) {adx4:.0f}"
        return True, tier, status, metrics, df1
    elif tier == "TIER1_MILD":
        status = f"🟡 TIER 1 MILD BEARISH | 24h {d24:+.1f}% | ADX(1h) {adx1:.0f} · ADX(4h) {adx4:.0f}"
        return False, tier, status, metrics, df1
    elif tier == "TIER2_SEVERE":
        status = f"🟠 TIER 2 SEVERE BEARISH | 24h {d24:+.1f}% | ADX(4h) {adx4:.0f} · RSI(4h) {rsi4:.0f}"
        return False, tier, status, metrics, df1
    else:
        status = f"🔴 TIER 3 CRASH / LOCKED | 24h {d24:+.1f}% | RSI(4h) {rsi4:.0f} · ADX(4h) {adx4:.0f}"
        return False, tier, status, metrics, df1

def check_btc_guard(exch, previous_tier=None):
    btc_safe, _, status, _, df1 = evaluate_btc_guard(exch, previous_tier=previous_tier)
    return btc_safe, status, df1
def analyze_coin(coin, exch, btc_safe, total_fee, t1_net, t2_net, capital, q_vol=0, btc_tier=None):
    sym = coin.strip().upper()
    resolved_tier = str(btc_tier or ("BULLISH" if btc_safe else "TIER1_MILD")).upper()

    df_1h, err_1h = get_klines_with_reason(sym, "1h", exch, 75)
    if df_1h is None:
        return {"coin": sym, "symbol": sym, "dead": True, "status_type": "failed", "dead_reason": err_1h or "no feed"}
    if len(df_1h) < 15:
        return {"coin": sym, "symbol": sym, "dead": True, "status_type": "new listing", "dead_reason": "new listing"}

    h1_closed = normalize_1h(df_1h.iloc[:-1])
    d_reason = dead_reason(h1_closed)
    if d_reason == "new listing":
        return {"coin": sym, "symbol": sym, "dead": True, "status_type": "new listing", "dead_reason": "new listing"}
    if d_reason:
        return {"coin": sym, "symbol": sym, "dead": True, "status_type": "dead", "dead_reason": d_reason}

    v1h_series = h1_closed["volume"].dropna()
    if len(v1h_series) >= 2:
        last_1h_vol = float(v1h_series.iloc[-1])
        prev_24_med = float(v1h_series.iloc[-25:-1].median())
        vol_ratio_1h = round(last_1h_vol / prev_24_med, 2) if prev_24_med > 0 else 1.0
        prev_72 = v1h_series.iloc[-73:-1]
        vol_pct_1h = round(float((prev_72 < last_1h_vol).mean() * 100.0), 1) if len(prev_72) > 0 else 50.0
    else:
        vol_ratio_1h, vol_pct_1h = "", ""

    ranges = {"15m": (55, 65), "30m": (53, 63), "1h": (50, 62), "4h": (48, 60), "1d": (45, 58)}
    score = 0
    tf_details = list()
    tf_ok = list()
    tf_data = dict()

    for tf, (low_r, high_r) in ranges.items():
        if tf == "1h":
            df, err_tf = df_1h, None
        else:
            df, err_tf = get_klines_with_reason(sym, tf, exch, 55)
        if df is None:
            return {"coin": sym, "symbol": sym, "dead": True, "status_type": "failed", "dead_reason": f"{tf}: {err_tf or 'no feed'}"}
        if len(df) < 35:
            return {"coin": sym, "symbol": sym, "dead": True, "status_type": "new listing", "dead_reason": f"{tf}: new listing"}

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
    if resolved_tier == "TIER3_CRASH":
        actionable = False
    elif resolved_tier == "BULLISH" and btc_safe:
        actionable = (score >= 4) and (not low_vol) and good_rr
    else:
        actionable = bearish_smart_ok and good_rr

    atr1h_pct = round((atr1h / live_entry) * 100, 3) if live_entry > 0 else 0.0
    is_bull_runner = bool(
        btc_safe and (c4h > e20_4h) and (c1d > e20_1d) and (adx1h >= 28.0) and (atr1h_pct >= 1.2) and (vol_ratio >= 1.5)
    )

    is_momentum = bool(
        (resolved_tier != "TIER3_CRASH") and
        (65.0 <= rsi15 <= 80.0) and
        (65.0 <= rsi1h <= 80.0) and
        (vol_ratio >= 2.0) and
        (c15 > e20_15) and
        (c1h > e20_1h) and
        wick_ok
    )
    mom_t1 = live_entry * (1 + 0.01 + total_fee)
    mom2_sl = live_entry * (1 - min(sl_pct, 1.0) / 100.0)
    mom2_t1 = live_entry * (1 + 0.012 + total_fee)
    mom_fresh_dist = round(abs(float(rsi15) - 65.0), 2) if is_momentum else 999.0

    flag_list = list()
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

    block_reasons = list()
    if resolved_tier == "TIER3_CRASH":
        block_reasons.append("btc_tier3_crash")
    elif not btc_safe and not bearish_smart_ok:
        block_reasons.append("smart_bearish_filter")
    if score < 4:
        block_reasons.append(f"score_{score}/5")
    if low_vol:
        block_reasons.append(f"low_vol_{vol_ratio:.2f}x")
    if not good_rr:
        block_reasons.append("weak_rr")
    if not wick_ok:
        block_reasons.append("upper_wick")

    passed_filters = "yes" if actionable else "no"
    filter_reason = "passed" if actionable else (";".join(block_reasons) if block_reasons else "not_actionable")

    if resolved_tier == "TIER3_CRASH":
        note = "🔴 Blocked by BTC Tier 3 Crash Lock"
    elif is_momentum:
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
        "coin": sym, "symbol": sym, "exchange": exch, "exch": exch, "dead": False,
        "status_type": "live",
        "source": "MOM" if is_momentum else "auto",
        "tier": f"{score}/5", "score": score, "score_n": score, "score_pts": f"{pts:.1f} pts", "pct": pts,
        "q_vol": q_vol, "display": f"{sym} {score}/5 ({pts:.1f} pts)", "cap": combined_status,
        "btc_state": "BULLISH" if btc_safe else "BEARISH", "btc_tier": resolved_tier,
        "actionable": actionable, "good_rr": good_rr,
        "passed_filters": passed_filters, "filter_reason": filter_reason,
        "is_momentum": is_momentum, "mom_t1": mom_t1, "mom2_sl": mom2_sl, "mom2_t1": mom2_t1,
        "mom_fresh_dist": mom_fresh_dist,
        "is_bull_runner": is_bull_runner, "bearish_smart_ok": bearish_smart_ok,
        "tf_ok": tf_ok, "vol_ratio": round(vol_ratio, 2),
        "vol_ratio_1h": vol_ratio_1h, "vol_pct_1h": vol_pct_1h,
        "fee_pct": round(total_fee * 100, 3),
        "entry": live_entry, "sl": sl, "sl_pct": sl_pct,
        "t1": tp1, "tp1": tp1, "tp1_pct": ((tp1-live_entry)/live_entry)*100, "tp1_net": t1_net * 100,
        "t2": tp2, "tp2": tp2, "tp2_pct": tp2_dist_pct, "tp2_net": t2_net * 100,
        "est_h": est_h, "est_hours": est_h, "est_hours_alt": est_h_alt,
        "qty": capital/live_entry, "tf": " | ".join(tf_details), "note": note,
        "ts": now_sec, "model_version": MODEL_VERSION, "h1_closed": h1_closed,
        "m15_df": df_15, "rsi_15m": round(float(rsi15), 1),
        "adx_1h": round(float(adx1h), 1), "atr1h_pct": atr1h_pct, "flags": flags_str
    }
