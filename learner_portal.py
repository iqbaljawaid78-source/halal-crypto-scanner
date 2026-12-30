import altair as alt
import pandas as pd
import streamlit as st
from plans_config import EDUCATIONAL_DISCLAIMER, PLANS_CONFIG, get_plan_rules
from ui_layout import HALAL_COINS_LIST
from engine import evaluate_btc_guard
from user_auth import update_customer_plan_or_status, change_customer_password
from academy_signals import render_educational_signals_tab
from spot_sim import (
    get_live_spot_price,
    get_spot_chart_df,
    get_user_portfolio,
    place_buy_order,
    place_sell_order,
    sync_open_sim_orders,
    cancel_sim_order,
)

def _get_portal_css(theme_mode="Dark"):
    is_light = str(theme_mode).strip().lower() == "light"
    bg_override = """
        .stApp, [data-testid="stAppViewContainer"], [data-testid="stHeader"] {
            background-color: #f8fafc !important;
            color: #0f172a !important;
        }
        .stMarkdown, .stText, p, label, h1, h2, h3, h4, h5, span {
            color: #0f172a !important;
        }
        [data-testid="stMetricValue"] { color: #0f172a !important; }
    """ if is_light else ""

    return f"""
    <style>
    [data-testid="stToolbar"], [data-testid="stHeaderActionElements"], [data-testid="manage-app-button"],
    [data-testid="stStatusWidget"], .stAppDeployButton, div[class*="viewerBadge"],
    a[href*="share.streamlit.io"], #MainMenu, footer {{
        display: none !important;
        visibility: hidden !important;
        opacity: 0 !important;
        pointer-events: none !important;
    }}
    {bg_override}
    .acad-banner {{
        background: linear-gradient(135deg, #090d16 0%, #17153b 55%, #0f172a 100%);
        border: 1px solid rgba(212, 175, 55, 0.55);
        border-radius: 14px;
        padding: 16px 22px;
        margin-bottom: 10px;
        box-shadow: 0 8px 24px rgba(0, 0, 0, 0.45);
    }}
    .acad-banner-title {{
        font-size: 1.45rem;
        font-weight: 800;
        background: linear-gradient(90deg, #fde047, #d4af37, #fef08a);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin: 0;
    }}
    .acad-banner-sub {{
        color: #cbd5e1 !important;
        font-size: 0.88rem;
        margin-top: 4px;
    }}
    .neon-btc-box {{
        background: #050811;
        border-radius: 12px;
        padding: 14px 20px;
        margin-bottom: 12px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        font-family: 'Courier New', monospace;
        letter-spacing: 0.6px;
    }}
    .neon-green {{
        border: 1.5px solid #10b981;
        box-shadow: 0 0 14px rgba(16, 185, 129, 0.55), inset 0 0 10px rgba(16, 185, 129, 0.2);
        color: #34d399 !important;
    }}
    .neon-amber {{
        border: 1.5px solid #f59e0b;
        box-shadow: 0 0 14px rgba(245, 158, 11, 0.55), inset 0 0 10px rgba(245, 158, 11, 0.2);
        color: #fbbf24 !important;
    }}
    .neon-red {{
        border: 1.5px solid #ef4444;
        box-shadow: 0 0 14px rgba(239, 68, 68, 0.6), inset 0 0 10px rgba(239, 68, 68, 0.25);
        color: #f87171 !important;
    }}
    .acad-disc {{
        background: rgba(15, 23, 42, 0.9);
        border: 1px solid rgba(148, 163, 184, 0.25);
        border-left: 3px solid #d4af37;
        border-radius: 8px;
        padding: 8px 14px;
        font-size: 0.78rem;
        color: #cbd5e1 !important;
        margin-bottom: 14px;
    }}
    </style>
    """
