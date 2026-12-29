import streamlit as st
from plans_config import PLANS_CONFIG
from user_auth import load_users, create_customer_account, update_customer_plan_or_status

def render_admin_users_panel():
    st.subheader("👥 کسٹمر اکاؤنٹس اور تعلیمی پلانز (Admin Control)")
    st.caption("یہاں سے آپ طلبہ/کسٹمرز کے لیے الگ لاگ اِن اکاؤنٹس بنا سکتے ہیں اور ان کا پلان (Free / Monthly / Yearly) کنٹرول کر سکتے ہیں۔")

    with st.expander("➕ نیا کسٹمر اکاؤنٹ بنائیں", expanded=True):
        c1, c2 = st.columns(2)
        u_name = c1.text_input("یوزر نیم (بغیر اسپیس)", placeholder="مثلاً: ali_trader", key="adm_new_u")
        f_name = c2.text_input("پورا نام", placeholder="مثلاً: علی احمد", key="adm_new_fn")
        c3, c4 = st.columns(2)
        p_word = c3.text_input("پاس ورڈ", type="password", key="adm_new_pw")
        p_plan = c4.selectbox(
            "تعلیمی پلان منتخب کریں",
            list(PLANS_CONFIG.keys()),
            format_func=lambda k: PLANS_CONFIG[k]["label"],
            key="adm_new_pl",
        )
        notes = st.text_input("نوٹس (اختیاری)", placeholder="مثلاً: WhatsApp رابطہ یا بیچ نمبر", key="adm_new_nt")
        if st.button("✅ اکاؤنٹ بنائیں ($300 مشق بیلنس کے ساتھ)", key="adm_create_btn"):
            ok, msg = create_customer_account(u_name, f_name, p_word, plan_code=p_plan, notes=notes)
            (st.success if ok else st.error)(msg)

    df_u = load_users()
    if df_u.empty:
        st.info("ابھی تک کوئی کسٹمر اکاؤنٹ نہیں بنایا گیا۔")
        return

    st.markdown("##### 📋 رجسٹرڈ کسٹمرز کی فہرست")
    disp_cols = [c for c in ["username", "full_name", "plan", "status", "wallet_usdt", "expires_at", "notes"] if c in df_u.columns]
    st.dataframe(df_u[disp_cols], use_container_width=True, hide_index=True)

    with st.expander("⚙️ موجودہ کسٹمر کا پلان، اسٹیٹس یا والیٹ تبدیل کریں"):
        usernames = df_u["username"].astype(str).tolist()
        sel_u = st.selectbox("کسٹمر منتخب کریں", usernames, key="adm_upd_u")
        u_col1, u_col2, u_col3 = st.columns(3)
        upd_plan = u_col1.selectbox("نیا پلان", ["(تبدیل نہ کریں)"] + list(PLANS_CONFIG.keys()), key="adm_upd_pl")
        upd_stat = u_col2.selectbox("اکاؤنٹ اسٹیٹس", ["(تبدیل نہ کریں)", "ACTIVE", "SUSPENDED"], key="adm_upd_st")
        rst_wal = u_col3.checkbox("والیٹ دوبارہ $300 پر ری سیٹ کریں", value=False, key="adm_upd_rw")

        if st.button("💾 تبدیلی محفوظ کریں", key="adm_upd_btn"):
            p_arg = None if upd_plan.startswith("(") else upd_plan
            s_arg = None if upd_stat.startswith("(") else upd_stat
            ok, msg = update_customer_plan_or_status(sel_u, new_plan=p_arg, new_status=s_arg, reset_wallet=rst_wal)
            (st.success if ok else st.error)(msg)
