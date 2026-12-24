import streamlit as st
import pandas as pd
import paper_store as ps
from paper_engine import diagnose_symbol
from helpers import fmt_price
from trade_style import LEGEND, style_trades
from audit_view import render_audit, _local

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

        sel_main = labels[pick]
        st.caption(
            f"📌 **{sel_main['symbol']} Signal:** Buy `{fmt_price(sel_main['entry'])}` | "
            f"SL `{fmt_price(sel_main['sl'])}` (-{sel_main['sl_pct']:.2f}%) | "
            f"T1 `{fmt_price(sel_main['t1'])}` | T2 `{fmt_price(sel_main['t2'])}`"
        )

        confirmed_mom = [s for s in signals if s.get("is_momentum")]
        if confirmed_mom:
            confirmed_mom.sort(key=lambda x: (
                float(x.get("rsi_15m", 99) or 99) > 70.0,
                abs(float(x.get("rsi_15m", 99) or 99) - 65.0),
                -float(x.get("vol_ratio", 0) or 0)
            ))
            st.markdown("#### ⚡ Momentum Scalp Setups (Confirmed)")
            m_labels = {
                f"⚡ {s['symbol']} · RSI {s.get('rsi_15m', '—')} · Vol {s['vol_ratio']}x": s
                for s in confirmed_mom
            }
            mc1, mc2, mc3 = st.columns([2.8, 1.35, 1.35])
            mpick = mc1.selectbox("Select Momentum Coin", list(m_labels), key="pt_mom_pick")
            mc2.write("")
            mc3.write("")

            sel_m = m_labels[mpick]
            m2_sl = sel_m.get("mom2_sl", sel_m["sl"])
            m2_t1 = sel_m.get("mom2_t1", sel_m["mom_t1"])
            st.caption(
                f"⚡ **{sel_m['symbol']} Levels:** Buy `{fmt_price(sel_m['entry'])}` || "
                f"**MOM:** SL `{fmt_price(sel_m['sl'])}` / Target `{fmt_price(sel_m['mom_t1'])}` (+1.0% net) || "
                f"**MOM2:** SL `{fmt_price(m2_sl)}` / Target `{fmt_price(m2_t1)}` (+1.2% net)"
            )

            if mc2.button("⚡ Start MOM (1.0%)", key="pt_mom_start", use_container_width=True):
                msig = dict(sel_m)
                msig["t1"] = msig["mom_t1"]
                msig["t2"] = msig["mom_t1"]
                ok, msg = ps.add_trade(msig, capital, fee_pct, override_used, source="MOM")
                (st.success if ok else st.warning)(msg)
            if mc3.button("⚡ Start MOM2 (1.2%)", key="pt_mom2_start", use_container_width=True):
                msig2 = dict(sel_m)
                msig2["sl"] = m2_sl
                msig2["t1"] = m2_t1
                msig2["t2"] = m2_t1
                ok, msg = ps.add_trade(msig2, capital, fee_pct, override_used, source="MOM2")
                (st.success if ok else st.warning)(msg)
        else:
            building_mom = [
                s for s in signals
                if float(s.get("rsi_15m", 0) or 0) >= 58.0
                and float(s.get("vol_ratio", 0) or 0) >= 1.2
                and float(s.get("rsi_15m_slope3", 0) or 0) >= 0.0
            ]
            building_mom.sort(key=lambda x: (
                float(x.get("rsi_15m", 99) or 99),
                -float(x.get("vol_ratio", 0) or 0)
            ))
            if building_mom:
                st.markdown("#### ⚡ Building Momentum (RSI >= 58) — `not a confirmed signal`")
                f_labels = {
                    f"⚡ {s['symbol']} · RSI {s.get('rsi_15m', '—')} · Vol {s['vol_ratio']}x (not a confirmed signal)": s
                    for s in building_mom[:15]
                }
                fc1, fc2 = st.columns([3.5, 1.5])
                fpick = fc1.selectbox("Select Candidate", list(f_labels), key="pt_momf_pick")
                fc2.write("")

                sel_f = f_labels[fpick]
                st.caption(
                    f"⚠️ **not a confirmed signal — {sel_f['symbol']} Levels:** Buy `{fmt_price(sel_f['entry'])}` | "
                    f"SL `{fmt_price(sel_f['sl'])}` | Target `{fmt_price(sel_f['mom_t1'])}` (+1.0% net)"
                )

                if fc2.button("⚡ Start MOM-F Trade", key="pt_momf_start", use_container_width=True):
                    fsig = dict(sel_f)
                    fsig["t1"] = fsig["mom_t1"]
                    fsig["t2"] = fsig["mom_t1"]
                    ok, msg = ps.add_trade(fsig, capital, fee_pct, override_used, source="MOM-F")
                    (st.success if ok else st.warning)(msg)
    else:
        st.info("پہلے لائیو اسکینر میں اسکین چلائیں، پھر یہاں سگنل چنیں۔")
    if st.button("🔄 Refresh Results", key="pt_refresh"):
        n, errs = ps.refresh_open_trades()
        st.metric("چیک کیے گئے ٹریڈز", n)
        for e in errs:
            st.warning(e)
    inc_arch = st.checkbox("📦 Include Archive Tabs (پرانے ہفتہ وار آرکائیو ٹیبز بھی آڈٹ میں شامل کریں)", value=False, key="pt_inc_arch")
    raw = ps.load_with_archives(include_archives=inc_arch)
    df = raw.copy()
    for c in NUM:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    is_nodata_status = df["status"] == "NO_DATA"
    open_all = df[df["status"] == "OPEN"].copy()
    c_cnt_all = open_all["candles_used"].fillna(0).astype(int)
    open_ = open_all[c_cnt_all > 0].copy()
    nodata_open = open_all[c_cnt_all == 0].copy()
    nodata_closed = df[is_nodata_status].copy()
    closed = df[df["status"].isin(["TP", "BE", "SL", "EXPIRED"])].copy()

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
    b_c1, b_c2 = st.columns([1.4, 2.6])
    with b_c1:
        st.download_button("⬇ Backup CSV", raw.to_csv(index=False), "paper_trades.csv", key="pt_dl", use_container_width=True)
    with b_c2:
        st.warning("last backup reminder: download a backup before every code change")

    up = st.file_uploader("⬆ Restore backup (Merge by id — does not overwrite)", type="csv", key="pt_up")
    if up is not None:
        try:
            up_df = pd.read_csv(up, dtype=str, keep_default_na=False)
            ok_v, v_msg, stats = ps.preview_merge_restore(up_df)
            if not ok_v:
                st.error(v_msg)
            else:
                st.info(
                    f"**Merge Preview:** current rows: **{stats['current_rows']}** / "
                    f"uploaded rows: **{stats['uploaded_rows']}** / "
                    f"new rows added: **{stats['new_rows']}** / "
                    f"duplicates skipped: **{stats['skipped_dups']}**"
                )
                confirm_merge = st.checkbox(
                    "Confirm merge into paper_trades.csv (existing rows will NOT be overwritten)",
                    value=False,
                    key="pt_confirm_merge"
                )
                if st.button("✅ Confirm & Merge Restore", key="pt_restore", disabled=not confirm_merge):
                    ok_m, m_msg = ps.apply_merge_restore(up_df)
                    if ok_m:
                        st.success(m_msg)
                        st.rerun()
                    else:
                        st.error(m_msg)
        except Exception as e:
            st.error(f"CSV پڑھنے میں خرابی: {e}")

    st.markdown("#### 🛠️ Maintenance & Weekly Archive (Two-Step Confirmed)")
    r_c1, r_c2 = st.columns(2)
    with r_c1:
        if st.button("🔍 Dry Run: Preview btc_tier Repair", key="pt_repair_dry", use_container_width=True):
            m_cnt, u_cnt = ps.preview_repair_unknown_btc_tiers()
            st.info(f"**Dry Run:** `{m_cnt}` rows match an exact `scan_id` in `scans` and will be updated; `{u_cnt}` unmatched rows will remain `UNKNOWN`.")
    with r_c2:
        if st.button("🩹 Apply Exact scan_id Repair", key="pt_repair_tier", use_container_width=True):
            _, r_msg = ps.repair_unknown_btc_tiers()
            st.success(r_msg)
            st.rerun()

    if st.button("🔍 Archive Dry Run (Preview >7d Closed)", key="pt_arch_dry", use_container_width=True):
        tot_a, by_w = ps.preview_archive_dry_run(keep_days=7)
        if tot_a == 0:
            st.info("Dry Run: 7 دن سے پرانی کوئی بند ٹریڈ موجود نہیں۔")
        else:
            details = ", ".join([f"{k}: {v} rows" for k, v in by_w.items()])
            st.info(f"**Dry Run Preview:** {tot_a} بند قطاریں ان ٹیبز میں منتقل ہوں گی: `{details}` (ابھی کچھ منتقل یا حذف نہیں ہوا)۔")

    a_c1, a_c2 = st.columns(2)
    with a_c1:
        if st.button("1️⃣ Copy to Archive Tabs (archive_YYYY_WW)", key="pt_arch_copy", use_container_width=True):
            ok_c, msg_c = ps.copy_closed_to_archive_tabs(keep_days=7)
            (st.success if ok_c else st.error)(msg_c)
    with a_c2:
        confirm_del_arch = st.checkbox("Confirm removal from main sheet (verified in archive tabs)", key="pt_arch_del_chk")
        if st.button("2️⃣ Remove Verified Archived Rows from Main", key="pt_arch_del", disabled=not confirm_del_arch, use_container_width=True):
            ok_d, msg_d = ps.remove_already_archived_from_main(keep_days=7)
            (st.success if ok_d else st.error)(msg_d)
            if ok_d:
                st.rerun()
