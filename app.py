import streamlit as st
import requests
import pandas as pd
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from engine import check_btc_guard, analyze_coin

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

def send_ntfy(topic, title, message):
    if topic.strip():
        try:
            requests.post("https://" + "ntfy.sh/" + topic.strip(), data=message.encode('utf-8'), headers={"Title": title})
        except:
            pass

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
                st.markdown(f"#### 🎯 {tp['display']} — {tp['cap']}")
                k1, k2, k3, k4 = st.columns(4)
                k1.metric("Buy Entry", f"${tp['entry']:.5f}", f"{tp['qty']:.2f} کوائنز")
                k2.metric("SL Trigger", f"${tp['sl']:.5f}", f"-{tp['sl_pct']:.2f}%", delta_color="inverse")
                k3.metric("TP1 (محفوظ)", f"${tp['tp1']:.5f}", f"+{tp['tp1_pct']:.2f}%")
                k4.metric("TP2 (مکمل)", f"${tp['tp2']:.5f}", f"+{tp['tp2_pct']:.2f}%")
                st.caption(f"⏳ متوقع وقت: ~{tp['est_h']} گھنٹے | {tp['note']}")
            if ntfy_topic:
                send_ntfy(ntfy_topic, f"Halal Signal: {tp['coin']}", f"{tp['display']} ({exchange})\nEntry: {tp['entry']:.5f}\nSL: {tp['sl']:.5f}\nTP1: {tp['tp1']:.5f}\nTP2: {tp['tp2']:.5f}")
        rows = []
        for r in results:
            rows.append({
                "کوائن و بریک آؤٹ چانس": r['display'],
                "درجہ و رجحان": r['cap'],
                "انٹری (Buy)": f"${r['entry']:.5f}".rstrip('0').rstrip('.'),
                "اسٹاپ لاس (SL)": f"${r['sl']:.5f}".rstrip('0').rstrip('.') + f" (-{r['sl_pct']:.2f}%)",
                "ٹارگٹ 1 (T1)": f"${r['tp1']:.5f}".rstrip('0').rstrip('.') + f" (+{r['tp1_pct']:.2f}%)",
                "ٹارگٹ 2 (T2)": f"${r['tp2']:.5f}".rstrip('0').rstrip('.') + f" (+{r['tp2_pct']:.2f}%)",
                "متوقع وقت": f"~{r['est_h']} گھنٹے",
                "ٹائم فریمز": r['tf'],
                "نوٹ": r['note']
            })
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    else:
        st.warning("کوئی ڈیٹا موصول نہیں ہوا۔")
    if auto_scan:
        time.sleep(900)
        st.rerun()
