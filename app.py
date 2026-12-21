import streamlit as st
import requests
import pandas as pd
import time
import hmac
import random
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from engine import get_active_symbols, evaluate_btc_guard, analyze_coin, MODEL_VERSION
from ui_layout import HALAL_COINS_LIST, apply_theme, render_ticker, render_kpis
from helpers import fmt_price
from signal_card import render_signal_view
from paper_ui import render_paper_tab
import paper_store as ps
import relative_strength as rs
from rs_ui import render_rs_tab
from market_health import normalize_1h
from top_movers import render_top_movers_tab
from momentum_guard import apply_momentum_safeguards
from simple_view import render_simple_mode
from mobile_view import render_mobile_mode

st.set_page_config(page_title="Shariah Quant Terminal", page_icon="◈", layout="wide")
apply_theme()

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "login_attempts" not in st.session_state:
    st.session_state.login_attempts = 0
if "lock_until" not in st.session_state:
    st.session_state.lock_until = 0.0
if "last_signals" not in st.session_state:
    st.session_state.last_signals = []
if "rs_results" not in st.session_state:
    st.session_state.rs_results = []
if "last_scan_id" not in st.session_state:
    st.session_state.last_scan_id = ""
if "last_scan_counts" not in st.session_state:
    st.session_state.last_scan_counts = {"scanned": 0, "dead": 0, "new_listing": 0, "failed": 0}

def _verify_credentials(u_in, p_in):
    try:
        expected_u = str(st.secrets["APP_USER"])
        expected_p = str(st.secrets["APP_PASS"])
    except Exception:
        return None
    u_ok = hmac.compare_digest(str(u_in).encode("utf-8"), expected_u.encode("utf-8"))
    p_ok = hmac.compare_digest(str(p_in).encode("utf-8"), expected_p.encode("utf-8"))
    return bool(u_ok and p_ok)

if not st.session_state.authenticated:
    c1, c2, c3 = st.columns([1, 1.1, 1])
    with c2:
        with st.container(border=True):
            st.markdown("### ◈ SHARIAH QUANT TERMINAL")
            st.caption("Institutional Multi-Timeframe Scanner & Risk Engine")
            now_ts = time.time()
            if now_ts < st.session_state.lock_until:
                rem = int(st.session_state.lock_until - now_ts)
                st.error(f"Too many failed attempts. Locked for {rem}s.")
                st.stop()
            user = st.text_input("Operator ID")
            pwd = st.text_input("Access Key", type="password")
            if st.button("Sign In", use_container_width=True, type="primary"):
                res = _verify_credentials(user, pwd)
                if res is None:
                    st.error("APP_USER / APP_PASS missing in st.secrets.")
                elif res:
                    st.session_state.authenticated = True
                    st.session_state.login_attempts = 0
                    st.rerun()
                else:
                    st.session_state.login_attempts += 1
                    if st.session_state.login_attempts >= 5:
                        st.session_state.lock_until = time.time() + 300
                        st.session_state.login_attempts = 0
                        st.error("5 wrong tries. Locked for 5 minutes.")
                    else:
                        st.error(f"Invalid credentials ({st.session_state.login_attempts}/5).")
    st.stop()

def send_ntfy(topic, title, message):
    if topic.strip():
        try:
            requests.post("https://" + "ntfy.sh/" + topic.strip(), data=message.encode('utf-8'), headers={"Title": title})
        except:
            pass

def clean_cell(val):
    if val is None or str(val).strip() in ("", "None", "nan", "NaN"):
        return "—"
    return str(val)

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
    st.caption(f"T1: +{target_t1_net*100:.2f}%  |  T2: +{target_t2_net*100:.2f}%")
    capital = st.number_input("Position Capital (USDT)", min_value=10.0, max_value=100000.0, value=100.0, step=10.0)
    st.divider()
    ntfy_topic = st.text_input("ntfy Alert Channel", placeholder="Enter topic name")
    auto_scan = st.checkbox("Auto-Scan (15m Cycle)", value=False)
    losses_today = st.number_input("Daily Stop-Loss Counter", min_value=0, max_value=5, value=0)
    st.divider()
    _is_gs, _storage_label = ps.get_storage_status()
    if _is_gs:
        st.success(f"🟢 {_storage_label}")
    else:
        st.warning(f"🟡 {_storage_label}")

