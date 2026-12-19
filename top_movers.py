import streamlit as st
import pandas as pd
import requests
from concurrent.futures import ThreadPoolExecutor

# اعشاریہ (Decimals) درست دکھانے کے لیے ہیلپر فنکشن
def format_mover_price(price):
    try:
        p = float(price)
        if p == 0:
            return "0.00"
        if p >= 1000:
            return f"{p:,.2f}"
        elif p >= 1:
            return f"{p:,.4f}"
        elif p >= 0.01:
            return f"{p:,.5f}"
        else:
            return f"{p:,.8f}".rstrip('0').rstrip('.')
    except:
        return str(price)

# ایکسچینج سے 24 گھنٹے کا مارکیٹ ڈیٹا لانے کا فنکشن
@st.cache_data(ttl=60)
def fetch_24h_tickers(exchange_name):
    tickers = {}
    try:
        if exchange_name == "Binance":
            url = "https://binance.com"
            resp = requests.get(url, timeout=10)
            if resp.status_code == 200:
                for item in resp.json():
                    sym = item.get("symbol", "")
                    if sym.endswith("USDT"):
                        coin = sym.replace("USDT", "")
                        tickers[coin] = {
                            "price": float(item.get("lastPrice", 0)),
                            "change_pct": float(item.get("priceChangePercent", 0)),
                            "volume_usdt": float(item.get("quoteVolume", 0)),
                            "high": float(item.get("highPrice", 0)),
                            "low": float(item.get("lowPrice", 0)),
                        }

        elif exchange_name == "KuCoin":
            url = "https://kucoin.com"
            resp = requests.get(url, timeout=10)
            if resp.status_code == 200:
                data = resp.json().get("data", {}).get("ticker", [])
                for item in data:
                    sym = item.get("symbol", "")
                    if sym.endswith("-USDT"):
                        coin = sym.replace("-USDT", "")
                        tickers[coin] = {
                            "price": float(item.get("last", 0) or 0),
                            "change_pct": float(item.get("changeRate", 0) or 0) * 100,
                            "volume_usdt": float(item.get("volValue", 0) or 0),
                            "high": float(item.get("high", 0) or 0),
                            "low": float(item.get("low", 0) or 0),
                        }

        elif exchange_name == "MEXC":
            url = "https://mexc.com"
            resp = requests.get(url, timeout=10)
            if resp.status_code == 200:
                for item in resp.json():
                    sym = item.get("symbol", "")
                    if sym.endswith("USDT"):
                        coin = sym.replace("USDT", "")
                        tickers[coin] = {
                            "price": float(item.get("lastPrice", 0) or 0),
                            "change_pct": float(item.get("priceChangePercent", 0) or 0) * 100,
                            "volume_usdt": float(item.get("quoteVolume", 0) or 0),
                            "high": float(item.get("highPrice", 0) or 0),
                            "low": float(item.get("lowPrice", 0) or 0),
                        }
    except Exception as e:
        st.error(f"{exchange_name} ڈیٹا لوڈ کرنے میں خرابی: {e}")

    return tickers

# Top Movers ٹیب کا مین رینڈر فنکشن
def render_top_movers_tab(halal_coins, exchange_name="Binance", btc_bearish=False):
    st.subheader(f"🚀 Top Movers — {exchange_name} (حلال کوائنز)")

    if btc_bearish:
        st.warning("⚠️ **BTC Guard الرٹ:** بٹ کوائن اس وقت کمزور/بیئرش ہے، اس لیے ٹاپ گینرز میں بریک آؤٹ فیل ہونے کا خطرہ زیادہ ہے۔")

    col_btn, col_info = st.columns([1, 3])
    with col_btn:
        if st.button("🔄 ریفریش ڈیٹا", key="refresh_movers"):
            fetch_24h_tickers.clear()
    with col_info:
        st.caption("یہ فہرست صرف آپ کی منظور شدہ حلال کوائنز لسٹ میں سے 24 گھنٹے کی کارکردگی دکھاتی ہے۔")

    with st.spinner(f"{exchange_name} سے لائیو قیمتیں اور والیوم حاصل کیا جا رہا ہے..."):
        all_tickers = fetch_24h_tickers(exchange_name)

    if not all_tickers:
        st.info("اس وقت ایکسچینج سے ڈیٹا موصول نہیں ہو سکا۔ دوبارہ کوشش کریں۔")
        return

    # صرف حلال کوائنز کو فلٹر کریں
    clean_coins = [c.strip().upper().replace("USDT", "").replace("/USDT", "") for c in halal_coins]
    rows = []

    for coin in set(clean_coins):
        if coin in all_tickers:
            d = all_tickers[coin]
            if d["price"] > 0 and d["volume_usdt"] > 0:
                rows.append({
                    "Coin": coin,
                    "Price_Raw": d["price"],
                    "Price": format_mover_price(d["price"]),
                    "24h Change %": round(d["change_pct"], 2),
                    "24h Volume (USDT)": round(d["volume_usdt"], 0),
                    "24h High": format_mover_price(d["high"]),
                    "24h Low": format_mover_price(d["low"]),
                })

    if not rows:
        st.warning(f"منتخب کردہ حلال فہرست کا کوئی کوائن {exchange_name} پر USDT پیئر میں نہیں ملا۔")
        return

    df = pd.DataFrame(rows)

    # دو حصوں میں تقسیم: Top Gainers اور Top Volume
    tab_gainers, tab_volume = st.tabs(["📈 ٹاپ گینرز (Top Gainers)", "📊 زیادہ والیوم (High Volume)"])

    with tab_gainers:
        gainers_df = df.sort_values(by="24h Change %", ascending=False).head(15).copy()
        gainers_df["24h Change"] = gainers_df["24h Change %"].apply(
            lambda x: f"🟢 +{x:.2f}%" if x > 0 else f"🔴 {x:.2f}%"
        )
        gainers_df["Volume ($)"] = gainers_df["24h Volume (USDT)"].apply(lambda x: f"${x:,.0f}")

        st.dataframe(
            gainers_df[["Coin", "Price", "24h Change", "Volume ($)", "24h High", "24h Low"]],
            use_container_width=True,
            hide_index=True
        )

    with tab_volume:
        vol_df = df.sort_values(by="24h Volume (USDT)", ascending=False).head(15).copy()
        vol_df["24h Change"] = vol_df["24h Change %"].apply(
            lambda x: f"🟢 +{x:.2f}%" if x > 0 else f"🔴 {x:.2f}%"
        )
        vol_df["Volume ($)"] = vol_df["24h Volume (USDT)"].apply(lambda x: f"${x:,.0f}")

        st.dataframe(
            vol_df[["Coin", "Price", "Volume ($)", "24h Change", "24h High", "24h Low"]],
            use_container_width=True,
            hide_index=True
        )
