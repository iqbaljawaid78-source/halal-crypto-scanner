import streamlit as st
import requests
import pandas as pd
import time
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from engine import get_active_symbols, check_btc_guard, analyze_coin, audit_signal

st.set_page_config(page_title="Shariah Quant Terminal", page_icon="◈", layout="wide")

st.markdown("""
<style>
@import url('https://googleapis.com');

html, body, [class*="css"] {
    font-family: 'Plus Jakarta Sans', sans-serif !important;
}
code, .mono {
    font-family: 'JetBrains Mono', monospace !important;
}
.ticker-wrap {
    width: 100%;
    overflow: hidden;
    background: linear-gradient(90deg, #0f172a 0%, #1e293b 50%, #0f172a 100%);
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 10px 0;
    margin-bottom: 18px;
}
.ticker-move {
    display: inline-block;
    white-space: nowrap;
    animation: ticker 28s linear infinite;
    color: #e2e8f0;
    font-size: 13.5px;
    font-weight: 500;
    letter-spacing: 0.3px;
}
.ticker-move:hover { animation-play-state: paused; }
@keyframes ticker {
    0% { transform: translateX(100%); }
    100% { transform: translateX(-100%); }
}
.kpi-box {
    background: #111827;
    border: 1px solid #1f2937;
    border-radius: 10px;
    padding: 14px 18px;
}
.kpi-label { color: #9ca3af; font-size: 12px; text-transform: uppercase; letter-spacing: 0.6px; }
.kpi-val { color: #f8fafc; font-size: 19px; font-weight: 700; margin-top: 4px; }
</style>
""", unsafe_allow_html=True)

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "signal_log" not in st.session_state:
    st.session_state.signal_log = []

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

HALAL_COINS_LIST = (
    "BTC, BNB, EPS, REEF, DF, UNI, COTI, TROY, REN, S, BURGER, CTSI, AION, BEL, UMA, "
    "PERL, FLM, RUNE, ERN, FRONT, GRT, BLZ, LPT, AUDIO, LAZIO, POL, POLY, ICX, MASK, "
    "AMPL, MITH, AXS, SLP, ONG, ONT, NBS, NKN, KEY, PNT, ETH, ETC, LTC, ALGO, DASH, "
    "UFT, CVC, HTR, POLC, ICP, CAKE, MBOX, ATOM, MANA, SAND, POLS, MTL, TKO, PHA, MDX, "
    "FLOW, CKB, AUCTION, UTK, FET, FIS, DOCK, VOXEL, DOT, DOGE, LSK, 1INCH, KP3R, XEM, "
    "ILV, VANRY, JOE, OM, WAN, ACA, ACH, PENDLE, ID, BAR, FIDA, ADA, ADX, AERGO, AGLD, "
    "ALICE, ALPINE, AMB, AMP, ANKR, ANT, APE, API3, APT, ARB, ARDR, ARKM, SOL, BCH, WIN, "
    "DATA, SYS, CYBER, WOO, MC, PYR, TORN, CHZ, QI, INJ, ARPA, AR, ASTR, AST, ATA, AVA, "
    "AVAX, ARK, BAKE, BAL, BAND, BAT, BETH, BICO, BIDR, BIFI, BNX, STORJ, EDU, EGLD, XRP, "
    "TRX, HBAR, OAX, NEAR, C98, VET, LUNA, LUNC, IQ, LOOM, GFT, LTO, IMX, BSW, BTS, BTT, "
    "CELO, CELR, CFX, OP, SUI, TRB, GALA, NTRN, CHR, CLV, COS, CRV, CTK, CTXC, DAR, DCR, "
    "DEGO, DENT, DEXE, DGB, DIA, DODO, DREP, DUSK, ELF, ENJ, ENS, EOS, EPX, OGN, FARM, "
    "FIL, FIO, FIRO, FLOKI, FLUX, LBR, PYTH, CLORE, FRAX, GLM, GLMR, GMT, GST, LINA, "
    "GNO, GTC, HFT, HIGH, SNX, JASMY, IOTA, ORN, VRA, HIVE, HOOK, HOT, IDEX, IDRT, IOST, "
    "IRIS, IOTX, ACE, SATOX, ZIG, JST, JTO, KAVA"
)

def fmt_p(val):
    return f"${val:.6f}".rstrip('0').rstrip('.') if val < 1 else f"${val:.4f}".rstrip('0').rstrip('.')

