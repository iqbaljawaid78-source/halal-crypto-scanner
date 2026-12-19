import streamlit as st
import pandas as pd
import paper_store as ps
from paper_engine import diagnose_symbol
from helpers import fmt_price
from trade_style import LEGEND, style_trades
from audit_view import render_audit, _local
from momentum_guard import apply_momentum_safeguards

NUM = ["entry", "sl", "t1", "t2", "est_hours", "est_hours_alt", "score_n", "capital",
       "exit_price", "hit_hours", "pnl_pct", "pnl_usdt", "runup_pct", "drawdown_pct",
       "t1_pnl_pct", "t1_pnl_usdt", "t1_hit_h", "t2_pnl_pct", "t2_pnl_usdt", "t2_hit_h",
       "vol_ratio", "candles_used"]

def _fmt_col(s):
    return s.apply(lambda x: fmt_price(x) if pd.notnull(x) and x > 0 else "—")

def render_paper_tab(signals, fee_pct, capital, override_used=False):
    st.subheader("🧪 Practice Trading")
    if signals:
        labels = {f"{s['symbol']} · {s['score_n']}/5 ({s['score_pts']})": s for s in signals}
        c1, c2 = st.columns([3.5, 1.5])
        pick = c1.selectbox("Select Signal", list(labels), key="pt_pick")
        c2.write("")
        if c2.button("▶ Start Practice Trade", key="pt_start", use_container_width=True, type="primary"):
            ok, msg = ps.add_trade(labels[pick], capital, fee_pct, override_used, source="main")
            (st.success if ok else st.warning)(msg)

        st.markdown("#### ⚡ Momentum 1% Scalp Setups (RSI 65 کے قریب تازہ بریک آؤٹ پہلے)")
        mom_sigs = [s for s in signals if s.get("is_momentum")]
        if mom_sigs:
            mom_sigs.sort(key=lambda x: (
                float(x.get("rsi_15m", 99) or 99) > 70.0,
                float(x.get("mom_fresh_dist", abs(float(x.get("rsi_15m", 99) or 99) - 65.0))),
                -float(x.get("vol_ratio", 0) or 0)
            ))
            m_labels = {}
            for s in mom_sigs:
                guarded = apply_momentum_safeguards(s, fee_pct, df_15m=s.get("m15_df"), rsi_15m=s.get("rsi_15m"))
                r15 = guarded.get("rsi_15m")
                r_badge = f"RSI {r15} ({'🟢 Fresh' if (r15 is not None and r15 <= 70) else '🚨 >70'})" if r15 is not None else "RSI —"
                rr_txt = f"Net R/R {guarded.get('net_rr', 0)}x"
                ema_txt = f"EMA20 {guarded.get('ema20_dist_pct', 0):+.2f}%"
                m_labels[f"⚡ {s['symbol']} · {r_badge} · Vol {s['vol_ratio']}x · {rr_txt} · {ema_txt}"] = guarded

            mc1, mc2 = st.columns([3.5, 1.5])
            mpick = mc1.selectbox("Select Momentum Coin", list(m_labels), key="pt_mom_pick")
            mc2.write("")

            selected_mom = m_labels[mpick]
            m_col1, m_col2, m_col3 = st.columns(3)
            m_col1.metric("Net R/R (After Fee)", f"{selected_mom.get('net_rr', 0)}x")
            m_col2.metric("15m EMA20 Distance", f"{selected_mom.get('ema20_dist_pct', 0):+.2f}%")
            rsi_val = selected_mom.get("rsi_15m")
            m_col3.metric("15m RSI(14)", f"{rsi_val}" if rsi_val is not None else "—")

            for w in selected_mom.get("mom_warnings", []):
                st.warning(w)

            if mc2.button("⚡ Start 1% Scalp Trade", key="pt_mom_start", use_container_width=True):
                msig = dict(selected_mom)
                msig["t1"] = msig.get("mom_t1", msig.get("t1"))
                msig["t2"] = msig.get("mom_t1", msig.get("t2"))
                ok, msg = ps.add_trade(msig, capital, fee_pct, override_used, source="MOM")
                (st.success if ok else st.warning)(msg)
        else:
            st.caption("ℹ️ اس وقت کسی کوائن میں 2x والیوم کے ساتھ مومنٹم بریک آؤٹ (RSI 65–80) موجود نہیں ہے۔ تازہ سگنلز کے لیے لائیو اسکینر چلائیں۔")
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

    is_nodata_status = df["status"] == "NO_DATA"
    open_all = df[df["status"] == "OPEN"].copy()
    c_cnt_all = open_all["candles_used"].fillna(0).astype(int)
    open_ = open_all[c_cnt_all > 0].copy()
    nodata_open = open_all[c_cnt_all == 0].copy()
    nodata_closed = df[is_nodata_status].copy()
    closed = df[df["status"].isin(["TP", "SL", "EXPIRED"])].copy()

    st.markdown("#### ⏳ Open Trades")
    if open_.empty:
        st.caption("اس وقت کوئی فعال کھلا ٹریڈ موجود نہیں۔")
    else:
        st.caption(LEGEND)
        o_disp = pd.DataFrame(index=open_.index)
        o_disp["symbol"] = open_["symbol"]
        o_disp["source"] = open_["source"].replace("", "—")
        o_disp["t1_status"] = open_["t1_status"]
        o_disp["t2_status"] = open_["t2_status"]
        o_disp["floating_%"] = open_["pnl_pct"]
        o_disp["runup_%"] = open_["runup_pct"]
        o_disp["drawdown_%"] = open_["drawdown_pct"]
        o_disp["candles_used"] = open_["candles_used"].fillna(0).astype(int)
        for col in ["entry", "sl", "t1", "t2"]:
            o_disp[col] = _fmt_col(open_[col])
        o_disp["model_version"] = open_["model_version"].replace("", "—")
        o_disp["override"] = open_["override"].replace("", "—")
        o_disp["opened_at"] = _local(open_["opened_at"])

        sty_o = style_trades(
            o_disp,
            status_pnl=[("t1_status", "floating_%"), ("t2_status", "floating_%")],
            pnl_cols=["floating_%", "runup_%", "drawdown_%"],
            lead_col="symbol", lead_pnl="floating_%"
        )
        sty_o = sty_o.format({
            "floating_%": lambda x: f"{x:+.2f}%" if pd.notnull(x) else "—",
            "runup_%": lambda x: f"{x:+.2f}%" if pd.notnull(x) else "—",
            "drawdown_%": lambda x: f"{x:+.2f}%" if pd.notnull(x) else "—",
        })
        st.dataframe(sty_o, use_container_width=True, hide_index=True)

    nodata_all = pd.concat([nodata_open, nodata_closed], ignore_index=True)
    if not nodata_all.empty:
        with st.expander(f"📡 NO_DATA / Dead Feed Trades ({len(nodata_all)})"):
            nd_disp = pd.DataFrame({
                "symbol": nodata_all["symbol"],
                "exchange": nodata_all["exchange"],
                "status": ["NO_DATA"] * len(nodata_all),
                "candles_used": [0] * len(nodata_all),
                "opened_at": _local(nodata_all["opened_at"])
            })
            st.dataframe(style_trades(nd_disp, status_pnl=[("status", None)]), use_container_width=True, hide_index=True)
            if st.button("Check Candle API Now", key="diag_btn"):
                diag_list = []
                for _, zr in nodata_all.iterrows():
                    d_info = diagnose_symbol(zr["symbol"], zr["exchange"])
                    for iv in ["5m", "1h"]:
                        diag_list.append({
                            "Coin": zr["symbol"], "Exchange": zr["exchange"], "Timeframe": iv,
                            "HTTP Status": d_info[iv]["status"], "Candles": d_info[iv]["count"],
                            "Last Candle": d_info[iv]["last_time"], "URL": d_info[iv]["url"]
                        })
                st.dataframe(pd.DataFrame(diag_list), use_container_width=True, hide_index=True)

    st.markdown("#### 📊 Audit")
    render_audit(closed)

    st.markdown("#### 💾 Backup & Restore")
    st.download_button("⬇ Backup CSV", raw.to_csv(index=False), "paper_trades.csv", key="pt_dl")
    up = st.file_uploader("⬆ Restore backup", type="csv", key="pt_up")
    if up is not None and st.button("Restore now", key="pt_restore"):
        ps.save(pd.read_csv(up, dtype=str, keep_default_na=False))
        st.success("فائل کامیابی سے بحال ہو گئی ہے، اب صفحہ ریفریش کریں۔")

