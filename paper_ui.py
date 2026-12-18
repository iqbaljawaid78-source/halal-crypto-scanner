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
