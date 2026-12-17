import streamlit as st
import requests
import pandas as pd
import numpy as np
import time

st.set_page_config(page_title="Halal Crypto Scanner", page_icon="🟢", layout="wide")

# --- سادہ لاگ ان سسٹم ---
if "authenticated" not in st.session_state:
    st.session_state.authenticated = False

if not st.session_state.authenticated:
    st.title("🔐 Halal Crypto Scanner Login")
    user = st.text_input("Username")
    pwd = st.text_input("Password", type="password")
    if st.button("Login"):
        if user == "admin" and pwd == "halal2026":
            st.session_state.authenticated = True
            st.rerun()
        else:
            st.error("غلط یوزر نیم یا پاس ورڈ!")
    st.stop()

# --- سائیڈ بار سیٹنگز ---
with st.sidebar:
    st.header("⚙️ سیٹنگز اور حفاظتی کنٹرول")
    if st.button("🚪 Logout"):
        st.session_state.authenticated = False
        st.rerun()
    
    st.divider()
    default_coins = "BTC, ETH, SOL, ADA, AVAX, LINK, DOT, ATOM, NEAR, LUMIA, STRK"
    coins_input = st.text_area("حلال کوائنز کی فہرست (کوما سے الگ کریں):", value=default_coins, height=120)
    
    fee_type = st.radio("بائنانس فیس کی شرح:", ["Standard (0.20%)", "BNB Discount (0.15%)"])
    total_fee = 0.0020 if "0.20%" in fee_type else 0.0015
    target_net_profit = st.slider("مطلوبہ خالص منافع (%):", 1.0, 5.0, 2.0, 0.1) / 100
    
    st.divider()
    ntfy_topic = st.text_input("آپ کا ntfy ٹاپک نام (اختیاری):", placeholder="my_secret_crypto_alerts")
    auto_scan = st.checkbox("🔄 خودکار اسکین (ہر 15 منٹ بعد)", value=False)
    losses_today = st.number_input("آج کتنے اسٹاپ لاس ہٹ ہوئے؟", min_value=0, max_value=5, value=0)

# --- ڈیٹا حاصل کرنے کا فنکشن (کامل URL کے ساتھ) ---
def get_klines(symbol, interval, limit=65):
    headers = {"User-Agent": "Mozilla/5.0"}
    # 1. Binance Vision Public Data
    b_host = "https://data-api." + "binance.vision"
    b_path = "/api/v3/klines"
    try:
        r = requests.get(b_host + b_path, params={"symbol": f"{symbol}USDT", "interval": interval, "limit": limit}, headers=headers, timeout=6)
        if r.status_code == 200:
            res = r.json()
            if isinstance(res, list) and len(res) > 30:
                df = pd.DataFrame(res, columns=['time','open','high','low','close','vol','ct','qv','tr','tb','tq','ig'])
                for col in ['open', 'high', 'low', 'close', 'vol']:
                    df[col] = df[col].astype(float)
                return df
    except:
        pass

    # 2. KuCoin Public Backup
    kc_map = {"15m": "15min", "30m": "30min", "1h": "1hour", "4h": "4hour", "1d": "1day"}
    kc_host = "https://api." + "kucoin.com"
    kc_path = "/api/v1/market/candles"
    try:
        r = requests.get(kc_host + kc_path, params={"type": kc_map.get(interval, "15min"), "symbol": f"{symbol}-USDT"}, headers=headers, timeout=6)
        if r.status_code == 200:
            data = r.json().get("data", [])
            if isinstance(data, list) and len(data) > 30:
                data = data[:limit][::-1]
                df = pd.DataFrame(data, columns=['time','open','close','high','low','vol','turnover'])
                for col in ['open', 'high', 'low', 'close', 'vol']:
                    df[col] = df[col].astype(float)
                return df
    except:
        pass
    return None

