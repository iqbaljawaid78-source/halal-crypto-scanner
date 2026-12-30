import pandas as pd
import streamlit as st
from plans_config import EDUCATIONAL_DISCLAIMER, PLANS_CONFIG, get_plan_rules
from ui_layout import HALAL_COINS_LIST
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

PORTAL_HEADER_CSS = """
<style>
.acad-banner {
    background: linear-gradient(135deg, #0f172a 0%, #1e1b4b 55%, #111827 100%);
    border: 1px solid rgba(212, 175, 55, 0.45);
    border-radius: 14px;
    padding: 18px 24px;
    margin-bottom: 12px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.4);
}
.acad-banner-title {
    font-size: 1.50rem;
    font-weight: 800;
    background: linear-gradient(90deg, #fde047, #d4af37, #fef08a);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    margin: 0;
}
.acad-banner-sub {
    color: #cbd5e1;
    font-size: 0.90rem;
    margin-top: 4px;
}
.acad-disc {
    background: rgba(15, 23, 42, 0.85);
    border: 1px solid rgba(148, 163, 184, 0.25);
    border-left: 3px solid #d4af37;
    border-radius: 8px;
    padding: 8px 14px;
    font-size: 0.80rem;
    color: #94a3b8;
    margin-bottom: 16px;
}
</style>
"""

def render_learner_portal(user_info):
    st.markdown(PORTAL_HEADER_CSS, unsafe_allow_html=True)

    uname = str(user_info.get("username", "")).strip().lower()
    plan_code = str(user_info.get("plan", "FREE")).strip().upper()
    rules = get_plan_rules(plan_code)
    days_left = int(user_info.get("days_left", 0))

    if "sim_default_amt" not in st.session_state:
        st.session_state["sim_default_amt"] = 50.0
    if "sim_chart_tf" not in st.session_state:
        st.session_state["sim_chart_tf"] = "1h"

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

        chart_df = get_spot_chart_df(sym_buy, ex_buy, interval=tf_sel, limit=72)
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

            st.line_chart(chart_df.set_index("Time")["Close"], height=230, color="#d4af37")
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
                default_lim = round(lp_buy * 0.985, 6) if lp_buy > 0 else 0.0
                lim_buy = st.number_input("Limit Buy Price (below current)", min_value=0.0, value=default_lim, format="%.6f", key="sim_buy_lim")

            if st.button("🟢 Place Buy Order", key="sim_buy_submit", use_container_width=True):
                ok, msg = place_buy_order(uname, ex_buy, sym_buy, otype_buy, spend_u, limit_price=lim_buy)
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)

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
                st.caption(f"Avg Buy: **${h_info['avg_buy']:,.6f}** · Live: **${lp_sell:,.6f}** · Avail: **{h_info['avail_qty']:.4f} {sel_hk[1]}**")

                pct_sell = st.select_slider("Sell Allocation %", options=[25, 50, 75, 100], value=50, key="sim_sell_pct")
                sell_qty = round(h_info["avail_qty"] * (pct_sell / 100.0), 6)
                st.caption(f"Order Quantity: **{sell_qty:.6f} {sel_hk[1]}**")

                otype_sell = st.radio("Sell Order Type", rules["order_types"], horizontal=True, key="sim_sell_type")
                tgt_sell = 0.0
                if otype_sell == "LIMIT":
                    def_tp = round(lp_sell * 1.015, 6) if lp_sell > 0 else 0.0
                    tgt_sell = st.number_input("Limit Sell Target (above current)", min_value=0.0, value=def_tp, format="%.6f", key="sim_sell_tp")
                elif otype_sell == "STOP_LOSS":
                    def_sl = round(lp_sell * 0.985, 6) if lp_sell > 0 else 0.0
                    tgt_sell = st.number_input("Stop-Loss Trigger (below current)", min_value=0.0, value=def_sl, format="%.6f", key="sim_sell_sl")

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
        with st.expander("📗 Lesson 2: Identifying Valid Breakout Structures"):
            st.write("A valid breakout occurs when price clears a well-defined resistance zone backed by expanding volume. Practice entering on confirmed closes rather than chasing sudden spikes.")
        with st.expander("📙 Lesson 3: Stop-Loss & Break-Even Risk Discipline"):
            st.write("Always define your invalidation point before entering. Once price approaches Target 1, practice moving your Stop-Loss to your entry price (Break-Even) to eliminate downside risk.")
        st.divider()
        st.markdown(f"**🪙 Permitted Halal Spot Assets in Your Plan ({len(allowed_coins)}):**")
        st.write(", ".join(allowed_coins))

    with tab_plans:
        st.markdown("#### 💎 Educational Academy Plans & Enrollment")
        st.caption("Choose the learning tier that fits your pace — all plans are strictly educational practice environments.")
        p_rows = []
        for pv in PLANS_CONFIG.values():
            p_rows.append({
                "Plan": pv["label"],
                "Fee / Duration": pv["price_label"],
                "Practice Wallet": f"${pv['virtual_capital']:,.0f}",
                "Exchanges": ", ".join(pv["exchanges"]),
                "Order Types": ", ".join(pv["order_types"]),
                "Highlights": pv["description"],
            })
        st.dataframe(pd.DataFrame(p_rows), use_container_width=True, hide_index=True)
        st.info("💳 **Enrollment & Upgrades:** Contact official Academy Support with your username and chosen plan tier to activate or upgrade your account.")

    with tab_set:
        st.markdown("#### ⚙️ Learner Preferences & Account Settings")
        sc1, sc2 = st.columns(2)
        with sc1:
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
