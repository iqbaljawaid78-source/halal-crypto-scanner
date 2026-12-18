import streamlit as st
import requests
import pandas as pd
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from engine import get_active_symbols, check_btc_guard, analyze_coin
from ui_layout import HALAL_COINS_LIST, apply_theme, render_ticker, render_kpis
from helpers import fmt_price
from signal_card import render_signal_view
from paper_ui import render_paper_tab
import paper_store as ps
import relative_strength as rs
from rs_ui import render_rs_tab

st.set_page_config(page_title="Shariah Quant Terminal", page_icon="◈", layout="wide")
apply_theme()

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "last_signals" not in st.session_state:
    st.session_state.last_signals = []
if "rs_results" not in st.session_state:
    st.session_state.rs_results = []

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

btc_safe, btc_status, btc_1h_df = check_btc_guard(exchange)
render_ticker(exchange, btc_status, target_t1_net, target_t2_net)
st.markdown(f"## ◈ Shariah Quant Terminal — `{exchange}`")

if losses_today >= 2:
    st.error("CIRCUIT BREAKER ACTIVE: 2 Stop-Losses recorded today. New entries suspended.")
    st.stop()

render_kpis(btc_status, target_t1_net, target_t2_net, capital, losses_today)
st.write("")
tab_scan, tab_sig, tab_rs, tab_paper, tab_perf = st.tabs([
    "▣ Live Market Scanner", "📋 Signals", "🧭 BTC-Independent Strength",
    "🧪 Practice Trading", "▣ Signal Tracker & Win-Rate Audit"
])

with tab_scan:
    sc1, sc2 = st.columns([3.5, 1])
    search_coin = sc1.text_input("Quick Symbol Lookup", placeholder="Instant single-coin analysis (e.g., ALGO, SUI, NEAR)...", label_visibility="collapsed")
    if sc2.button("Analyze Symbol", use_container_width=True) and search_coin.strip():
        with st.spinner(f"Analyzing {search_coin.upper()}..."):
            s_res = analyze_coin(search_coin, exchange, btc_safe, total_fee, target_t1_net, target_t2_net, capital)
            if s_res:
                with st.container(border=True):
                    st.markdown(f"#### {s_res['display']} — {s_res['cap']}")
                    st.caption(f"Timeframes [RSI(14)]: {s_res['tf']}")
                    m1, m2, m3, m4 = st.columns(4)
                    m1.metric("Buy Entry", fmt_price(s_res['entry']), f"{s_res['qty']:.2f} units")
                    m2.metric("Stop-Loss (SL)", fmt_price(s_res['sl']), f"-{s_res['sl_pct']:.2f}%", delta_color="inverse")
                    m3.metric("Target 1 (T1)", fmt_price(s_res['tp1']), f"price +{s_res['tp1_pct']:.2f}% | net +{s_res['tp1_net']:.2f}%")
                    m4.metric("Target 2 (T2)", fmt_price(s_res['tp2']), f"price +{s_res['tp2_pct']:.2f}% | net +{s_res['tp2_net']:.2f}%")
                    st.caption(f"Est. Time: ~{s_res['est_h']}h (Alt: ~{s_res['est_hours_alt']}h)  |  Protocol: {s_res['note']}")
            else:
                st.warning(f"Symbol '{search_coin.upper()}' unavailable on {exchange}.")

    st.divider()
    override_btc = False
    if not btc_safe:
        st.warning("⚠️ BTC Guard is BEARISH: Trade entries are locked to protect capital.")
        override_btc = st.checkbox("Override BTC Guard & show entry prices anyway (At your own risk)")

    if st.button(f"Run High-Speed Watchlist Scan ({exchange})", type="primary", use_container_width=True) or auto_scan:
        t0 = time.time()
        raw_list = list(dict.fromkeys([c.strip().upper() for c in coins_input.split(",") if c.strip()]))
        active_map = get_active_symbols(exchange)
        scan_list = [c for c in raw_list if c in active_map] if active_map else raw_list

        results = []
        with st.spinner(f"Scanning {len(scan_list)} liquid Shariah pairs on {exchange}..."):
            with ThreadPoolExecutor(max_workers=16) as ex:
                futs = [ex.submit(analyze_coin, c, exchange, btc_safe, total_fee, target_t1_net, target_t2_net, capital, active_map.get(c, 0)) for c in scan_list]
                for f in as_completed(futs):
                    if f.result():
                        results.append(f.result())

        if results:
            results.sort(key=lambda x: (x['score'], x['pct'], x['q_vol']), reverse=True)
            st.session_state.last_signals = results

            # پہلے سے ڈاؤن لوڈ شدہ بند 1h کینڈلز سے Relative Strength اسکین (کوئی اضافی API کال نہیں)
            if btc_1h_df is not None and len(btc_1h_df) >= 61:
                btc_closed = btc_1h_df.iloc[:-1][['close', 'vol']].rename(columns={'vol': 'volume'})
                coin_frames = {r['symbol']: r['h1_closed'] for r in results if 'h1_closed' in r and len(r['h1_closed']) >= 60}
                st.session_state.rs_results = rs.scan(coin_frames, btc_closed)

            st.success(f"Completed: {len(results)} liquid pairs scanned in {round(time.time()-t0, 2)}s (v2 Closed-Candles)")

            top_signals = [r for r in results if r['actionable'] and (btc_safe or override_btc)]
            if top_signals:
                st.markdown("#### ◈ Actionable OCO Trade Setups")
                for tp in top_signals:
                    ps.add_trade(tp, capital, total_fee * 100, override_used=(not btc_safe), source="auto")
                    with st.container(border=True):
                        st.markdown(f"**{tp['display']}**  —  `{tp['cap']}`")
                        c_a, c_b, c_c, c_d = st.columns(4)
                        c_a.metric("Buy Entry", fmt_price(tp['entry']), f"{tp['qty']:.2f} units")
                        c_b.metric("SL Trigger", fmt_price(tp['sl']), f"-{tp['sl_pct']:.2f}%", delta_color="inverse")
                        c_c.metric("TP1 (Safe)", fmt_price(tp['tp1']), f"price +{tp['tp1_pct']:.2f}% | net +{tp['tp1_net']:.2f}%")
                        c_d.metric("TP2 (Full)", fmt_price(tp['tp2']), f"price +{tp['tp2_pct']:.2f}% | net +{tp['tp2_net']:.2f}%")
                        st.caption(f"Est. Time: ~{tp['est_h']}h (Alt: ~{tp['est_hours_alt']}h)  |  {tp['note']}  |  Auto-logged (source='auto')")
                    if ntfy_topic and btc_safe:
                        send_ntfy(ntfy_topic, f"Quant Signal: {tp['coin']}", f"{tp['display']} ({exchange})\nEntry: {fmt_price(tp['entry'])}\nSL: {fmt_price(tp['sl'])}\nTP1: {fmt_price(tp['tp1'])}\nTP2: {fmt_price(tp['tp2'])}")

            show_levels = btc_safe or override_btc
            rows = []
            for r in results:
                allow_row = show_levels and (r['score'] >= 3)
                rows.append({
                    "Coin & Tech Score": r['display'],
                    "Tier & Trend (ADX)": r['cap'],
                    "Buy Entry": fmt_price(r['entry']) if allow_row else ("🔒 BTC Bearish" if not show_levels else "— (<3/5)"),
                    "Stop-Loss (SL)": f"{fmt_price(r['sl'])} (-{r['sl_pct']:.2f}%)" if allow_row else "—",
                    "Target 1 (T1)": f"{fmt_price(r['tp1'])} (price +{r['tp1_pct']:.2f}% | net +{r['tp1_net']:.2f}%)" if allow_row else "—",
                    "Target 2 (T2)": f"{fmt_price(r['tp2'])} (price +{r['tp2_pct']:.2f}% | net +{r['tp2_net']:.2f}%)" if allow_row else "—",
                    "Est. Time": f"~{r['est_h']}h (Alt:{r['est_hours_alt']}h)",
                    "Timeframes [RSI(14)]": r['tf'],
                    "Risk Protocol": r['note']
                })
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.warning("No active feed data returned.")

        if auto_scan:
            time.sleep(900)
            st.rerun()