with st.sidebar:
    st.markdown("### ◈ TERMINAL CONTROLS")
    if st.button("Sign Out", use_container_width=True):
        st.session_state.authenticated = False
        st.rerun()
    st.divider()
    exchange = st.selectbox("Exchange Feed", ["Binance", "KuCoin", "MEXC"])
    coins_input = st.text_area("Shariah Watchlist", value=HALAL_COINS_LIST, height=120)
    st.divider()
    fee_type = st.radio("Round-Trip Fee", ["Standard (0.20%)", "BNB/VIP (0.15%)"])
    total_fee = 0.0020 if "0.20%" in fee_type else 0.0015
    target_t2_net = st.slider("Target 2 Net Profit (%)", 1.0, 6.0, 2.0, 0.2) / 100
    target_t1_net = target_t2_net * 0.70
    st.caption(f"T1 Safe: +{target_t1_net*100:.2f}%  |  T2 Full: +{target_t2_net*100:.2f}%")
    capital = st.number_input("Position Capital (USDT)", min_value=10.0, max_value=100000.0, value=100.0, step=10.0)
    st.divider()
    ntfy_topic = st.text_input("ntfy Alert Channel", placeholder="Enter topic name")
    auto_scan = st.checkbox("Auto-Scan (15m Cycle)", value=False)
        losses_today = st.number_input("Daily Stop-Loss Counter", min_value=0, max_value=5, value=0)

def send_ntfy(topic, title, message):
    if topic.strip():
        try:
            requests.post("https://" + "ntfy.sh/" + topic.strip(), data=message.encode('utf-8'), headers={"Title": title})
        except:
            pass

btc_safe, btc_status = check_btc_guard(exchange)
ticker_text = (
    f"◈ EXCHANGE: {exchange.upper()}   |   "
    f"◈ BTC MARKET GUARD: {btc_status}   |   "
    f"◈ RISK PROTOCOL: MAX 1.5% ATR STOP-LOSS & BREAKEVEN AT +1.0%   |   "
    f"◈ TARGETS: T1 +{target_t1_net*100:.2f}% / T2 +{target_t2_net*100:.2f}% NET   |   "
    f"◈ EXECUTION MODE: SPOT ONLY (SHARIAH FILTERED)"
)
st.markdown(f"<div class='ticker-wrap'><div class='ticker-move'>{ticker_text}</div></div>", unsafe_allow_html=True)

st.markdown(f"## ◈ Shariah Quant Terminal — `{exchange}`")

if losses_today >= 2:
    st.error("CIRCUIT BREAKER ACTIVE: 2 Stop-Losses recorded today. New entries suspended for capital protection.")
    st.stop()

k1, k2, k3 = st.columns(3)
with k1:
    st.markdown(f"<div class='kpi-box'><div class='kpi-label'>BTC Market Guard</div><div class='kpi-val'>{btc_status}</div></div>", unsafe_allow_html=True)
with k2:
    st.markdown(f"<div class='kpi-box'><div class='kpi-label'>Net Profit Targets</div><div class='kpi-val'>T1: +{target_t1_net*100:.2f}% &nbsp;|&nbsp; T2: +{target_t2_net*100:.2f}%</div></div>", unsafe_allow_html=True)
with k3:
    st.markdown(f"<div class='kpi-box'><div class='kpi-label'>Capital & Daily Risk</div><div class='kpi-val'>${capital:.0f} USDT &nbsp;|&nbsp; SL: {losses_today}/2</div></div>", unsafe_allow_html=True)