prev_btc_tier = ps.get_last_btc_tier()
btc_safe, btc_tier, btc_status, btc_metrics, btc_1h_df = evaluate_btc_guard(exchange, previous_tier=prev_btc_tier)
render_ticker(exchange, btc_status, target_t1_net, target_t2_net)

h_left, h_right = st.columns([2.5, 2.2])
with h_left:
    st.markdown(f"## ◈ Shariah Quant Terminal — `{exchange}`")
with h_right:
    ui_mode = st.radio(
        "View Mode",
        ["🖥️ Pro Terminal", "🌱 Simple Lite Mode", "📱 Mobile"],
        horizontal=True,
        label_visibility="collapsed",
        key="app_ui_mode"
    )

if losses_today >= 2:
    st.error("CIRCUIT BREAKER ACTIVE: 2 Stop-Losses recorded today. New entries suspended.")
    st.stop()

if ui_mode != "📱 Mobile":
    render_kpis(btc_status, target_t1_net, target_t2_net, capital, losses_today)
    st.write("")

def _can_show_entries(item_dict, override_active):
    if btc_tier == "TIER3_CRASH":
        return False
    if btc_tier == "BULLISH" and btc_safe:
        return True
    if not override_active:
        return False
    if btc_tier == "TIER2_SEVERE":
        return bool(item_dict.get("bearish_smart_ok"))
    return True

def _log_scan_batches(live_results, scan_id, override_used):
    batch_items = []
    actionable_list = [r for r in live_results if r["actionable"] and _can_show_entries(r, override_used)][:10]
    for tp in actionable_list:
        sig_source = "MOM" if tp.get("is_momentum") else "auto"
        batch_items.append((tp, sig_source))

    shadow_candidates = [r for r in live_results if int(r.get("score", 0)) >= 2 and not r.get("actionable")]
    shadow_candidates.sort(key=lambda x: (int(x.get("score", 0)), float(x.get("pct", 0))), reverse=True)
    for sh in shadow_candidates[:15]:
        batch_items.append((sh, "shadow"))

    if live_results:
        ctrl_sample = random.sample(live_results, min(10, len(live_results)))
        for ct in ctrl_sample:
            batch_items.append((ct, "CTRL"))

    ps.add_trades_batch(batch_items, capital, total_fee * 100, override_used=override_used, scan_id=scan_id)
    return actionable_list

def _execute_watchlist_scan(override_used=False):
    t0 = time.time()
    scan_id = f"{exchange}-{int(t0)}"
    raw_list = list(dict.fromkeys([c.strip().upper() for c in coins_input.split(",") if c.strip()]))
    active_map = get_active_symbols(exchange)
    scan_list = [c for c in raw_list if c in active_map] if active_map else raw_list

    results = []
    with st.spinner(f"Scanning {len(scan_list)} liquid Shariah pairs on {exchange}..."):
        with ThreadPoolExecutor(max_workers=16) as ex:
            futs = [
                ex.submit(
                    analyze_coin, c, exchange, btc_safe, total_fee,
                    target_t1_net, target_t2_net, capital, active_map.get(c, 0), btc_tier
                )
                for c in scan_list
            ]
            for f in as_completed(futs):
                res_item = f.result()
                if res_item:
                    res_item["scan_id"] = scan_id
                    res_item["btc_tier"] = btc_tier
                    if res_item.get('is_momentum'):
                        res_item = apply_momentum_safeguards(res_item, total_fee * 100, df_15m=res_item.get('m15_df'), rsi_15m=res_item.get('rsi_15m'))
                    results.append(res_item)

    dead_list = [r for r in results if r.get('dead') and r.get('status_type') == 'dead']
    new_list = [r for r in results if r.get('dead') and r.get('status_type') == 'new listing']
    failed_list = [r for r in results if r.get('dead') and r.get('status_type') == 'failed']
    live_results = [r for r in results if not r.get('dead')]

    live_results.sort(key=lambda x: (x.get('is_momentum', False), x['score'], x['pct'], x['q_vol']), reverse=True)
    st.session_state.last_signals = live_results
    st.session_state.last_dead = dead_list
    st.session_state.last_new_listing = new_list
    st.session_state.last_failed = failed_list
    st.session_state.last_scan_sec = round(time.time() - t0, 2)
    st.session_state.last_scan_id = scan_id
    st.session_state.last_scan_counts = {
        "scanned": len(live_results),
        "dead": len(dead_list),
        "new_listing": len(new_list),
        "failed": len(failed_list),
    }

    act_logged = _log_scan_batches(live_results, scan_id, override_used) if live_results else []
    ps.log_scan_summary({
        "scan_id": scan_id,
        "time": datetime.now(timezone.utc).isoformat(),
        "exchange": exchange,
        "model_version": MODEL_VERSION,
        "scan_source": "app",
        "btc_tier": btc_tier,
        "btc_24h_change": btc_metrics.get("btc_24h_change", ""),
        "btc_rsi_4h": btc_metrics.get("btc_rsi_4h", ""),
        "btc_adx_4h": btc_metrics.get("btc_adx_4h", ""),
        "btc_ema_state_1h": btc_metrics.get("btc_ema_state_1h", ""),
        "btc_ema_state_4h": btc_metrics.get("btc_ema_state_4h", ""),
        "scanned_count": len(live_results),
        "dead_count": len(dead_list),
        "new_listing_count": len(new_list),
        "failed_count": len(failed_list),
        "actionable_count": len(act_logged),
    })

    if live_results and btc_1h_df is not None and len(btc_1h_df) >= 61:
        btc_closed = normalize_1h(btc_1h_df.iloc[:-1])
        coin_frames = {r['symbol']: r['h1_closed'] for r in live_results if 'h1_closed' in r and len(r['h1_closed']) >= 60}
        st.session_state.rs_results = rs.scan(coin_frames, btc_closed)

