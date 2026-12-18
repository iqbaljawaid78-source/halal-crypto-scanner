import streamlit as st
import pandas as pd
import paper_store as ps
from helpers import fmt_price

NUM = ["entry", "sl", "t1", "t2", "est_hours", "score_n", "capital", "exit_price",
       "hit_hours", "pnl_pct", "pnl_usdt", "runup_pct", "drawdown_pct"]

def _fmt_col(s):
    return s.apply(lambda x: fmt_price(x) if pd.notnull(x) and x > 0 else "—")

def render_paper_tab(signals, fee_pct, capital):
    st.subheader("🧪 Practice Trading")

    if signals:
        labels = {f"{s['symbol']} · {s['score_n']}/5 ({s['score_pts']})": s for s in signals}
        c1, c2, c3 = st.columns([3, 2, 2])
        pick = c1.selectbox("Signal", list(labels), key="pt_pick")
        target = c2.radio("Exit at", ["T1", "T2"], horizontal=True, key="pt_target")
        c3.write("")
        if c3.button("▶ Start practice trade", key="pt_start", use_container_width=True):
            ok, msg = ps.add_trade(labels[pick], target, capital, fee_pct)
            (st.success if ok else st.warning)(msg)
    else:
        st.info("پہلے Live Scanner میں اسکین چلائیں، پھر یہاں سگنل چنیں۔")

    if st.button("🔄 Refresh results", key="pt_refresh"):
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

    st.markdown("#### ⏳ Open trades")
    if open_.empty:
        st.caption("کوئی کھلا ٹریڈ نہیں۔")
    else:
        for col in ["entry", "sl", "t1", "t2"]:
            open_[col] = _fmt_col(open_[col])
        st.dataframe(open_[["symbol", "opened_at", "entry", "sl", "t1", "t2",
                            "exit_target", "est_hours", "pnl_pct", "runup_pct",
                            "drawdown_pct"]].rename(columns={"pnl_pct": "floating_net_%"}),
                     use_container_width=True, hide_index=True)

    st.markdown("#### 📊 Audit")
    if closed.empty:
        st.caption("ابھی کوئی مکمل ٹریڈ نہیں۔")
    else:
        n = len(closed)
        wins = closed[closed["pnl_pct"] > 0]
        losses = closed[closed["pnl_pct"] <= 0]
        gross_loss = abs(losses["pnl_usdt"].sum())
        pf = (wins["pnl_usdt"].sum() / gross_loss) if gross_loss else float("inf")
        tp = closed[closed["status"] == "TP"]
        m = st.columns(5)
        m[0].metric("Trades", n)
        m[1].metric("Win rate", f"{len(wins) / n * 100:.0f}%")
        m[2].metric("Avg net/trade", f"{closed['pnl_pct'].mean():+.2f}%")
        m[3].metric("Total P/L", f"{closed['pnl_usdt'].sum():+.2f} USDT")
        m[4].metric("Profit factor", "∞" if pf == float("inf") else f"{pf:.2f}")
        if n < 30:
            st.warning(f"صرف {n} ٹریڈ: نمونہ بہت چھوٹا ہے، ابھی نتیجہ اخذ نہ کریں (کم از کم 30 سے 50 چاہییں)۔")

        if not tp.empty:
            st.caption(f"⏱ ٹارگٹ تک اوسط وقت: {tp['hit_hours'].mean():.1f}h "
                       f"| اوسط تخمینہ: {tp['est_hours'].mean():.1f}h")

        by = closed.groupby("score_n").agg(
            trades=("pnl_pct", "count"),
            win_pct=("pnl_pct", lambda x: round((x > 0).mean() * 100)),
            avg_net_pct=("pnl_pct", "mean"),
            avg_hours=("hit_hours", "mean")).round(2)
        st.markdown("**ٹائر کے حساب سے**")
        st.dataframe(by, use_container_width=True)

        st.markdown("**تمام مکمل ٹریڈز**")
        disp_closed = closed.sort_values("closed_at", ascending=False).copy()
        for col in ["entry", "exit_price"]:
            disp_closed[col] = _fmt_col(disp_closed[col])
        st.dataframe(
            disp_closed[["symbol", "score_n", "exit_target", "status", "entry", "exit_price",
                         "est_hours", "hit_hours", "time_verdict", "pnl_pct", "pnl_usdt",
                         "runup_pct", "drawdown_pct"]],
            use_container_width=True, hide_index=True)

    st.markdown("#### 💾 Backup")
    st.download_button("⬇ Backup CSV", raw.to_csv(index=False),
                       "paper_trades.csv", key="pt_dl")
    up = st.file_uploader("⬆ Restore backup", type="csv", key="pt_up")
    if up is not None and st.button("Restore now", key="pt_restore"):
        new = pd.read_csv(up, dtype=str, keep_default_na=False)
        if set(ps.COLS).issubset(new.columns):
            ps.save(new[ps.COLS])
            st.success("بحال ہو گیا، صفحہ ریفریش کریں۔")
        else:
            st.error("فائل کا فارمیٹ درست نہیں۔")
