import streamlit as st
import pandas as pd
import paper_store as ps
from helpers import fmt_price
from trade_style import LEGEND, style_trades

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
    closed = df[df["status"].isin(["TP", "SL", "EXPIRED", "NO_DATA"])].copy()

    st.markdown("#### ⏳ Open Trades")
    if open_.empty:
        st.caption("اس وقت کوئی کھلا ٹریڈ موجود نہیں۔")
    else:
        st.caption(LEGEND)
        for col in ["entry", "sl", "t1", "t2"]:
            open_[col] = _fmt_col(open_[col])
        open_disp = open_[["symbol", "source", "model_version", "btc_state", "override",
                          "candles_used", "last_candle_time", "opened_at",
                          "entry", "sl", "t1", "t2", "t1_status", "t2_status",
                          "pnl_pct", "runup_pct", "drawdown_pct"]].rename(
                              columns={"pnl_pct": "floating_%"})
        styled_open = style_trades(
            open_disp,
            status_pnl=[("t1_status", "floating_%"), ("t2_status", "floating_%")],
            pnl_cols=["floating_%", "runup_pct", "drawdown_pct"],
            lead_col="symbol", lead_pnl="floating_%"
        )
        st.dataframe(styled_open, use_container_width=True, hide_index=True)

    st.markdown("#### 📊 Side-by-Side Audit (T1 vs T2)")
    valid_closed = closed[closed["status"].isin(["TP", "SL", "EXPIRED"])].copy()
    if valid_closed.empty:
        st.caption("ابھی کوئی مکمل ٹریڈ موجود نہیں۔")
    else:
        manual_closed = valid_closed[valid_closed["source"].isin(["main", "RS", "legacy"])].copy()
        if manual_closed.empty:
            manual_closed = valid_closed.copy()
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

        s1, s2 = st.columns(2)
        with s1:
            st.markdown("**🧭 By Source (`main` vs `RS` vs `legacy` vs `auto`)**")
            by_src = valid_closed.groupby("source").agg(
                trades=("t1_pnl_pct", "count"),
                T1_win_pct=("t1_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T1_avg_net=("t1_pnl_pct", "mean"),
                T2_win_pct=("t2_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T2_avg_net=("t2_pnl_pct", "mean"),
                avg_hit_h=("t2_hit_h", "mean")).round(2)
            st.dataframe(by_src, use_container_width=True)

        with s2:
            st.markdown("**🔖 By Model Version**")
            by_ver = valid_closed.groupby("model_version").agg(
                trades=("t1_pnl_pct", "count"),
                T1_win_pct=("t1_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T1_avg_net=("t1_pnl_pct", "mean"),
                T2_win_pct=("t2_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T2_avg_net=("t2_pnl_pct", "mean")).round(2)
            st.dataframe(by_ver, use_container_width=True)

        g1, g2 = st.columns(2)
        with g1:
            st.markdown("**🛡️ By BTC State (Bullish vs Bearish)**")
            by_btc = valid_closed.groupby("btc_state").agg(
                trades=("t1_pnl_pct", "count"),
                T1_win_pct=("t1_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T1_avg_net=("t1_pnl_pct", "mean"),
                T2_win_pct=("t2_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T2_avg_net=("t2_pnl_pct", "mean")).round(2)
            st.dataframe(by_btc, use_container_width=True)

        with g2:
            st.markdown("**⚠️ By Override Mode (`ON` vs `OFF` vs `RS-mode`)**")
            by_ov = valid_closed.groupby("override").agg(
                trades=("t1_pnl_pct", "count"),
                T1_win_pct=("t1_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T1_avg_net=("t1_pnl_pct", "mean"),
                T2_win_pct=("t2_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                T2_avg_net=("t2_pnl_pct", "mean")).round(2)
            st.dataframe(by_ov, use_container_width=True)

    if not closed.empty:
        st.markdown("**📜 All Closed Practice Trades**")
        st.caption(LEGEND)
        wins_c = int((closed["t1_status"] == "TP").sum())
        loss_c = int((closed["t1_status"] == "SL").sum())
        exp_c = int(closed["t1_status"].isin(["EXPIRED", "NO_DATA"]).sum())
        b1, b2, b3 = st.columns(3)
        b1.markdown(f"<div style='background:#d7f5e3;color:#0b6b3a;padding:10px;border-radius:8px;text-align:center;font-weight:700'>✅ Wins (T1): {wins_c}</div>", unsafe_allow_html=True)
        b2.markdown(f"<div style='background:#fde0e0;color:#a11a1a;padding:10px;border-radius:8px;text-align:center;font-weight:700'>❌ Losses (SL): {loss_c}</div>", unsafe_allow_html=True)
        b3.markdown(f"<div style='background:#eceff1;color:#455a64;padding:10px;border-radius:8px;text-align:center;font-weight:700'>⌛ Expired / No Data: {exp_c}</div>", unsafe_allow_html=True)
        st.write("")

        disp_closed = closed.sort_values("closed_at", ascending=False).copy()
        disp_closed["entry"] = _fmt_col(disp_closed["entry"])
        cols_show = ["symbol", "source", "model_version", "btc_state", "override", "score_n", "entry",
                     "est_hours", "est_hours_alt", "t1_status", "t1_pnl_pct", "t1_hit_h",
                     "t2_status", "t2_pnl_pct", "t2_hit_h", "t2_verdict"]
        styled_closed = style_trades(
            disp_closed[cols_show],
            status_pnl=[("t1_status", "t1_pnl_pct"), ("t2_status", "t2_pnl_pct")],
            pnl_cols=["t1_pnl_pct", "t2_pnl_pct"],
            lead_col="symbol", lead_pnl="t1_pnl_pct"
        )
        st.dataframe(styled_closed, use_container_width=True, hide_index=True)

    st.markdown("#### 💾 Backup & Restore")
    st.download_button("⬇ Backup CSV", raw.to_csv(index=False), "paper_trades.csv", key="pt_dl")
    up = st.file_uploader("⬆ Restore backup", type="csv", key="pt_up")
    if up is not None and st.button("Restore now", key="pt_restore"):
        new = pd.read_csv(up, dtype=str, keep_default_na=False)
        ps.save(new)
        st.success("فائل کامیابی سے بحال ہو گئی ہے، اب صفحہ ریفریش کریں۔")