override_btc = False
if btc_tier == "TIER3_CRASH":
    st.error("🔴 TIER 3 CRASH / LOCKED: شدید گراوٹ یا فیڈ بند ہونے کی وجہ سے تمام انٹریز مکمل بند ہیں (Override دستیاب نہیں)۔")
elif btc_tier == "TIER2_SEVERE":
    st.error("🟠 TIER 2 SEVERE BEARISH: مارکیٹ میں شدید مندی جاری ہے۔ Suggested capital: 50% in Tier 2 Bearish.")
    ov1 = st.checkbox("1) Override Tier 2 Bearish Guard (صرف مضبوط bearish_smart_ok کوائنز دکھائیں)", key="global_override_btc_t2_1")
    ov2 = st.checkbox("2) Confirm severe bearish risk (میں شدید مندی کے خطرے کی تصدیق کرتا ہوں)", key="global_override_btc_t2_2")
    override_btc = bool(ov1 and ov2)
elif btc_tier == "TIER1_MILD":
    st.warning("🟡 TIER 1 MILD BEARISH: بی ٹی سی ہلکا بیئرش ہے، انٹریز لاک ہیں۔")
    override_btc = st.checkbox("Override Tier 1 Bearish Guard & show entry prices anyway", key="global_override_btc")

if ui_mode == "📱 Mobile":
    if st.button(f"🔍 Scan ({exchange})", type="primary", use_container_width=True, key="mob_scan_btn") or auto_scan:
        _execute_watchlist_scan(override_used=(not btc_safe and override_btc))
        if auto_scan:
            time.sleep(900)
            st.rerun()

    watchlist_coins = [c.strip().upper() for c in coins_input.split(",") if c.strip()]
    render_mobile_mode(
        st.session_state.last_signals,
        st.session_state.rs_results,
        watchlist_coins,
        exchange_name=exchange,
        btc_bullish=btc_safe,
        btc_status=btc_status,
        capital=capital,
        fee_pct=total_fee * 100,
        t1_net=target_t1_net,
        t2_net=target_t2_net,
        override_btc=override_btc
    )
    st.stop()

if ui_mode == "🌱 Simple Lite Mode":
    if st.button(f"🔍 تازہ مارکیٹ اسکین چلائیں ({exchange})", type="primary", use_container_width=True, key="simple_scan_btn") or auto_scan:
        _execute_watchlist_scan(override_used=(not btc_safe and override_btc))
        if auto_scan:
            time.sleep(900)
            st.rerun()

    render_simple_mode(
        st.session_state.last_signals,
        exchange_name=exchange,
        btc_safe=btc_safe,
        btc_status=btc_status,
        capital=capital,
        fee_pct=total_fee * 100,
        override_btc=override_btc
    )
    st.stop()
