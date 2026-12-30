import pandas as pd
import streamlit as st
from plans_config import EDUCATIONAL_DISCLAIMER, PLANS_CONFIG, get_plan_rules
from ui_layout import HALAL_COINS_LIST
from user_auth import update_customer_plan_or_status
from academy_signals import render_educational_signals_tab
from spot_sim import (
    get_live_spot_price,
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
    font-size: 1.55rem;
    font-weight: 800;
    background: linear-gradient(90deg, #fde047, #d4af37, #fef08a);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    margin: 0;
}
.acad-banner-sub {
    color: #cbd5e1;
    font-size: 0.92rem;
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

    filled_now = sync_open_sim_orders(uname)
    if filled_now > 0:
        st.success(f"🔔 آپ کے {filled_now} کھلے لمٹ/اسٹاپ آرڈرز لائیو قیمت پر مکمل ہو گئے ہیں!")

    usdt_avail, locked_usdt, holdings, u_orders = get_user_portfolio(uname)

    h1, h2, h3 = st.columns([4, 1, 1])
    with h1:
        st.markdown(
            f"""
            <div class="acad-banner">
                <div class="acad-banner-title">◈ SHARIAH SPOT TRADING ACADEMY</div>
                <div class="acad-banner-sub">طالب علم: <strong>{user_info.get('full_name', uname)}</strong> · فعال پلان: <span style="color:#facc15;font-weight:700;">{rules['label']}</span></div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with h2:
        st.write("")
        if st.button("🔄 قیمتیں تازہ کریں", key="learner_sync_btn", use_container_width=True):
            st.rerun()
    with h3:
        st.write("")
        if st.button("🚪 لاگ آؤٹ", key="learner_logout_btn", use_container_width=True):
            st.session_state["auth_role"] = None
            st.session_state["learner_user"] = None
            st.rerun()

    st.markdown(f'<div class="acad-disc">{EDUCATIONAL_DISCLAIMER}</div>', unsafe_allow_html=True)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("💰 دستیاب مشق بیلنس", f"${usdt_avail:,.2f}", f"آرڈرز میں مقفل: ${locked_usdt:,.2f}")
    m2.metric("📦 فعال سبسکرپشن", rules["price_label"], f"{days_left} دن باقی")
    m3.metric("🏦 ایکسچینج فیڈز", ", ".join(rules["exchanges"]))
    m4.metric("💼 کل مشق والیٹ حد", f"${rules['virtual_capital']:,.0f}", f"کل آرڈرز: {len(u_orders)}")

    all_coins = [c.strip().upper() for c in HALAL_COINS_LIST.split(",") if c.strip()]
    allowed_coins = all_coins[: int(rules["max_coins"])]

    tab_sigs, tab_sim, tab_hold, tab_audit, tab_lessons, tab_plans = st.tabs([
        "📡 تعلیمی کیس اسٹڈیز",
        f"💱 ${rules['virtual_capital']:,.0f} اسپاٹ ڈیسک",
        f"💼 ہولڈنگز اور آرڈرز ({len(holdings)})",
        "📊 میرا ٹریکر اور آڈٹ",
        "🎓 اکیڈمی نصاب و اسباق",
        "💎 پلانز اور اپ گریڈ",
    ])

    with tab_sigs:
        render_educational_signals_tab(plan_code, allowed_coins)
    with tab_sim:
        b_col, s_col = st.columns(2)
        with b_col:
            st.markdown("#### 🟢 خریداری (Buy Spot)")
            ex_buy = st.selectbox("ایکسچینج منتخب کریں", rules["exchanges"], key="sim_buy_ex")
            sym_buy = st.selectbox("حلال کوائن منتخب کریں", allowed_coins, key="sim_buy_sym")
            lp_buy = get_live_spot_price(sym_buy, ex_buy)
            st.info(f"**{ex_buy} لائیو قیمت ({sym_buy}/USDT):** `${lp_buy:,.6f}`" if lp_buy > 0 else "لائیو قیمت لوڈ ہو رہی ہے...")

            otype_buy = st.radio("خریداری کی قسم", rules["order_types"], horizontal=True, key="sim_buy_type")
            spend_u = st.number_input("کتنے USDT لگانے ہیں؟", min_value=5.0, max_value=max(5.0, float(usdt_avail)), value=min(50.0, max(5.0, float(usdt_avail))), step=5.0, key="sim_buy_amt")
            lim_buy = 0.0
            if otype_buy == "LIMIT":
                default_lim = round(lp_buy * 0.985, 6) if lp_buy > 0 else 0.0
                lim_buy = st.number_input("Limit Buy قیمت (موجودہ سے کم)", min_value=0.0, value=default_lim, format="%.6f", key="sim_buy_lim")

            if st.button("🟢 Buy آرڈر لگائیں", key="sim_buy_submit", use_container_width=True):
                ok, msg = place_buy_order(uname, ex_buy, sym_buy, otype_buy, spend_u, limit_price=lim_buy)
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)

        with s_col:
            st.markdown("#### 🔴 دستی فروخت (Manual Sell Spot)")
            if not holdings:
                st.info("ابھی آپ کے والیٹ میں فروخت کے لیے کوئی کوائن موجود نہیں۔ پہلے بائیں جانب سے خریداری کریں۔")
            else:
                hold_keys = list(holdings.keys())
                sel_hk = st.selectbox(
                    "فروخت کے لیے کوائن منتخب کریں",
                    hold_keys,
                    format_func=lambda k: f"{k[1]} ({k[0]}) — دستیاب: {holdings[k]['avail_qty']:.4f}",
                    key="sim_sell_pick",
                )
                h_info = holdings[sel_hk]
                lp_sell = get_live_spot_price(sel_hk[1], sel_hk[0])
                st.info(
                    f"**اوسط خرید:** `${h_info['avg_buy']:,.6f}` | **لائیو قیمت:** `${lp_sell:,.6f}` | "
                    f"**دستیاب مقدار:** `{h_info['avail_qty']:.4f} {sel_hk[1]}`"
                )

                pct_sell = st.select_slider("کتنے فیصد بیچنے ہیں؟", options=[25, 50, 75, 100], value=50, key="sim_sell_pct")
                sell_qty = round(h_info["avail_qty"] * (pct_sell / 100.0), 6)
                st.caption(f"فروخت کی مقدار: **{sell_qty:.6f} {sel_hk[1]}**")

                otype_sell = st.radio("فروخت کی قسم", rules["order_types"], horizontal=True, key="sim_sell_type")
                tgt_sell = 0.0
                if otype_sell == "LIMIT":
                    def_tp = round(lp_sell * 1.015, 6) if lp_sell > 0 else 0.0
                    tgt_sell = st.number_input("Limit Sell ہدف قیمت (موجودہ سے اوپر)", min_value=0.0, value=def_tp, format="%.6f", key="sim_sell_tp")
                elif otype_sell == "STOP_LOSS":
                    def_sl = round(lp_sell * 0.985, 6) if lp_sell > 0 else 0.0
                    tgt_sell = st.number_input("Stop-Loss قیمت (موجودہ سے نیچے)", min_value=0.0, value=def_sl, format="%.6f", key="sim_sell_sl")

                if st.button("🔴 Sell آرڈر لگائیں", key="sim_sell_submit", use_container_width=True, disabled=(sell_qty <= 0)):
                    ok, msg = place_sell_order(uname, sel_hk[0], sel_hk[1], otype_sell, sell_qty, target_price=tgt_sell)
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)

    with tab_hold:
        st.markdown("#### 💼 موجودہ کوائن ہولڈنگز (Spot Holdings)")
        if holdings:
            h_rows = []
            for (ex_n, sym_n), hv in holdings.items():
                cur_p = get_live_spot_price(sym_n, ex_n)
                cur_val = hv["qty"] * cur_p if cur_p > 0 else hv["cost_usdt"]
                unr_pnl = cur_val - hv["cost_usdt"]
                h_rows.append({
                    "Exchange": ex_n,
                    "Coin": sym_n,
                    "Total Qty": round(hv["qty"], 6),
                    "Available Qty": round(hv["avail_qty"], 6),
                    "Avg Buy ($)": round(hv["avg_buy"], 6),
                    "Live Price ($)": round(cur_p, 6),
                    "Value ($)": round(cur_val, 2),
                    "Unrealized PnL ($)": f"{unr_pnl:+.2f}",
                })
            st.dataframe(pd.DataFrame(h_rows), use_container_width=True, hide_index=True)
        else:
            st.info("کوئی کوائن ہولڈنگ موجود نہیں۔")

        st.markdown("#### 📜 کھلے اور مکمل آرڈرز (Order History)")
        if not u_orders.empty:
            open_ords = u_orders[u_orders["status"].astype(str).str.upper() == "OPEN"]
            if not open_ords.empty:
                st.markdown("**⏳ کھلے آرڈرز (Open Orders):**")
                for _, orow in open_ords.iterrows():
                    oc1, oc2 = st.columns([4, 1])
                    oc1.write(f"`{orow['order_id']}` | **{orow['side']} {orow['order_type']}** {orow['qty']} {orow['symbol']} ({orow['exchange']}) @ `${orow['limit_price']}`")
                    if oc2.button("❌ منسوخ", key=f"can_{orow['order_id']}"):
                        ok, msg = cancel_sim_order(uname, orow["order_id"])
                        (st.success if ok else st.warning)(msg)
                        st.rerun()
            st.dataframe(u_orders.iloc[::-1], use_container_width=True, hide_index=True)
        else:
            st.info("ابھی تک کوئی آرڈر نہیں لگایا گیا۔")

    with tab_audit:
        st.markdown("#### 📊 میرا تعلیمی سگنل ٹریکر اور آڈٹ (Personal Performance Audit)")
        if u_orders.empty:
            st.info("ابھی تک آپ کا کوئی مشق آرڈر ریکارڈ نہیں ہوا۔ اسپاٹ ڈیسک سے پہلی ٹریڈ شروع کریں!")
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
            a1.metric("مکمل فروخت ٹریڈز", f"{tot_closed}", f"جیت: {wins} | نقصان: {losses}")
            a2.metric("جیت کی شرح (Win Rate)", f"{win_rate:.1f}%")
            a3.metric("مجموعی منافع / نقصان", f"${net_realized:+.2f}")
            a4.metric("مجموعی ایکسچینج فیس", f"${total_fees:.2f}")

            st.dataframe(u_orders.iloc[::-1], use_container_width=True, hide_index=True)

        if rules.get("can_reset_wallet"):
            st.divider()
            if st.button(f"🔄 مشق والیٹ دوبارہ ${rules['virtual_capital']:,.0f} پر ری سیٹ کریں", key="learner_reset_wal_btn"):
                ok_r, msg_r = update_customer_plan_or_status(uname, reset_wallet=True)
                (st.success if ok_r else st.error)(msg_r)
                st.rerun()

    with tab_lessons:
        st.markdown("#### 🎓 اکیڈمی نصاب و اسباق (Interactive Spot Curriculum)")
        with st.expander("📘 سبق 1: حلال اسپاٹ بمقابلہ حرام لیوریج و فیوچرز", expanded=True):
            st.write("حلال اسپاٹ ٹریڈنگ میں آپ حقیقی اثاثے (کوائن) کی ملکیت خریدتے ہیں، نہ کہ قرض یا سود پر مبنی فیوچرز معاہدے۔ اس اکیڈمی میں صرف 100% اسپاٹ خرید و فروخت سکھائی جاتی ہے۔")
        with st.expander("📗 سبق 2: بریک آؤٹ اسٹرکچر (Breakout Structure) کی پہچان"):
            st.write("جب قیمت کسی مضبوط مزاحمتی سطح کو بہتر والیوم کے ساتھ عبور کرتی ہے تو بریک آؤٹ بنتا ہے۔ ہمیشہ تصدیق شدہ بند کینڈل کے بعد انٹری کی مشق کریں۔")
        with st.expander("📙 سبق 3: بریک ایون (Break-Even) اور اسٹاپ لاس کا نظم و ضبط"):
            st.write("ہر ٹریڈ میں داخل ہوتے ہی سب سے پہلے Stop-Loss آرڈر لگائیں۔ جب قیمت ہدف 1 کے قریب پہنچے تو Stop-Loss اوپر لا کر انٹری قیمت پر رکھیں تاکہ سرمایہ محفوظ ہو جائے۔")
        st.divider()
        st.markdown(f"**🪙 آپ کے پلان میں دستیاب حلال اسپاٹ کوائنز ({len(allowed_coins)}):**")
        st.write(", ".join(allowed_coins))

    with tab_plans:
        st.markdown("#### 💎 تعلیمی اکیڈمی پلانز اور سبسکرپشن (Academy Plans)")
        st.caption("اپنی سیکھنے کی رفتار کے مطابق پلان منتخب کریں — تمام پلانز خالص تعلیمی و مشق کے مقاصد کے لیے ہیں۔")
        p_rows = []
        for pk, pv in PLANS_CONFIG.items():
            p_rows.append({
                "Plan": pv["label"],
                "Fee / Duration": pv["price_label"],
                "Practice Wallet": f"${pv['virtual_capital']:,.0f}",
                "Exchanges": ", ".join(pv["exchanges"]),
                "Order Types": ", ".join(pv["order_types"]),
                "Details": pv["description"],
            })
        st.dataframe(pd.DataFrame(p_rows), use_container_width=True, hide_index=True)
        st.info(
            "💳 **سبسکرپشن فعال یا اپ گریڈ کرنے کا طریقہ:** "
            "اپنا یوزر نیم اور مطلوبہ پلان کا نام اکیڈمی سپورٹ / آفیشل پیمنٹ لنک کے ذریعے بھیجیں—تصدیق ہوتے ہی آپ کا اکاؤنٹ اپ گریڈ کر دیا جائے گا۔"
        )
