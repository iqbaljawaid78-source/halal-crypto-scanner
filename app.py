import streamlit as st
import requests
import pandas as pd
import numpy as np
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

st.set_page_config(page_title="Halal Crypto Pro Terminal", page_icon="⚡", layout="wide")

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

if not st.session_state.authenticated:
    col1, col2, col3 = st.columns([1, 1.2, 1])
    with col2:
        with st.container(border=True):
            st.title("🔐 Halal Crypto Pro")
            st.caption("پروفیشنل حلال ٹرینڈ اور رسک مینجمنٹ ٹرمینل")
            user = st.text_input("Username")
            pwd = st.text_input("Password", type="password")
            if st.button("🚀 ٹرمینل کھولیں (Login)", use_container_width=True, type="primary"):
                if user == "admin" and pwd == "halal2026":
                    st.session_state.authenticated = True
                    st.rerun()
                else:
                    st.error("غلط یوزر نیم یا پاس ورڈ!")
    st.stop()

with st.sidebar:
    st.title("⚡ Pro Controls")
    if st.button("🚪 لاگ آؤٹ (Logout)", use_container_width=True):
        st.session_state.authenticated = False
        st.rerun()

    st.divider()
    exchange = st.selectbox("🏦 ایکسچینج منتخب کریں:", ["Binance", "KuCoin", "MEXC"])
    default_coins = "BTC, ETH, SOL, ADA, AVAX, LINK, DOT, ATOM, NEAR, LUMIA, STRK, SUI, ARB, OP, APT"
    coins_input = st.text_area("📜 حلال کوائنز کی فہرست (کوما سے الگ کریں):", value=default_coins, height=110)

    st.divider()
    fee_type = st.radio("💸 ایکسچینج فیس:", ["Standard (0.20%)", "BNB/VIP Discount (0.15%)"])
    total_fee = 0.0020 if "0.20%" in fee_type else 0.0015

    target_t2_net = st.slider("🎯 مطلوبہ خالص منافع - Target 2 (%):", 1.0, 6.0, 2.0, 0.2) / 100
    target_t1_net = target_t2_net * 0.70
    st.caption(f"🔹 Target 1 (محفوظ): +{target_t1_net*100:.2f}% | 🔹 Target 2 (مکمل): +{target_t2_net*100:.2f}%")
    capital = st.number_input("💰 فی ٹریڈ سرمایہ ($ USDT):", min_value=10.0, max_value=100000.0, value=100.0, step=10.0)

    st.divider()
    ntfy_topic = st.text_input("🔔 آپ کا ntfy ٹاپک نام:", placeholder="my_secret_alerts")
    auto_scan = st.checkbox("🔄 خودکار اسکین (ہر 15 منٹ بعد)", value=False)
    losses_today = st.number_input("🛡️ آج کتنے اسٹاپ لاس ہٹ ہوئے؟", min_value=0, max_value=5, value=0)