tab_market, tab_trade, tab_tracker = st.tabs([
    "📡 Market Scanner", "🧪 Practice & Signals", "📊 Signal Tracker"
])

with tab_market:
    sc1, sc2 = st.columns([3.5, 1])
    search_coin = sc1.text_input("Quick Symbol Lookup", placeholder="Instant single-coin analysis (e.g., ALGO, SUI, NEAR)...", label_visibility="collapsed")
    if sc2.button("Analyze Symbol", use_container_width=True) and search_coin.strip():
        with st.spinner(f"Analyzing {search_coin.upper()}..."):
            s_res = analyze_coin(search_coin, exchange, btc_safe, total_fee, target_t1_net, target_t2_net, capital, btc_tier=btc_tier)
            if s_res and not s_res.get('dead'):
                if s_res.get('is_momentum'):
                    s_res = apply_momentum_safeguards(s_res, total_fee * 100, df_15m=s_res.get('m15_df'), rsi_15m=s_res.get('rsi_15m'))
                with st.container(border=True):
                    st.markdown(f"#### {s_res['display']} — {s_res['cap']}")
                    st.caption(f"Timeframes [RSI(14)]: {clean_cell(s_res.get('tf'))}")
                    if _can_show_entries(s_res, override_btc):
                        m1, m2, m3, m4 = st.columns(4)
                        m1.metric("Buy Entry", clean_cell(fmt_price(s_res['entry'])), f"{s_res['qty']:.2f} units")
                        m2.metric("Stop-Loss (SL)", clean_cell(fmt_price(s_res['sl'])), f"-{s_res['sl_pct']:.2f}%", delta_color="inverse")
                        m3.metric("Target 1 (T1)", clean_cell(fmt_price(s_res['tp1'])), f"price +{s_res['tp1_pct']:.2f}% | net +{s_res['tp1_net']:.2f}%")
                        m4.metric("Target 2 (T2)", clean_cell(fmt_price(s_res['tp2'])), f"price +{s_res['tp2_pct']:.2f}% | net +{s_res['tp2_net']:.2f}%")
                    else:
                        st.warning(f"🔒 Entries Locked ({btc_tier})")
                    st.caption(f"Est. Time: ~{s_res['est_h']}h (Alt: ~{s_res['est_hours_alt']}h)  |  Protocol: {clean_cell(s_res.get('note'))}")
            elif s_res and s_res.get('dead'):
                st.warning(f"💀 {search_coin.upper()}: {s_res['dead_reason']}.")
            else:
                st.warning(f"Symbol '{search_coin.upper()}' unavailable on {exchange}.")

    b_col1, b_col2 = st.columns([3.5, 1.5])
    run_clicked = b_col1.button(f"Run High-Speed Watchlist Scan ({exchange})", type="primary", use_container_width=True)
    compact_view = b_col2.toggle("📋 Compact View", value=True, help="صاف جدول (Coin, Score, Entry, SL, T1, T2)")

    if run_clicked or auto_scan:
        _execute_watchlist_scan(override_used=(not btc_safe and override_btc))

    sub_watch, sub_movers, sub_rs = st.tabs([
        "📋 Watchlist Scanner", "🚀 Top Movers", "🧭 BTC-Independent (RS)"
    ])

    with sub_watch:
        if st.session_state.last_signals or st.session_state.get("last_failed") or st.session_state.get("last_dead"):
            cnts = st.session_state.last_scan_counts
            live_results = st.session_state.last_signals
            dead_list = st.session_state.get("last_dead", [])
            new_list = st.session_state.get("last_new_listing", [])
            failed_list = st.session_state.get("last_failed", [])

            st.success(
                f"Completed in {st.session_state.get('last_scan_sec', 0)}s — "
                f"Scanned: {cnts['scanned']} | Dead: {cnts['dead']} | "
                f"New Listing: {cnts['new_listing']} | Failed: {cnts['failed']}"
            )

            if dead_list or new_list or failed_list:
                with st.expander(f"ℹ️ Excluded / Feed Status (Dead: {len(dead_list)} | New: {len(new_list)} | Failed: {len(failed_list)})"):
                    ex_rows = []
                    for d in dead_list:
                        ex_rows.append({"Coin": clean_cell(d.get('symbol')), "Type": "Dead", "Reason": clean_cell(d.get('dead_reason'))})
                    for d in new_list:
                        ex_rows.append({"Coin": clean_cell(d.get('symbol')), "Type": "New Listing", "Reason": clean_cell(d.get('dead_reason'))})
                    for d in failed_list:
                        ex_rows.append({"Coin": clean_cell(d.get('symbol')), "Type": "Failed", "Reason": clean_cell(d.get('dead_reason'))})
                    st.dataframe(pd.DataFrame(ex_rows), use_container_width=True, hide_index=True)

            top_signals = [r for r in live_results if r['actionable'] and _can_show_entries(r, override_btc)][:10]
            if top_signals:
                st.markdown(f"#### ◈ Actionable OCO Setups (Top {len(top_signals)})")
                for tp in top_signals:
                    sc = int(tp.get("score", 0))
                    if tp.get("is_momentum"):
                        disc = "🟡 ⚡ Momentum"
                    elif sc >= 5:
                        disc = "🟢 Optimal (5/5)"
                    elif sc == 4:
                        disc = "🔵 Strong (4/5)"
                    else:
                        disc = f"🟠 Watch ({sc}/5)"
                    trend_badge = " · 🟣 Strong trend (unvalidated)" if (tp.get("is_bull_runner") and sc >= 3) else ""

                    with st.container(border=True):
                        st.markdown(f"**{disc} — {tp['display']}**{trend_badge}  |  `{tp['cap']}`")
                        c_a, c_b, c_c, c_d = st.columns(4)
                        c_a.metric("Buy Entry", clean_cell(fmt_price(tp['entry'])), f"{tp['qty']:.2f} units")
                        c_b.metric("SL Trigger", clean_cell(fmt_price(tp['sl'])), f"-{tp['sl_pct']:.2f}%", delta_color="inverse")
                        c_c.metric("TP1 (T1)", clean_cell(fmt_price(tp['tp1'])), f"price +{tp['tp1_pct']:.2f}% | net +{tp['tp1_net']:.2f}%")
                        c_d.metric("TP2 (T2)", clean_cell(fmt_price(tp['tp2'])), f"price +{tp['tp2_pct']:.2f}% | net +{tp['tp2_net']:.2f}%")
                        st.caption(f"Est. Time: ~{tp['est_h']}h (Alt: ~{tp['est_hours_alt']}h)  |  {clean_cell(tp.get('note'))}")

            if auto_scan and run_clicked:
                time.sleep(900)
                st.rerun()
            liquid_results = [r for r in live_results if float(r.get('vol_ratio', 0) or 0) >= 1.0]
            low_vol_results = [r for r in live_results if float(r.get('vol_ratio', 0) or 0) < 1.0]

            rows = []
            for r in liquid_results:
                allow_row = _can_show_entries(r, override_btc) and (r['score'] >= 3 or r.get('is_momentum'))
                lock_msg = f"🔒 {btc_tier}" if not _can_show_entries(r, override_btc) else "— (<3/5)"
                entry_txt = clean_cell(fmt_price(r.get('entry'))) if allow_row else lock_msg
                sl_txt = f"{clean_cell(fmt_price(r.get('sl')))} (-{r.get('sl_pct', 0):.2f}%)" if allow_row else "—"
                t1_txt = f"{clean_cell(fmt_price(r.get('tp1')))} (net +{r.get('tp1_net', 0):.2f}%)" if allow_row else "—"
                t2_txt = f"{clean_cell(fmt_price(r.get('tp2')))} (net +{r.get('tp2_net', 0):.2f}%)" if allow_row else "—"

                if compact_view:
                    rows.append({
                        "Coin": clean_cell(r.get('symbol')),
                        "Score": f"{r.get('score', 0)}/5 ({r.get('score_pts', '—')})",
                        "Buy Entry": entry_txt,
                        "SL": sl_txt,
                        "T1": t1_txt,
                        "T2": t2_txt,
                    })
                else:
                    rows.append({
                        "Coin & Tech Score": clean_cell(r.get('display')),
                        "Tier & Trend (ADX)": clean_cell(r.get('cap')),
                        "Buy Entry": entry_txt,
                        "Stop-Loss (SL)": sl_txt,
                        "Target 1 (T1)": f"{clean_cell(fmt_price(r.get('tp1')))} (price +{r.get('tp1_pct', 0):.2f}% | net +{r.get('tp1_net', 0):.2f}%)" if allow_row else "—",
                        "Target 2 (T2)": f"{clean_cell(fmt_price(r.get('tp2')))} (price +{r.get('tp2_pct', 0):.2f}% | net +{r.get('tp2_net', 0):.2f}%)" if allow_row else "—",
                        "Est. Time": f"~{r.get('est_h', '—')}h (Alt:{r.get('est_hours_alt', '—')}h)",
                        "Timeframes [RSI(14)]": clean_cell(r.get('tf')),
                        "Risk Protocol": clean_cell(r.get('note'))
                    })

            if rows:
                st.dataframe(pd.DataFrame(rows).fillna("—"), use_container_width=True, hide_index=True)

            if low_vol_results:
                with st.expander(f"👁️ Watch Only — کم والیم والے سیٹ اپس ({len(low_vol_results)})"):
                    st.caption("ان کوائنز کا 15 منٹ کا والیوم اوسط سے کم ہے، اس لیے انٹری اور ٹارگٹ قیمتیں چھپا دی گئی ہیں۔")
                    watch_rows = []
                    for r in low_vol_results:
                        watch_rows.append({
                            "Coin": clean_cell(r.get('symbol')),
                            "Score": f"{r.get('score', 0)}/5 ({r.get('score_pts', '—')})",
                            "Trend": clean_cell(r.get('cap')),
                            "Vol Ratio": f"{r.get('vol_ratio', 0):.2f}x",
                            "Timeframes [RSI(14)]": clean_cell(r.get('tf')),
                            "Status": "Watch Only (Low Volume)"
                        })
                    st.dataframe(pd.DataFrame(watch_rows).fillna("—"), use_container_width=True, hide_index=True)
        elif not run_clicked:
            st.info("لائیو مارکیٹ اسکین چلانے کے لیے اوپر بٹن دبائیں۔")

    with sub_movers:
        watchlist_coins = [c.strip().upper() for c in coins_input.split(",") if c.strip()]
        render_top_movers_tab(
            watchlist_coins,
            exchange_name=exchange,
            btc_bearish=(not btc_safe),
            last_signals=st.session_state.last_signals,
            capital=capital,
            fee_pct=total_fee * 100,
            t1_net=target_t1_net,
            t2_net=target_t2_net
        )

    with sub_rs:
        render_rs_tab(st.session_state.rs_results, st.session_state.last_signals, capital, total_fee * 100, override_btc)