def _render_candlestick_chart(chart_df, symbol, exchange, tf_sel):
    df_c = chart_df.copy()
    df_c["Color"] = df_c.apply(lambda r: "#10b981" if r["Close"] >= r["Open"] else "#ef4444", axis=1)
    y_min = float(df_c["Low"].min()) * 0.9985
    y_max = float(df_c["High"].max()) * 1.0015

    base = alt.Chart(df_c).encode(
        x=alt.X("Time:N", axis=alt.Axis(labelAngle=-45, labelOverlap=True, title=None)),
        color=alt.Color("Color:N", scale=None, legend=None),
        tooltip=["Time", "Open", "High", "Low", "Close", "Volume"],
    )
    wick = base.mark_rule(size=1.5).encode(
        y=alt.Y("Low:Q", scale=alt.Scale(domain=[y_min, y_max]), title="Price (USDT)"),
        y2="High:Q",
    )
    body = base.mark_bar(size=7).encode(
        y="Open:Q",
        y2="Close:Q",
    )
    chart = (wick + body).properties(height=280, title=f"{symbol}/USDT ({exchange} · {tf_sel} Candlestick Chart)").interactive()
    st.altair_chart(chart, use_container_width=True)

def _render_candle_entry_lesson(chart_df, symbol):
    if chart_df is None or len(chart_df) < 10:
        return
    last_row = chart_df.iloc[-1]
    prev_row = chart_df.iloc[-2]
    ema10 = float(chart_df["Close"].tail(10).mean())
    last_c = float(last_row["Close"])
    last_o = float(last_row["Open"])
    prev_h = float(prev_row["High"])
    is_green = last_c >= last_o
    above_ema = last_c > ema10
    broke_prev = last_c > prev_h

    if is_green and above_ema and broke_prev:
        st.success(
            f"🟢 **Candle Structure Lesson ({symbol}): READY FOR PRACTICE ENTRY** — "
            f"The latest candle closed green above the 10-candle average (${ema10:,.5f}) and cleared the prior candle high (${prev_h:,.5f}). "
            f"**Profit Discipline Rule:** Aim to secure **1% to 2% net profit** via a Limit Sell order rather than waiting for unrealistic spikes."
        )
    elif is_green and above_ema:
        st.info(
            f"🟡 **Candle Structure Lesson ({symbol}): CONSTRUCTIVE — WAIT FOR BREAKOUT** — "
            f"Price is holding above its short-term moving average (${ema10:,.5f}), but has not yet broken the previous candle high (${prev_h:,.5f}). "
            f"**Academy Tip:** Let the candle confirm strength, and always target a disciplined **1%–2% profit** exit."
        )
    else:
        st.warning(
            f"🔴 **Candle Structure Lesson ({symbol}): NOT READY — PATIENCE ADVISED** — "
            f"Price is currently below short-term momentum (${ema10:,.5f}) or showing a red pullback candle. "
            f"**Academy Tip:** Avoid catching falling candles; wait for a green reversal close and stick to **1%–2% disciplined targets**."
        )