def calc_indicators(df):
    close = df['close']
    ema20 = close.ewm(span=20, adjust=False).mean().iloc[-1]
    ema50 = close.ewm(span=50, adjust=False).mean().iloc[-1]
    
    delta = close.diff()
    gain = (delta.where(delta > 0, 0)).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.where(delta < 0, 0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss
    rsi = (100 - (100 / (1 + rs))).iloc[-1]
    
    high_low = df['high'] - df['low']
    high_close = np.abs(df['high'] - close.shift())
    low_close = np.abs(df['low'] - close.shift())
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    atr = tr.rolling(14).mean().iloc[-1]
    
    return close.iloc[-1], ema20, ema50, rsi, atr

def check_btc_guard():
    df_15 = get_klines("BTC", "15m", 60)
    df_1h = get_klines("BTC", "1h", 60)
    if df_15 is None or df_1h is None:
        return True, "⚠️ ڈیٹا دستیاب نہیں"
    c15, e20_15, _, _, _ = calc_indicators(df_15)
    c1h, e20_1h, _, _, _ = calc_indicators(df_1h)
    if c15 >= e20_15 and c1h >= e20_1h:
        return True, "🟢 محفوظ (BTC مستحکم ہے)"
    return False, "🔴 خطرہ (BTC دباؤ میں ہے)"

def send_ntfy(topic, title, message):
    if topic.strip():
        n_host = "https://" + "ntfy.sh/"
        try:
            requests.post(n_host + topic.strip(), data=message.encode('utf-8'), headers={"Title": title})
        except:
            pass

# --- مین ڈیش بورڈ ---
st.title("📊 حلال کرپٹو اسمارٹ اسکینر اور OCO پلانر")

if losses_today >= 2:
    st.error("🛑 ڈیلی لاس لاک: آج 2 اسٹاپ لاس ہٹ ہو چکے ہیں۔ سرمائے کی حفاظت کے لیے آج مزید ٹریڈنگ روک دی گئی ہے۔")
    st.stop()

btc_safe, btc_status = check_btc_guard()
st.info(f"**بٹ کوائن مارکیٹ گارڈ:** {btc_status}")

run_scan = st.button("🔍 ابھی تمام حلال کوائنز اسکین کریں", type="primary")

if run_scan or auto_scan:
    coin_list = [c.strip().upper() for c in coins_input.split(",") if c.strip()]
    ranges = {
        "15m": (55, 65),
        "30m": (53, 63),
        "1h": (50, 62),
        "4h": (48, 60),
        "1d": (45, 58)
    }
    
    results = []
    progress = st.progress(0)
    
    for idx, coin in enumerate(coin_list):
        progress.progress((idx + 1) / len(coin_list))
        score = 0
        tf_details = []
        valid_coin = True
        
        for tf, (low_r, high_r) in ranges.items():
            df = get_klines(coin, tf, 60)
            if df is None or len(df) < 35:
                valid_coin = False
                break
            price, ema20, ema50, rsi, atr = calc_indicators(df)
            if (low_r <= rsi <= high_r) and (price > ema20):
                score += 1
                tf_details.append(f"{tf}:✅({rsi:.0f})")
            else:
                tf_details.append(f"{tf}:❌({rsi:.0f})")
            
            if tf == "15m":
                df_15 = df
                p15, e20_15, e50_15, rsi15, atr15 = price, ema20, ema50, rsi, atr
            if tf == "1h":
                _, _, _, _, atr1h = price, ema20, ema50, rsi, atr

        if not valid_coin:
            continue

        avg_vol = df_15['vol'].iloc[-11:-1].mean()
        curr_vol = df_15['vol'].iloc[-1]
        vol_ok = curr_vol >= (avg_vol * 1.1)
        
        entry = p15
        swing_low = df_15['low'].iloc[-6:].min()
        sl = max(swing_low * 0.998, entry * 0.986)
        sl_pct = ((entry - sl) / entry) * 100
        
        tp = entry * (1 + target_net_profit + total_fee)
        tp_pct = ((tp - entry) / entry) * 100
        
        est_hours = round((tp - entry) / atr1h, 1) if atr1h > 0 else 0
        
        status = "🟢 بہترین انٹری" if (score >= 4 and btc_safe and sl_pct <= 1.5) else ("🟡 انتظار کریں" if score >= 3 else "⚪ کمزور")
        
        results.append({
            "کوائن": coin,
            "حالت": status,
            "اسکور": f"{score}/5",
            "ٹائم فریم RSI": " | ".join(tf_details),
            "انٹری (Buy)": f"${entry:.5f}".rstrip('0').rstrip('.'),
            "اسٹاپ لاس (SL)": f"${sl:.5f}".rstrip('0').rstrip('.') + f" (-{sl_pct:.2f}%)",
            "ٹارگٹ (TP)": f"${tp:.5f}".rstrip('0').rstrip('.') + f" (+{tp_pct:.2f}%)",
            "متوقع وقت": f"~{est_hours} گھنٹے",
            "والیم": "✅ مضبوط" if vol_ok else "⚠️ کم"
        })
        
        if score >= 4 and btc_safe and ntfy_topic:
            msg = f"{coin}/USDT ({score}/5)\nEntry: {entry:.5f}\nSL: {sl:.5f}\nTP: {tp:.5f}\nEst Time: {est_hours}h"
            send_ntfy(ntfy_topic, f"Halal Signal: {coin}", msg)

    if results:
        res_df = pd.DataFrame(results).sort_values(by="اسکور", ascending=False)
        st.dataframe(res_df, use_container_width=True, hide_index=True)
    else:
        st.warning("کوئی ڈیٹا نہیں مل سکا، براہ کرم تھوڑی دیر بعد دوبارہ کوشش کریں۔")

    if auto_scan:
        st.caption("⏳ اگلا خودکار اسکین 15 منٹ بعد ہوگا...")
        time.sleep(900)
        st.rerun()
