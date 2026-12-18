import streamlit as st
import requests
import pandas as pd
import time
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from engine import get_active_symbols, check_btc_guard, analyze_coin, audit_signal
from ui_layout import HALAL_COINS_LIST, apply_theme, render_ticker, render_kpis
from helpers import fmt_price
from signal_card import render_signal_view
from paper_ui import render_paper_tab

st.set_page_config(page_title="Shariah Quant Terminal", page_icon="◈", layout="wide")
apply_theme()

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "signal_log" not in st.session_state:
    st.session_state.signal_log = []
if "last_signals" not in st.session_state:
    st.session_state.last_signals = []

if not st.session_state.authenticated:
    c1, c2, c3 = st.columns([1, 1.1, 1])
    with c2:
        with st.container(border=True):
            st.markdown("### ◈ SHARIAH QUANT TERMINAL")
            st.caption("Institutional Multi-Timeframe Scanner & Risk Engine")
            user = st.text_input("Operator ID")
            pwd = st.text_input("Access Key", type="password")
            if st.button("Sign In", use_container_width=True, type="primary"):
                if user == "admin" and pwd == "halal2026":
                    st.session_state.authenticated = True
                    st.rerun()
                else:
                    st.error("Invalid credentials.")
    st.stop()

def send_ntfy(topic, title, message):
    if topic.strip():
        try:
            requests.post("https://" + "ntfy.sh/" + topic.strip(), data=message.encode('utf-8'), headers={"Title": title})
        except:
            pass

with st.sidebar:
    st.markdown("### ◈ TERMINAL CONTROLS")
    if st.button("Sign Out", use_container_width=True):
        st.session_state.authenticated = False
        st.rerun()
    st.divider()
    exchange = st.selectbox("Exchange Feed", ["Binance", "KuCoin", "MEXC"])
    coins_input = st.text_area("Shariah Watchlist", value=HALAL_COINS_LIST, height=110)
    st.divider()
    st.caption("💸 Round-Trip Fee % per Exchange")
    f_bin = st.number_input("Binance Fee (%)", 0.0, 2.0, 0.20, 0.01)
    f_kuc = st.number_input("KuCoin Fee (%)", 0.0, 2.0, 0.20, 0.01)
    f_mex = st.number_input("MEXC Fee (%)", 0.0, 2.0, 0.00, 0.01)
    fee_map = {"Binance": f_bin, "KuCoin": f_kuc, "MEXC": f_mex}
    total_fee = fee_map[exchange] / 100

    target_t2_net = st.slider("Target 2 Net Profit (%)", 1.0, 6.0, 2.0, 0.2) / 100
    target_t1_net = target_t2_net * 0.70
    st.caption(f"T1 Safe: +{target_t1_net*100:.2f}%  |  T2 Full: +{target_t2_net*100:.2f}%")
    capital = st.number_input("Position Capital (USDT)", min_value=10.0, max_value=100000.0, value=100.0, step=10.0)
    st.divider()
    ntfy_topic = st.text_input("ntfy Alert Channel", placeholder="Enter topic name")
    auto_scan = st.checkbox("Auto-Scan (15m Cycle)", value=False)
    losses_today = st.number_input("Daily Stop-Loss Counter", min_value=0, max_value=5, value=0)

btc_safe, btc_status = check_btc_guard(exchange)
render_ticker(exchange, btc_status, target_t1_net, target_t2_net)
st.markdown(f"## ◈ Shariah Quant Terminal — `{exchange}`")

if losses_today >= 2:
    st.error("CIRCUIT BREAKER ACTIVE: 2 Stop-Losses recorded today. New entries suspended.")
    st.stop()

render_kpis(btc_status, target_t1_net, target_t2_net, capital, losses_today)
st.write("")
tab_scan, tab_sig, tab_paper, tab_perf = st.tabs(["▣ Live Market Scanner", "📋 Signals", "🧪 Practice Trading", "▣ Signal Tracker & Win-Rate Audit"])
