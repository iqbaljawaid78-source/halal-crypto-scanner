import streamlit as st
import pandas as pd
import paper_store as ps
from helpers import fmt_price

NUM = ["entry", "sl", "t1", "t2", "est_hours", "est_hours_alt", "score_n", "capital",
       "exit_price", "hit_hours", "pnl_pct", "pnl_usdt", "runup_pct", "drawdown_pct",
       "t1_pnl_pct", "t1_pnl_usdt", "t1_hit_h", "t2_pnl_pct", "t2_pnl_usdt", "t2_hit_h",
       "vol_ratio", "candles_used"]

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
        st.info("پہلے لائیو اسکینر میں اسکین چلائیں، پھر یہاں سگنل چنیں۔")

    if st.button("🔄 Refresh Results", key="pt_refresh"):
        n, errs = ps.refresh_open_trades()
        st.metric("چیک کیے گئے ٹریڈز", n)
        for e in errs:
            st.warning(e)

    raw = ps.load()
    df = raw.copy()
    for c in NUM:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    open_ = df[df["status"] == "OPEN"].copy()
    closed = df[df["status"].isin(["TP", "SL", "EXPIRED"])].copy()

    st.markdown("#### ⏳ Open Trades")
    if open_.empty:
        st.caption("اس وقت کوئی کھلا ٹریڈ موجود نہیں۔")
    else:
        for col in ["entry", "sl", "t1", "t2"]:
            open_[col] = _fmt_col(open_[col])
        st.dataframe(open_[["symbol", "source", "model_version", "btc_state", "override",
                            "candles_used", "last_candle_time", "opened_at",
                            "entry", "sl", "t1", "t2", "t1_status", "t2_status",
                            "pnl_pct", "runup_pct", "drawdown_pct"]].rename(
                                columns={"pnl_pct": "floating_%"}),
                     use_container_width=True, hide_index=True)

    st.markdown("#### 📊 Side-by-Side Audit (T1 vs T2)")
    if closed.empty:
        st.caption("ابھی کوئی مکمل ٹریڈ موجود نہیں۔")
    else:
        manual_closed = closed[closed["source"].isin(["main", "RS", "legacy"])].copy()
        if manual_closed.empty:
            manual_closed = closed.copy()
        n = len(manual_closed)

        st.metric("مکمل ٹریڈز", n)
        if n < 30:
            st.warning("نمونہ ابھی چھوٹا ہے، نتیجہ اخذ نہ کریں۔ کم از کم تیس سے پچاس مکمل ٹریڈز چاہییں۔")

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
                    t1_m = st.columns(3)
                    t1_m[0].metric("T1 Actual Hit (h)", f"{tp1_df['t1_hit_h'].mean():.1f}")
                    t1_m[1].metric("T1 ATR Est (h)", f"{(tp1_df['est_hours']*0.7).mean():.1f}")
                    t1_m[2].metric("T1 Alt Est (h)", f"{(tp1_df['est_hours_alt']*0.7).mean():.1f}")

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
                    t2_m = st.columns(3)
                    t2_m[0].metric("T2 Actual Hit (h)", f"{tp2_df['t2_hit_h'].mean():.1f}")
                    t2_m[1].metric("T2 ATR Est (h)", f"{tp2_df['est_hours'].mean():.1f}")
                    t2_m[2].metric("T2 Alt Est (h)", f"{tp2_df['est_hours_alt'].mean():.1f}")

        s1, s2 = st.columns(2)
        with s1:
            st.markdown("**🧭 By Source (`main` vs `RS` vs `legacy` vs `auto`)**")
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
            st.markdown("**⚠️ By Override Mode (`ON` vs `OFF` vs `RS-mode`)**")
            by_ov = closed.groupby("override").agg(
                trades=("t1_pnl_pct", "count"),
                T1_win_pct=("t1_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T1_avg_net=("t1_pnl_pct", "mean"),
                T2_win_pct=("t2_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T2_avg_net=("t2_pnl_pct", "mean")).round(2)
            st.dataframe(by_ov, use_container_width=True)

        v1, v2 = st.columns(2)
        with v1:
            st.markdown("**🔊 By Volume Group (`spike > 5x` vs `normal`)**")
            closed["vol_group"] = closed["vol_ratio"].apply(
                lambda x: "spike (>5x)" if pd.notnull(x) and x > 5.0 else ("normal" if pd.notnull(x) else "unknown")
            )
            by_vol = closed.groupby("vol_group").agg(
                trades=("t1_pnl_pct", "count"),
                T1_win_pct=("t1_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T1_avg_net=("t1_pnl_pct", "mean"),
                T2_win_pct=("t2_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T2_avg_net=("t2_pnl_pct", "mean")).round(2)
            st.dataframe(by_vol, use_container_width=True)

        with v2:
            st.markdown("**📈 Score Saturation Check (`99.8 pts` vs others)**")
            closed["sat_group"] = closed["score_pts"].apply(
                lambda x: "saturated (99.8)" if "99.8" in str(x) else "standard"
            )
            by_sat = closed.groupby("sat_group").agg(
                trades=("t1_pnl_pct", "count"),
                T1_win_pct=("t1_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T1_avg_net=("t1_pnl_pct", "mean"),
                T2_win_pct=("t2_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T2_avg_net=("t2_pnl_pct", "mean")).round(2)
            st.dataframe(by_sat, use_container_width=True)

        st.markdown("**📜 All Closed Practice Trades**")
        disp_closed = closed.sort_values("closed_at", ascending=False).copy()
        disp_closed["entry"] = _fmt_col(disp_closed["entry"])
        st.dataframe(
            disp_closed[["symbol", "source", "model_version", "btc_state", "override", "score_n", "entry",
                         "est_hours", "est_hours_alt", "t1_status", "t1_pnl_pct", "t1_hit_h",
                         "t2_status", "t2_pnl_pct", "t2_hit_h", "t2_verdict"]],
            use_container_width=True, hide_index=True)

    st.markdown("#### 💾 Backup & Restore")
    st.download_button("⬇ Backup CSV", raw.to_csv(index=False), "paper_trades.csv", key="pt_dl")
    up = st.file_uploader("⬆ Restore backup", type="csv", key="pt_up")
    if up is not None and st.button("Restore now", key="pt_restore"):
        new = pd.read_csv(up, dtype=str, keep_default_na=False)
        ps.save(new)
        st.success("فائل کامیابی سے بحال ہو گئی ہے، اب صفحہ ریفریش کریں۔")
