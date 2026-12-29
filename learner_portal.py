import streamlit as st
from plans_config import EDUCATIONAL_DISCLAIMER, get_plan_rules
from ui_layout import HALAL_COINS_LIST

def render_learner_portal(user_info):
    st.warning(EDUCATIONAL_DISCLAIMER)

    plan_code = str(user_info.get("plan", "FREE")).strip().upper()
    rules = get_plan_rules(plan_code)
    wallet_bal = float(user_info.get("wallet_usdt") or rules["virtual_capital"])
    days_left = int(user_info.get("days_left", 0))

    h1, h2 = st.columns([4, 1])
    with h1:
        st.title("🎓 Halal Spot Trading Academy")
        st.caption(f"خوش آمدید **{user_info.get('full_name', user_info.get('username'))}** | {rules['label']}")
    with h2:
        if st.button("🚪 لاگ آؤٹ", key="learner_logout_btn", use_container_width=True):
            st.session_state["auth_role"] = None
            st.session_state["learner_user"] = None
            st.rerun()

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("💰 مشق بیلنس (USDT)", f"${wallet_bal:,.2f}", "Virtual Practice Only")
    m2.metric("📦 فعال پلان", plan_code, f"{days_left} دن باقی")
    m3.metric("🏦 دستیاب ایکسچینجز", ", ".join(rules["exchanges"]))
    m4.metric("📝 اجازت یافتہ آرڈرز", ", ".join(rules["order_types"]))

    st.info(f"**آپ کے پلان کی تفصیل:** {rules['description']}")

    all_coins = [c.strip().upper() for c in HALAL_COINS_LIST.split(",") if c.strip()]
    allowed_coins = all_coins[: int(rules["max_coins"])]

    tab_sim, tab_coins, tab_rules = st.tabs([
        "💱 $300 اسپاٹ مشق ڈیسک",
        f"🪙 حلال کوائنز کی فہرست ({len(allowed_coins)})",
        "📖 تعلیمی اصول و قواعد",
    ])

    with tab_sim:
        st.subheader("💱 دستی اسپاٹ خرید و فروخت (Spot Practice Desk)")
        st.info(
            "یہاں اگلے مرحلے میں Binance، KuCoin اور MEXC کی لائیو قیمتوں کے ساتھ "
            "دستی Market، Limit اور Stop-Loss آرڈر لگانے کا مکمل سمیولیٹر جوڑا جا رہا ہے۔"
        )

    with tab_coins:
        st.subheader("🪙 آپ کے پلان کے مطابق حلال اسپاٹ کوائنز")
        st.caption("یہ صرف منتخب کردہ حلال اسپاٹ کوائنز کی فہرست ہے جن پر آپ مشق کر سکتے ہیں۔")
        st.write(", ".join(allowed_coins))
        if len(allowed_coins) < len(all_coins):
            st.warning(f"فری پلان میں ٹاپ {len(allowed_coins)} کوائنز شامل ہیں۔ مکمل {len(all_coins)} کوائنز کے لیے Monthly یا Yearly پلان درکار ہے۔")

    with tab_rules:
        st.subheader("📖 حلال اسپاٹ ٹریڈنگ کے بنیادی اصول (تعلیمی رہنمائی)")
        st.markdown(
            "- **صرف اسپاٹ (Spot Only):** صرف حقیقی کوائن کی خرید و فروخت، کوئی لیوریج یا فیوچرز نہیں۔\n"
            "- **رسک مینجمنٹ:** کسی ایک ٹریڈ میں کل $300 مشق بیلنس کا 10% سے 15% سے زیادہ نہ لگائیں۔\n"
            "- **دستی سیل آرڈر:** خریداری کے بعد ہمیشہ اپنا منافع کا ہدف (Limit Sell) اور نقصان کی حد (Stop-Loss) خود طے کریں۔"
        )