def get_klines(symbol, interval, exch="Binance", limit=65):
    headers = {"User-Agent": "Mozilla/5.0"}
    symbol = symbol.strip().upper()
    if exch == "Binance":
        url = "https://data-api." + "binance.vision/api/v3/klines"
        try:
            r = requests.get(url, params={"symbol": f"{symbol}USDT", "interval": interval, "limit": limit}, headers=headers, timeout=5)
            if r.status_code == 200 and isinstance(r.json(), list) and len(r.json()) > 35:
                df = pd.DataFrame(r.json(), columns=['time','open','high','low','close','vol','ct','qv','tr','tb','tq','ig'])
                for col in ['open', 'high', 'low', 'close', 'vol', 'qv']:
                    df[col] = df[col].astype(float)
                return df
        except:
            pass
    elif exch == "KuCoin":
        kc_map = {"15m": "15min", "30m": "30min", "1h": "1hour", "4h": "4hour", "1d": "1day"}
        url = "https://api." + "https://kucoin.com"
        try:
            r = requests.get(url, params={"type": kc_map.get(interval, "15min"), "symbol": f"{symbol}-USDT"}, headers=headers, timeout=5)
            data = r.json().get("data", []) if r.status_code == 200 else []
            if isinstance(data, list) and len(data) > 35:
                df = pd.DataFrame(data[:limit][::-1], columns=['time','open','close','high','low','vol','qv'])
                for col in ['open', 'high', 'low', 'close', 'vol', 'qv']:
                    df[col] = df[col].astype(float)
                return df
        except:
            pass
    elif exch == "MEXC":
        mx_map = {"15m": "15m", "30m": "30m", "1h": "60m", "4h": "4h", "1d": "1d"}
        url = "https://api." + "https://mexc.com"
        try:
            r = requests.get(url, params={"symbol": f"{symbol}USDT", "interval": mx_map.get(interval, "15m"), "limit": limit}, headers=headers, timeout=5)
            if r.status_code == 200 and isinstance(r.json(), list) and len(r.json()) > 35:
                df = pd.DataFrame(r.json(), columns=['time','open','high','low','close','vol','ct','qv'])
                for col in ['open', 'high', 'low', 'close', 'vol', 'qv']:
                    df[col] = df[col].astype(float)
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
    up_move, down_move = high.diff(), -low.diff()
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    tr_s = tr.ewm(alpha=1/14, adjust=False).mean()
    p_di = 100 * (pd.Series(plus_dm, index=df.index).ewm(alpha=1/14, adjust=False).mean() / tr_s)
    m_di = 100 * (pd.Series(minus_dm, index=df.index).ewm(alpha=1/14, adjust=False).mean() / tr_s)
    adx = (((np.abs(p_di - m_di) / (p_di + m_di).replace(0, np.nan)) * 100).ewm(alpha=1/14, adjust=False).mean()).fillna(15).iloc[-1]
    return close.iloc[-1], ema20, ema50, rsi, atr, adx

def check_btc_guard(exch):
    df1, df4 = get_klines("BTC", "1h", exch, 60), get_klines("BTC", "4h", exch, 60)
    if df1 is None or df4 is None:
        return True, "⚠️ ڈیٹا دستیاب نہیں"
    c1, e1, _, _, _, adx1 = calc_indicators(df1)
    c4, e4, _, _, _, _ = calc_indicators(df4)
    if c1 >= e1 and c4 >= e4:
        return True, f"🟢 محفوظ (BTC Bullish | ADX: {adx1:.1f})"
    return False, f"🔴 خطرہ (BTC دباؤ میں ہے | ADX: {adx1:.1f})"

def send_ntfy(topic, title, message):
    if topic.strip():
        try:
            requests.post("https://" + "ntfy.sh/" + topic.strip(), data=message.encode('utf-8'), headers={"Title": title})
        except:
            pass