def render_learner_portal(user_info):
    if "acad_theme" not in st.session_state:
        st.session_state["acad_theme"] = "Dark"
    if "sim_default_amt" not in st.session_state:
        st.session_state["sim_default_amt"] = 50.0
    if "sim_chart_tf" not in st.session_state:
        st.session_state["sim_chart_tf"] = "1h"

    st.markdown(_get_portal_css(st.session_state["acad_theme"]), unsafe_allow_html=True)

    uname = str(user_info.get("username", "")).strip().lower()
    plan_code = str(user_info.get("plan", "FREE")).strip().upper()
    rules = get_plan_rules(plan_code)
    days_left = int(user_info.get("days_left", 0))

    filled_now = sync_open_sim_orders(uname)
    if filled_now > 0:
        st.success(f"🔔 {filled_now} of your open Limit/Stop-Loss practice orders just filled at live market price!")

    usdt_avail, locked_usdt, holdings, u_orders = get_user_portfolio(uname)

    h1, h2, h3 = st.columns([4, 1, 1])
    with h1:
        st.markdown(
            f"""
            <div class="acad-banner">
                <div class="acad-banner-title">◈ SHARIAH SPOT TRADING ACADEMY</div>
                <div class="acad-banner-sub">Learner: <strong>{user_info.get('full_name', uname)}</strong> · Active Plan: <span style="color:#facc15;font-weight:700;">{rules['label']}</span></div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with h2:
        st.write("")
        if st.button("🔄 Refresh Prices", key="learner_sync_btn", use_container_width=True):
            st.rerun()
    with h3:
        st.write("")
        if st.button("🚪 Sign Out", key="learner_logout_btn", use_container_width=True):
            st.session_state["auth_role"] = None
            st.session_state["learner_user"] = None
            st.rerun()

    btc_safe, btc_tier, btc_status, btc_metrics, _ = evaluate_btc_guard("Binance")
    btc_24h = btc_metrics.get("btc_24h_change", 0.0)
    btc_live = get_live_spot_price("BTC", "Binance")
    neon_cls = "neon-green" if btc_tier == "BULLISH" else ("neon-red" if btc_tier == "TIER3_CRASH" else "neon-amber")
    neon_dot = "🟢" if btc_tier == "BULLISH" else ("🚨" if btc_tier == "TIER3_CRASH" else "🟡")
    st.markdown(
        f"""
        <div class="neon-btc-box {neon_cls}">
            <div>{neon_dot} <strong>BTC DIGITAL PULSE:</strong> {btc_status}</div>
            <div>BTC/USDT: <strong>${btc_live:,.2f}</strong> ({btc_24h:+.2f}% 24h)</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(f'<div class="acad-disc">{EDUCATIONAL_DISCLAIMER}</div>', unsafe_allow_html=True)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("💰 Available Practice USDT", f"${usdt_avail:,.2f}", f"Locked in Orders: ${locked_usdt:,.2f}")
    m2.metric("📦 Subscription Tier", rules["price_label"], f"{days_left} days left")
    m3.metric("🏦 Exchange Feeds", ", ".join(rules["exchanges"]))
    m4.metric("💼 Practice Wallet Cap", f"${rules['virtual_capital']:,.0f}", f"Total Orders: {len(u_orders)}")

    all_coins = [c.strip().upper() for c in HALAL_COINS_LIST.split(",") if c.strip()]
    allowed_coins = all_coins[: int(rules["max_coins"])]

    tab_sigs, tab_sim, tab_hold, tab_audit, tab_lessons, tab_plans, tab_set = st.tabs([
        "📡 Case Studies",
        f"💱 ${rules['virtual_capital']:,.0f} Spot Desk",
        f"💼 Holdings & Orders ({len(holdings)})",
        "📊 My Tracker & Audit",
        "🎓 Curriculum",
        "💎 Plans & Upgrade",
        "⚙️ Settings",
    ])

    with tab_sigs:
        render_educational_signals_tab(plan_code, allowed_coins)

    with tab_sim:
        top_c1, top_c2, top_c3 = st.columns([1.4, 1.4, 1.2])
        ex_buy = top_c1.selectbox("Exchange Feed", rules["exchanges"], key="sim_buy_ex")
        sym_buy = top_c2.selectbox("Halal Spot Asset", allowed_coins, key="sim_buy_sym")
        tf_sel = top_c3.selectbox("Chart Timeframe", ["15m", "1h", "4h"], index=["15m", "1h", "4h"].index(st.session_state["sim_chart_tf"]), key="sim_tf_pick")

        chart_df = get_spot_chart_df(sym_buy, ex_buy, interval=tf_sel, limit=60)
        lp_buy = get_live_spot_price(sym_buy, ex_buy)
        if lp_buy <= 0 and not chart_df.empty:
            lp_buy = float(chart_df["Close"].iloc[-1])

        if not chart_df.empty:
            first_c = float(chart_df["Open"].iloc[0])
            last_c = lp_buy if lp_buy > 0 else float(chart_df["Close"].iloc[-1])
            chg_p = ((last_c - first_c) / first_c * 100.0) if first_c > 0 else 0.0
            hi_p = float(chart_df["High"].max())
            lo_p = float(chart_df["Low"].min())

            k1, k2, k3, k4 = st.columns(4)
            k1.metric(f"{sym_buy}/USDT Live ({ex_buy})", f"${last_c:,.6f}", f"{chg_p:+.2f}% ({tf_sel} window)")
            k2.metric("Period High", f"${hi_p:,.6f}")
            k3.metric("Period Low", f"${lo_p:,.6f}")
            k4.metric("Candles Loaded", f"{len(chart_df)} ({tf_sel})")

            _render_candlestick_chart(chart_df, sym_buy, ex_buy, tf_sel)
            _render_candle_entry_lesson(chart_df, sym_buy)
        else:
            st.info(f"**{ex_buy} Live Price ({sym_buy}/USDT):** `${lp_buy:,.6f}`" if lp_buy > 0 else "Fetching live market feed...")

        st.divider()
        b_col, s_col = st.columns(2)
        with b_col:
            st.markdown("#### 🟢 Buy Spot Order")
            otype_buy = st.radio("Buy Order Type", rules["order_types"], horizontal=True, key="sim_buy_type")
            def_amt = min(float(st.session_state["sim_default_amt"]), max(5.0, float(usdt_avail)))
            spend_u = st.number_input("Practice Amount (USDT)", min_value=5.0, max_value=max(5.0, float(usdt_avail)), value=max(5.0, def_amt), step=5.0, key="sim_buy_amt")
            lim_buy = 0.0
            if otype_buy == "LIMIT":
                buy_adj = st.radio("Quick Price Discount", ["Custom", "-0.5%", "-1.0%", "-2.0%"], horizontal=True, key="sim_buy_adj")
                mult_b = {"Custom": 0.99, "-0.5%": 0.995, "-1.0%": 0.99, "-2.0%": 0.98}[buy_adj]
                default_lim = round(lp_buy * mult_b, 6) if lp_buy > 0 else 0.0
                lim_buy = st.number_input("Limit Buy Price (adjust higher/lower)", min_value=0.0, value=default_lim, step=0.0001, format="%.6f", key="sim_buy_lim")

        with s_col:
            st.markdown("#### 🔴 Manual Sell Spot Order")
            if not holdings:
                st.info("No spot holdings available yet. Place a Buy order on the left to begin practicing.")
            else:
                hold_keys = list(holdings.keys())
                sel_hk = st.selectbox(
                    "Select Holding to Sell",
                    hold_keys,
                    format_func=lambda k: f"{k[1]} ({k[0]}) — Avail: {holdings[k]['avail_qty']:.4f}",
                    key="sim_sell_pick",
                )
                h_info = holdings[sel_hk]
                lp_sell = get_live_spot_price(sel_hk[1], sel_hk[0])
                base_ref = h_info["avg_buy"] if h_info["avg_buy"] > 0 else lp_sell
                st.caption(f"Avg Buy: **${h_info['avg_buy']:,.6f}** · Live: **${lp_sell:,.6f}** · Avail: **{h_info['avail_qty']:.4f} {sel_hk[1]}**")

                pct_sell = st.select_slider("Sell Allocation %", options=[25, 50, 75, 100], value=50, key="sim_sell_pct")
                sell_qty = round(h_info["avail_qty"] * (pct_sell / 100.0), 6)
                st.caption(f"Order Quantity: **{sell_qty:.6f} {sel_hk[1]}**")

                otype_sell = st.radio("Sell Order Type", rules["order_types"], horizontal=True, key="sim_sell_type")
                tgt_sell = 0.0
                if otype_sell == "LIMIT":
                    tp_adj = st.radio("Quick Profit Target", ["Custom", "+1.0%", "+1.5%", "+2.0%"], horizontal=True, key="sim_tp_adj")
                    mult_tp = {"Custom": 1.015, "+1.0%": 1.01, "+1.5%": 1.015, "+2.0%": 1.02}[tp_adj]
                    def_tp = round(base_ref * mult_tp, 6) if base_ref > 0 else 0.0
                    tgt_sell = st.number_input("Limit Sell Price (adjust higher/lower)", min_value=0.0, value=def_tp, step=0.0001, format="%.6f", key="sim_sell_tp")
                elif otype_sell == "STOP_LOSS":
                    sl_adj = st.radio("Quick Stop-Loss Offset", ["Custom", "-1.0%", "-1.5%", "-2.0%"], horizontal=True, key="sim_sl_adj")
                    mult_sl = {"Custom": 0.985, "-1.0%": 0.99, "-1.5%": 0.985, "-2.0%": 0.98}[sl_adj]
                    def_sl = round(lp_sell * mult_sl, 6) if lp_sell > 0 else 0.0
                    tgt_sell = st.number_input("Stop-Loss Price (adjust higher/lower)", min_value=0.0, value=def_sl, step=0.0001, format="%.6f", key="sim_sell_sl")

                if st.button("🔴 Place Sell Order", key="sim_sell_submit", use_container_width=True, disabled=(sell_qty <= 0)):
                    ok, msg = place_sell_order(uname, sel_hk[0], sel_hk[1], otype_sell, sell_qty, target_price=tgt_sell)
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)

    with tab_hold:
        st.markdown("#### 💼 Active Spot Holdings")
        if holdings:
            h_rows = []
            for (ex_n, sym_n), hv in holdings.items():
                cur_p = get_live_spot_price(sym_n, ex_n)
                cur_val = hv["qty"] * cur_p if cur_p > 0 else hv["cost_usdt"]
                unr_pnl = cur_val - hv["cost_usdt"]
                h_rows.append({
                    "Exchange": ex_n, "Coin": sym_n, "Total Qty": round(hv["qty"], 6),
                    "Available Qty": round(hv["avail_qty"], 6), "Avg Buy ($)": round(hv["avg_buy"], 6),
                    "Live Price ($)": round(cur_p, 6), "Value ($)": round(cur_val, 2), "Unrealized PnL ($)": f"{unr_pnl:+.2f}",
                })
            st.dataframe(pd.DataFrame(h_rows), use_container_width=True, hide_index=True)
        else:
            st.info("No active spot holdings.")

        st.markdown("#### 📜 Open & Completed Practice Orders")
        if not u_orders.empty:
            open_ords = u_orders[u_orders["status"].astype(str).str.upper() == "OPEN"]
            if not open_ords.empty:
                st.markdown("**⏳ Open Limit / Stop-Loss Orders:**")
                for _, orow in open_ords.iterrows():
                    oc1, oc2 = st.columns([4, 1])
                    oc1.write(f"`{orow['order_id']}` | **{orow['side']} {orow['order_type']}** {orow['qty']} {orow['symbol']} ({orow['exchange']}) @ `${orow['limit_price']}`")
                    if oc2.button("❌ Cancel", key=f"can_{orow['order_id']}"):
                        ok, msg = cancel_sim_order(uname, orow["order_id"])
                        (st.success if ok else st.warning)(msg)
                        st.rerun()
            st.dataframe(u_orders.iloc[::-1], use_container_width=True, hide_index=True)
        else:
            st.info("No practice orders placed yet.")
    with tab_audit:
        st.markdown("#### 📊 Personal Signal Tracker & Performance Audit")
        if u_orders.empty:
            st.info("Place and close practice trades on the Spot Desk to generate your performance audit.")
        else:
            filled_sells = u_orders[(u_orders["side"].astype(str).str.upper() == "SELL") & (u_orders["status"].astype(str).str.upper() == "FILLED")]
            total_fees = pd.to_numeric(u_orders["fee_usdt"], errors="coerce").fillna(0.0).sum()
            wins, losses, net_realized = 0, 0, 0.0
            for note_s in filled_sells["note"].astype(str):
                if "PnL:" in note_s:
                    try:
                        val_p = float(note_s.split("PnL:")[1].replace("$", "").strip())
                        net_realized += val_p
                        if val_p > 0:
                            wins += 1
                        elif val_p < 0:
                            losses += 1
                    except Exception:
                        pass
            tot_closed = wins + losses
            win_rate = (wins / tot_closed * 100.0) if tot_closed > 0 else 0.0

            a1, a2, a3, a4 = st.columns(4)
            a1.metric("Closed Sell Trades", f"{tot_closed}", f"Wins: {wins} · Losses: {losses}")
            a2.metric("Resolved Win Rate", f"{win_rate:.1f}%")
            a3.metric("Net Realized PnL", f"${net_realized:+.2f}")
            a4.metric("Total Practice Fees", f"${total_fees:.2f}")
            st.dataframe(u_orders.iloc[::-1], use_container_width=True, hide_index=True)

    with tab_lessons:
        st.markdown("#### 🎓 Academy Curriculum & Shariah Spot Principles")
        with st.expander("📘 Lesson 1: Shariah-Compliant Spot vs. Leveraged Futures", expanded=True):
            st.write("In Spot trading, you acquire direct ownership of the underlying digital asset without debt, interest, or leveraged derivatives. This academy exclusively teaches 100% Spot execution.")
        with st.expander("📗 Lesson 2: Reading Candlesticks & Entry Readiness", expanded=True):
            st.write("Green candles closing above the short-term moving average and clearing previous candle highs signal constructive momentum. Red candles below the moving average warn you to wait patiently rather than forcing an entry.")
        with st.expander("📙 Lesson 3: Securing 1%–2% Disciplined Profits & Break-Even", expanded=True):
            st.write("Professional spot learners do not chase 20% overnight pumps. Securing a consistent 1% to 2% net profit via Limit Sell orders—and moving Stop-Loss to Break-Even once price approaches Target 1—compounds capital safely over time.")
        st.divider()
        st.markdown(f"**🪙 Permitted Halal Spot Assets in Your Plan ({len(allowed_coins)}):**")
        st.write(", ".join(allowed_coins))

    with tab_plans:
        st.markdown("#### 💎 Educational Academy Plans & Enrollment")
        st.caption("Choose the learning tier that fits your pace — all plans are strictly educational practice environments.")
        p_rows = [
            {"Plan": pv["label"], "Fee / Duration": pv["price_label"], "Practice Wallet": f"${pv['virtual_capital']:,.0f}",
             "Exchanges": ", ".join(pv["exchanges"]), "Order Types": ", ".join(pv["order_types"]), "Highlights": pv["description"]}
            for pv in PLANS_CONFIG.values()
        ]
        st.dataframe(pd.DataFrame(p_rows), use_container_width=True, hide_index=True)
        st.info("💳 **Enrollment & Upgrades:** Contact official Academy Support with your username and chosen plan tier to activate or upgrade your account.")

    with tab_set:
        st.markdown("#### ⚙️ Learner Preferences & Account Settings")
        sc1, sc2 = st.columns(2)
        with sc1:
            st.markdown("**🌓 Display Theme (Day / Night Mode)**")
            theme_pick = st.radio(
                "Select Interface Mode",
                ["Dark", "Light"],
                index=["Dark", "Light"].index(st.session_state["acad_theme"]),
                horizontal=True,
                key="set_theme_radio",
            )
            if theme_pick != st.session_state["acad_theme"]:
                st.session_state["acad_theme"] = theme_pick
                st.rerun()

            st.divider()
            st.markdown("**🎛️ Practice Desk Defaults**")
            new_def_amt = st.number_input("Default Order Size (USDT)", min_value=5.0, max_value=float(rules["virtual_capital"]), value=float(st.session_state["sim_default_amt"]), step=5.0, key="set_def_amt")
            new_def_tf = st.selectbox("Default Chart Timeframe", ["15m", "1h", "4h"], index=["15m", "1h", "4h"].index(st.session_state["sim_chart_tf"]), key="set_def_tf")
            if st.button("💾 Save Desk Preferences", key="save_desk_prefs"):
                st.session_state["sim_default_amt"] = new_def_amt
                st.session_state["sim_chart_tf"] = new_def_tf
                st.success("Preferences saved for this session.")

            if rules.get("can_reset_wallet"):
                st.divider()
                st.markdown("**🔄 Reset Practice Wallet**")
                st.caption(f"Restore your practice balance back to ${rules['virtual_capital']:,.0f} USDT.")
                if st.button(f"Reset Wallet to ${rules['virtual_capital']:,.0f}", key="set_reset_wal_btn"):
                    ok_r, msg_r = update_customer_plan_or_status(uname, reset_wallet=True)
                    (st.success if ok_r else st.error)(msg_r)
                    st.rerun()

        with sc2:
            st.markdown("**🔐 Change Account Password**")
            old_pw = st.text_input("Current Password", type="password", key="set_old_pw")
            new_pw = st.text_input("New Password (min 4 chars)", type="password", key="set_new_pw")
            if st.button("🔑 Update Password", key="set_upd_pw_btn"):
                ok_p, msg_p = change_customer_password(uname, old_pw, new_pw)
                (st.success if ok_p else st.error)(msg_p)