st.write("")
tab_scan, tab_perf = st.tabs(["▣ Live Market Scanner", "▣ Signal Tracker & Win-Rate Audit"])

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
                    m1.metric("Buy Entry", fmt_p(s_res['entry']), f"{s_res['qty']:.2f} units")
                    m2.metric("Stop-Loss (SL)", fmt_p(s_res['sl']), f"-{s_res['sl_pct']:.2f}%", delta_color="inverse")
                    m3.metric("Target 1 (T1)", fmt_p(s_res['tp1']), f"+{s_res['tp1_pct']:.2f}%")
                    m4.metric("Target 2 (T2)", fmt_p(s_res['tp2']), f"+{s_res['tp2_pct']:.2f}%")
                    st.caption(f"Est. Duration: ~{s_res['est_h']} hrs  |  Protocol: {s_res['note']}")
            else:
                st.warning(f"Symbol '{search_coin.upper()}' unavailable on {exchange}.")

    st.divider()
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
            st.success(f"Completed: {len(results)} liquid pairs scanned in {round(time.time()-t0, 2)}s")

            top_signals = [r for r in results if r['score'] >= 4 and btc_safe]
            if top_signals:
                st.markdown("#### ◈ Actionable OCO Trade Setups")
                for tp in top_signals:
                    if not any(x['coin'] == tp['coin'] and abs(x['ts'] - tp['ts']) < 3600000 for x in st.session_state.signal_log):
                        st.session_state.signal_log.append({
                            "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
                            "exch": exchange, "coin": tp['coin'], "score": tp['display'],
                            "entry": tp['entry'], "sl": tp['sl'], "tp1": tp['tp1'], "tp2": tp['tp2'],
                            "ts": tp['ts'], "status": "Pending"
                        })
                    with st.container(border=True):
                        st.markdown(f"**{tp['display']}**  —  `{tp['cap']}`")
                        c_a, c_b, c_c, c_d = st.columns(4)
                        c_a.metric("Buy Entry", fmt_p(tp['entry']), f"{tp['qty']:.2f} units")
                        c_b.metric("SL Trigger", fmt_p(tp['sl']), f"-{tp['sl_pct']:.2f}%", delta_color="inverse")
                        c_c.metric("TP1 (Safe)", fmt_p(tp['tp1']), f"+{tp['tp1_pct']:.2f}%")
                        c_d.metric("TP2 (Full)", fmt_p(tp['tp2']), f"+{tp['tp2_pct']:.2f}%")
                        st.caption(f"Est. Time: ~{tp['est_h']} hrs  |  {tp['note']}  |  Auto-logged to Tracker")
                    if ntfy_topic:
                        send_ntfy(ntfy_topic, f"Quant Signal: {tp['coin']}", f"{tp['display']} ({exchange})\nEntry: {fmt_p(tp['entry'])}\nSL: {fmt_p(tp['sl'])}\nTP1: {fmt_p(tp['tp1'])}\nTP2: {fmt_p(tp['tp2'])}")

            rows = []
            for r in results:
                rows.append({
                    "Coin & Breakout %": r['display'],
                    "Tier & Trend (ADX)": r['cap'],
                    "Buy Entry": fmt_p(r['entry']),
                    "Stop-Loss (SL)": f"{fmt_p(r['sl'])} (-{r['sl_pct']:.2f}%)",
                    "Target 1 (T1)": f"{fmt_p(r['tp1'])} (+{r['tp1_pct']:.2f}%)",
                    "Target 2 (T2)": f"{fmt_p(r['tp2'])} (+{r['tp2_pct']:.2f}%)",
                    "Est. Time": f"~{r['est_h']}h",
                    "Timeframes [RSI(14)]": r['tf'],
                    "Risk Protocol": r['note']
                })
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.warning("No active feed data returned.")

        if auto_scan:
            time.sleep(900)
            st.rerun()

with tab_perf:
    st.markdown("#### ▣ Live Signal Audit & Model Accuracy")
    st.caption("All 4/5 and 5/5 setups are logged automatically. Click below to audit actual market candles against Entry, SL, TP1, and TP2.")

    if st.button("Audit Live Market Results Now", type="primary"):
        for item in st.session_state.signal_log:
            status, curr_p = audit_signal(item)
            item['status'] = status
            item['current'] = fmt_p(curr_p) if curr_p > 0 else "-"

    if st.session_state.signal_log:
        logs = st.session_state.signal_log
        total_s = len(logs)
        wins = sum(1 for x in logs if "Win" in x['status'])
        losses = sum(1 for x in logs if "Loss" in x['status'])
        closed = wins + losses
        win_rate = round((wins / closed) * 100, 1) if closed > 0 else 0.0

        p1, p2, p3, p4 = st.columns(4)
        p1.metric("Total Signals Logged", total_s)
        p2.metric("Wins (TP1 / TP2 Hit)", wins)
        p3.metric("Losses (SL Hit)", losses)
        p4.metric("Verified Win-Rate", f"{win_rate}%")

        audit_df = pd.DataFrame([{
            "Time": x['time'], "Exchange": x['exch'], "Signal": x['score'],
            "Entry": fmt_p(x['entry']), "SL": fmt_p(x['sl']),
            "TP1": fmt_p(x['tp1']), "TP2": fmt_p(x['tp2']),
            "Current": x.get('current', '-'), "Outcome": x['status']
        } for x in reversed(logs)])
        st.dataframe(audit_df, use_container_width=True, hide_index=True)

        if st.button("Clear Audit Log"):
            st.session_state.signal_log = []
            st.rerun()
    else:
        st.info("No signals logged yet. Run a scan in the first tab—any 4/5 or 5/5 setup will automatically appear here for live performance tracking.")