with tab_trade:
    render_paper_tab(st.session_state.last_signals, total_fee * 100, capital, override_btc)
    st.divider()
    with st.expander("📋 All Visual Signal Cards (تفصیلی سگنل کارڈز)"):
        render_signal_view(st.session_state.last_signals)

with tab_tracker:
    st.markdown("#### 📊 Signal Tracker (Auto, MOM, Shadow & Control)")
    if st.button("🔄 Audit Auto, Shadow & Control Signals Now", type="primary"):
        total_checked, all_errs = 0, []
        for s_flt in ["auto", "MOM", "MOM2", "shadow", "CTRL"]:
            n_c, errs_c = ps.refresh_open_trades(source_filter=s_flt)
            total_checked += n_c
            all_errs.extend(errs_c)
        st.success(f"Audited {total_checked} tracked signals across Auto, MOM, Shadow, and CTRL.")
        for e in all_errs:
            st.warning(e)

    all_df = ps.load()
    auto_df = all_df[all_df["source"].isin(["auto", "MOM", "MOM2", "shadow", "CTRL"])].copy()
    if not auto_df.empty:
        st.dataframe(auto_df[["opened_at", "exchange", "source", "btc_tier", "model_version", "eval_version", "passed_filters",
                              "filter_reason", "symbol", "tier", "score_pts", "t1_status", "t1_pnl_pct", "t2_status", "t2_pnl_pct"]].fillna("—"),
                     use_container_width=True, hide_index=True)
    else:
        st.info("ابھی کوئی آٹو یا کنٹرول سگنل ریکارڈ نہیں ہوا۔")