def analyze_coin(coin, exch, btc_safe, total_fee, t1_net, t2_net, capital):
    ranges = {"15m": (55, 65), "30m": (53, 63), "1h": (50, 62), "4h": (48, 60), "1d": (45, 58)}
    score, tf_details, tf_data = 0, [], {}
    for tf, (low_r, high_r) in ranges.items():
        df = get_klines(coin, tf, exch, 60)
        if df is None or len(df) < 35:
            return None
        price, ema20, ema50, rsi, atr, adx = calc_indicators(df)
        tf_data[tf] = (df, price, ema20, ema50, rsi, atr, adx)
        if (low_r <= rsi <= high_r) and (price > ema20):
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
    q_vol = df_15['qv'].iloc[-96:].sum() if 'qv' in df_15 else (curr_vol * p15 * 96)
    body = abs(p15 - df_15['open'].iloc[-1])
    wick_ok = (df_15['high'].iloc[-1] - max(p15, df_15['open'].iloc[-1])) <= (body * 1.5 + p15 * 0.001)

    if p4h > e20_4h and p1d >= e20_1d and adx1h >= 22:
        m_state, t_pts = f"📈 Bullish (ADX:{adx1h:.0f})", 20
    elif p4h < e20_4h and p1d < e20_1d:
        m_state, t_pts = f"📉 Bearish (ADX:{adx1h:.0f})", 0
    else:
        m_state, t_pts = f"↔️ Sideways (ADX:{adx1h:.0f})", 10

    pct = round(min((score / 5) * 55 + t_pts + min(vol_ratio * 10, 15) + min((adx1h / 30) * 10, 10), 99.99), 2)
    if not wick_ok:
        pct = round(pct * 0.85, 2)

    captions = {5: "🟢 مناسب", 4: "🟦 مستحکم", 3: "🟡 قابلِ غور", 2: "🟠 کمزور", 1: "🟤 محتاط", 0: "🔴 نامناسب"}
    sl = max(min(p15 - (atr15 * 1.5), df_15['low'].iloc[-6:].min() * 0.998), p15 * 0.985)
    sl_pct = ((p15 - sl) / p15) * 100
    tp1, tp2 = p15 * (1 + t1_net + total_fee), p15 * (1 + t2_net + total_fee)
    est_h = round((tp2 - p15) / atr1h, 1) if atr1h > 0 else 0
    note = "❌ بڑا ٹرینڈ منفی ہے" if ("Bearish" in m_state and score < 4) else ("⚠️ لمبی اوپری وِک" if not wick_ok else ("🛡️ +1% پر SL انٹری پر لائیں" if score >= 4 and btc_safe else f"والیم: {vol_ratio:.1f}x"))

    return {"coin": coin, "score": score, "pct": pct, "q_vol": q_vol, "display": f"{coin} {score}/5 ({pct:.2f}%)", "cap": captions[score], "state": m_state, "entry": p15, "sl": sl, "sl_pct": sl_pct, "tp1": tp1, "tp1_pct": ((tp1-p15)/p15)*100, "tp2": tp2, "tp2_pct": ((tp2-p15)/p15)*100, "est_h": est_h, "qty": capital/p15, "tf": " | ".join(tf_details), "note": note}

st.title(f"⚡ Halal Crypto Pro Terminal — {exchange}")
if losses_today >= 2:
    st.error("🛑 ڈیلی لاس لاک فعال ہے: آج 2 اسٹاپ لاس ہٹ ہو چکے ہیں۔")
    st.stop()

btc_safe, btc_status = check_btc_guard(exchange)
c1, c2, c3 = st.columns(3)
c1.metric("🛡️ بٹ کوائن گارڈ", btc_status)
c2.metric("🎯 خالص اہداف", f"T1: +{target_t1_net*100:.2f}% | T2: +{target_t2_net*100:.2f}%")
c3.metric("💰 سرمایہ و تحفظ", f"${capital:.0f} | نقصانات: {losses_today}/2")

st.subheader("🔎 فوری کوائن سرچ")
sc1, sc2 = st.columns([3, 1])
search_coin = sc1.text_input("کوائن", placeholder="کسی بھی کوائن کا نام لکھیں (مثلاً SUI, RENDER, POL)...", label_visibility="collapsed")
if sc2.button("⚡ فوری تجزیہ کریں", use_container_width=True) and search_coin.strip():
    with st.spinner("تجزیہ جاری ہے..."):
        s_res = analyze_coin(search_coin, exchange, btc_safe, total_fee, target_t1_net, target_t2_net, capital)
        if s_res:
            with st.container(border=True):
                st.markdown(f"### {s_res['display']} — {s_res['cap']} | {s_res['state']}")
                st.write(f"**ٹائم فریمز:** {s_res['tf']}")
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("انٹری (Buy)", f"${s_res['entry']:.5f}", f"{s_res['qty']:.2f} کوائنز")
                m2.metric("اسٹاپ لاس (SL)", f"${s_res['sl']:.5f}", f"-{s_res['sl_pct']:.2f}%", delta_color="inverse")
                m3.metric("ٹارگٹ 1 (T1)", f"${s_res['tp1']:.5f}", f"+{s_res['tp1_pct']:.2f}%")
                m4.metric("ٹارگٹ 2 (T2)", f"${s_res['tp2']:.5f}", f"+{s_res['tp2_pct']:.2f}%")
                st.info(f"⏳ متوقع وقت: ~{s_res['est_h']} گھنٹے | مشورہ: {s_res['note']}")
        else:
            st.warning(f"'{search_coin.upper()}' کا ڈیٹا {exchange} پر نہیں ملا۔")