with tab_sig:
    render_signal_view(st.session_state.last_signals)

with tab_rs:
    render_rs_tab(st.session_state.rs_results, st.session_state.last_signals, capital, total_fee * 100, override_btc)

with tab_paper:
    render_paper_tab(st.session_state.last_signals, total_fee * 100, capital, override_btc)

with tab_perf:
    st.markdown("#### ▣ Signal Tracker (Auto-Logged Setups — Dual T1/T2 Audit)")
    st.caption("Uses the exact same 5m conservative engine as Practice Trading (`source='auto'`, 4h duplicate guard).")
    if st.button("🔄 Audit Auto-Logged Signals Now", type="primary"):
        n, errs = ps.refresh_open_trades(source_filter="auto")
        st.success(f"Audited {n} auto-logged signals.")
        for e in errs:
            st.error(e)

    all_df = ps.load()
    auto_df = all_df[all_df["source"] == "auto"].copy()
    if not auto_df.empty:
        for col in ["t1_pnl_pct", "t2_pnl_pct"]:
            auto_df[col] = pd.to_numeric(auto_df[col], errors="coerce")
        clean_auto = auto_df[auto_df["override"] == "OFF"]
        closed_auto = clean_auto[clean_auto["status"].isin(["TP", "SL", "EXPIRED"])]
        w1 = closed_auto[closed_auto["t1_pnl_pct"] > 0]
        w2 = closed_auto[closed_auto["t2_pnl_pct"] > 0]
        tot_c = len(closed_auto)

        p1, p2, p3, p4 = st.columns(4)
        p1.metric("Auto Signals (Clean)", len(clean_auto), f"Override: {len(auto_df) - len(clean_auto)}")
        p2.metric("Closed Clean Signals", tot_c)
        p3.metric("T1 Clean Win-Rate", f"{round(len(w1)/tot_c*100, 1) if tot_c else 0.0}%")
        p4.metric("T2 Clean Win-Rate", f"{round(len(w2)/tot_c*100, 1) if tot_c else 0.0}%")

        st.dataframe(auto_df[["opened_at", "exchange", "model_version", "override", "symbol", "tier",
                              "score_pts", "t1_status", "t1_pnl_pct", "t2_status", "t2_pnl_pct",
                              "est_hours", "est_hours_alt", "t2_hit_h"]],
                     use_container_width=True, hide_index=True)
    else:
        st.info("No auto-logged signals yet. Whenever an actionable 4/5 or 5/5 setup appears during a scan, it will automatically log here.")

