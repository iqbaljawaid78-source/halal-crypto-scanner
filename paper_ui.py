import streamlit as st
import pandas as pd
import paper_store as ps
from helpers import fmt_price

NUM = ["entry", "sl", "t1", "t2", "est_hours", "est_hours_alt", "score_n", "capital",
       "exit_price", "hit_hours", "pnl_pct", "pnl_usdt", "runup_pct", "drawdown_pct",
       "t1_pnl_pct", "t1_pnl_usdt", "t1_hit_h", "t2_pnl_pct", "t2_pnl_usdt", "t2_hit_h"]

def _fmt_col(s):
    return s.apply(lambda x: fmt_price(x) if pd.notnull(x) and x > 0 else "—")

def render_paper_tab(signals, fee_pct, capital, override_used=False):
    st.subheader("🧪 Practice Trading (Dual T1 & T2 Audit)")

    if signals:
        labels = {f"{s['symbol']} · {s['score_n']}/5 ({s['score_pts']})": s for s in signals}
        c1, c2 = st.columns([3.5, 1.5])
        pick = c1.selectbox("Select Signal", list(labels), key="pt_pick")
        c2.write("")
        if c2.button("▶ Start Practice Trade", key="pt_start", use_container_width=True, type="primary"):
            ok, msg = ps.add_trade(labels[pick], capital, fee_pct, override_used, source="main")
            (st.success if ok else st.warning)(msg)
    else:
        st.info("پہلے Live Scanner میں اسکین چلائیں، پھر یہاں سگنل چنیں۔")

    if st.button("🔄 Refresh Results", key="pt_refresh"):
        n, errs = ps.refresh_open_trades()
        st.success(f"{n} ٹریڈ چیک ہوئے۔")
        for e in errs:
            st.error(e)

    raw = ps.load()
    df = raw.copy()
    for c in NUM:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    open_ = df[df["status"] == "OPEN"].copy()
    closed = df[df["status"].isin(["TP", "SL", "EXPIRED"])].copy()

    st.markdown("#### ⏳ Open Trades")
    if open_.empty:
        st.caption("کوئی کھلا ٹریڈ نہیں۔")
    else:
        for col in ["entry", "sl", "t1", "t2"]:
            open_[col] = _fmt_col(open_[col])
        st.dataframe(open_[["symbol", "source", "model_version", "btc_state", "override", "opened_at",
                            "entry", "sl", "t1", "t2", "t1_status", "t2_status", "pnl_pct",
                            "runup_pct", "drawdown_pct"]].rename(columns={"pnl_pct": "floating_%"}),
                     use_container_width=True, hide_index=True)

    st.markdown("#### 📊 Side-by-Side Audit (T1 vs T2)")
    if closed.empty:
        st.caption("ابھی کوئی مکمل ٹریڈ نہیں۔")
    else:
        manual_closed = closed[closed["source"].isin(["main", "RS", ""])].copy()
        if manual_closed.empty:
            manual_closed = closed.copy()
        n = len(manual_closed)
        if n < 30:
            st.warning(f"صرف {n} مکمل ٹریڈز: نمونہ ابھی چھوٹا ہے، حتمی نتیجہ اخذ نہ کریں (کم از کم 30 سے 50 چاہییں)۔")

        c_t1, c_t2 = st.columns(2)
        with c_t1:
            with st.container(border=True):
                st.markdown("**🎯 If Exited at T1 (Safe Target)**")
                w1 = manual_closed[manual_closed["t1_pnl_pct"] > 0]
                l1 = manual_closed[manual_closed["t1_pnl_pct"] <= 0]
                gl1 = abs(l1["t1_pnl_usdt"].sum())
                pf1 = (w1["t1_pnl_usdt"].sum() / gl1) if gl1 else float("inf")
                m1 = st.columns(4)
                m1[0].metric("Win Rate", f"{len(w1)/n*100:.0f}%")
                m1[1].metric("Avg Net %", f"{manual_closed['t1_pnl_pct'].mean():+.2f}%")
                m1[2].metric("Total P/L", f"{manual_closed['t1_pnl_usdt'].sum():+.2f}$")
                m1[3].metric("Profit Factor", "∞" if pf1 == float("inf") else f"{pf1:.2f}")
                tp1_df = manual_closed[manual_closed["t1_status"] == "TP"]
                if not tp1_df.empty:
                    st.caption(f"⏱ T1 اوسط وقت: {tp1_df['t1_hit_h'].mean():.1f}h | ATR تخمینہ: {(tp1_df['est_hours']*0.7).mean():.1f}h | Alt تخمینہ: {(tp1_df['est_hours_alt']*0.7).mean():.1f}h")

        with c_t2:
            with st.container(border=True):
                st.markdown("**🏆 If Exited at T2 (Full Target)**")
                w2 = manual_closed[manual_closed["t2_pnl_pct"] > 0]
                l2 = manual_closed[manual_closed["t2_pnl_pct"] <= 0]
                gl2 = abs(l2["t2_pnl_usdt"].sum())
                pf2 = (w2["t2_pnl_usdt"].sum() / gl2) if gl2 else float("inf")
                m2 = st.columns(4)
                m2[0].metric("Win Rate", f"{len(w2)/n*100:.0f}%")
                m2[1].metric("Avg Net %", f"{manual_closed['t2_pnl_pct'].mean():+.2f}%")
                m2[2].metric("Total P/L", f"{manual_closed['t2_pnl_usdt'].sum():+.2f}$")
                m2[3].metric("Profit Factor", "∞" if pf2 == float("inf") else f"{pf2:.2f}")
                tp2_df = manual_closed[manual_closed["t2_status"] == "TP"]
                if not tp2_df.empty:
                    st.caption(f"⏱ T2 اوسط وقت: {tp2_df['t2_hit_h'].mean():.1f}h | ATR تخمینہ: {tp2_df['est_hours'].mean():.1f}h | Alt تخمینہ: {tp2_df['est_hours_alt'].mean():.1f}h")

        s1, s2 = st.columns(2)
        with s1:
            st.markdown("**🧭 By Source (`main` vs `RS` vs `auto`)**")
            by_src = closed.groupby("source").agg(
                trades=("t1_pnl_pct", "count"),
                T1_win_pct=("t1_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T1_avg_net=("t1_pnl_pct", "mean"),
                T2_win_pct=("t2_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T2_avg_net=("t2_pnl_pct", "mean"),
                avg_hit_h=("t2_hit_h", "mean")).round(2)
            st.dataframe(by_src, use_container_width=True)

        with s2:
            st.markdown("**🔖 By Model Version**")
            by_ver = closed.groupby("model_version").agg(
                trades=("t1_pnl_pct", "count"),
                T1_win_pct=("t1_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T1_avg_net=("t1_pnl_pct", "mean"),
                T2_win_pct=("t2_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T2_avg_net=("t2_pnl_pct", "mean")).round(2)
            st.dataframe(by_ver, use_container_width=True)

        g1, g2 = st.columns(2)
        with g1:
            st.markdown("**🛡️ By BTC State (Bullish vs Bearish)**")
            by_btc = closed.groupby("btc_state").agg(
                trades=("t1_pnl_pct", "count"),
                T1_win_pct=("t1_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T1_avg_net=("t1_pnl_pct", "mean"),
                T2_win_pct=("t2_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T2_avg_net=("t2_pnl_pct", "mean")).round(2)
            st.dataframe(by_btc, use_container_width=True)

        with g2:
            st.markdown("**⚠️ By Override Mode (ON vs OFF)**")
            by_ov = closed.groupby("override").agg(
                trades=("t1_pnl_pct", "count"),
                T1_win_pct=("t1_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T1_avg_net=("t1_pnl_pct", "mean"),
                T2_win_pct=("t2_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T2_avg_net=("t2_pnl_pct", "mean")).round(2)
            st.dataframe(by_ov, use_container_width=True)

        st.markdown("**📜 All Closed Practice Trades (Time Audit: ATR vs Alt)**")
        disp_closed = closed.sort_values("closed_at", ascending=False).copy()
        disp_closed["entry"] = _fmt_col(disp_closed["entry"])
        st.dataframe(
            disp_closed[["symbol", "source", "model_version", "btc_state", "score_n", "entry",
                         "est_hours", "est_hours_alt", "t1_status", "t1_pnl_pct", "t1_hit_h",
                         "t2_status", "t2_pnl_pct", "t2_hit_h", "t2_verdict"]],
            use_container_width=True, hide_index=True)

    st.markdown("#### 💾 Backup & Restore")
    st.download_button("⬇ Backup CSV", raw.to_csv(index=False), "paper_trades.csv", key="pt_dl")
    up = st.file_uploader("⬆ Restore backup", type="csv", key="pt_up")
    if up is not None and st.button("Restore now", key="pt_restore"):
        new = pd.read_csv(up, dtype=str, keep_default_na=False)
        for c in ps.COLS:
            if c not in new.columns:
                new[c] = ""
        ps.save(new[ps.COLS])
        st.success("بحال ہو گیا، صفحہ ریفریش کریں۔")