st.divider()
if st.button(f"🚀 پوری حلال فہرست اسکین کریں ({exchange})", type="primary", use_container_width=True) or auto_scan:
    t0 = time.time()
    c_list = list(dict.fromkeys([c.strip().upper() for c in coins_input.split(",") if c.strip()]))
    results = []
    with st.spinner(f"⚡ {len(c_list)} کوائنز کا تیز رفتار اسکین جاری ہے..."):
        with ThreadPoolExecutor(max_workers=10) as ex:
            futs = [ex.submit(analyze_coin, c, exchange, btc_safe, total_fee, target_t1_net, target_t2_net, capital) for c in c_list]
            for f in as_completed(futs):
                if f.result():
                    results.append(f.result())
    if results:
        results.sort(key=lambda x: (x['score'], x['pct'], x['q_vol']), reverse=True)
        st.success(f"✅ {len(results)} کوائنز صرف {round(time.time()-t0, 2)} سیکنڈ میں اسکین ہو گئے!")
        for tp in [r for r in results if r['score'] >= 4 and btc_safe]:
            with st.container(border=True):
                st.markdown(f"#### 🎯 {tp['display']} — {tp['cap']} | {tp['state']}")
                k1, k2, k3, k4 = st.columns(4)
                k1.metric("Buy Entry", f"${tp['entry']:.5f}", f"{tp['qty']:.2f} کوائنز")
                k2.metric("SL Trigger", f"${tp['sl']:.5f}", f"-{tp['sl_pct']:.2f}%", delta_color="inverse")
                k3.metric("TP1 (محفوظ)", f"${tp['tp1']:.5f}", f"+{tp['tp1_pct']:.2f}%")
                k4.metric("TP2 (مکمل)", f"${tp['tp2']:.5f}", f"+{tp['tp2_pct']:.2f}%")
                st.caption(f"⏳ متوقع وقت: ~{tp['est_h']} گھنٹے | {tp['note']}")
            if ntfy_topic:
                send_ntfy(ntfy_topic, f"Halal Signal: {tp['coin']}", f"{tp['display']} ({exchange})\nEntry: {tp['entry']:.5f}\nSL: {tp['sl']:.5f}\nTP1: {tp['tp1']:.5f}\nTP2: {tp['tp2']:.5f}")
        st.dataframe(pd.DataFrame([{"کوائن و اسکور": r['display'], "درجہ": r['cap'], "مارکیٹ کی حالت": r['state'], "انٹری (Buy)": f"${r['entry']:.5f}".rstrip('0').rstrip('.'), "اسٹاپ لاس (SL)": f"${r['sl']:.5f}".rstrip('0').rstrip('.') + f" (-{r['sl_pct']:.2f}%)", "ٹارگٹ 1 (T1)": f"${r['tp1']:.5f}".rstrip('0').rstrip('.') + f" (+{r['tp1_pct']:.2f}%)", "ٹارگٹ 2 (T2)": f"${r['tp2']:.5f}".rstrip('0').rstrip('.') + f" (+{r['tp2_pct']:.2f}%)", "متوقع وقت": f"~{r['est_h']} گھنٹے", "ٹائم فریمز": r['tf'], "نوٹ": r['note']} for r in results]), use_container_width=True, hide_index=True)
    else:
        st.warning("کوئی ڈیٹا موصول نہیں ہوا۔")
    if auto_scan:
        time.sleep(900)
        st.rerun()
