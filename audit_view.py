import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, timezone, timedelta
from helpers import fmt_price
from trade_style import style_trades

PKT = timezone(timedelta(hours=5))

def _local(series):
    out = []
    for val in series:
        try:
            dt = datetime.fromisoformat(str(val))
            out.append(dt.astimezone(PKT).strftime("%d-%b %H:%M"))
        except Exception:
            out.append(str(val))
    return out

def _attach_computed_r(df):
    out = df.copy()
    entry = pd.to_numeric(out["entry"], errors="coerce")
    sl = pd.to_numeric(out["sl"], errors="coerce")
    fee = pd.to_numeric(out["fee_pct"], errors="coerce").fillna(0.0)
    t1_pnl = pd.to_numeric(out["t1_pnl_pct"], errors="coerce")
    t2_pnl = pd.to_numeric(out["t2_pnl_pct"], errors="coerce")

    sl_pct = ((entry - sl) / entry) * 100.0
    denom = sl_pct + fee
    valid_denom = denom.where(denom > 0.0, np.nan)

    out["_r_t1"] = t1_pnl / valid_denom
    out["_r_t2"] = t2_pnl / valid_denom
    return out

def _max_drawdown_r(r_series):
    s = pd.to_numeric(r_series, errors="coerce").dropna()
    if s.empty:
        return None
    cum = s.cumsum()
    peak = cum.cummax()
    dd = cum - peak
    return float(dd.min())

def _calc_group_stats(sub_df):
    total = len(sub_df)
    if total == 0:
        return None
    tp_cnt = int((sub_df["status"] == "TP").sum())
    be_cnt = int((sub_df["status"] == "BE").sum())
    sl_cnt = int((sub_df["status"] == "SL").sum())
    exp_cnt = int((sub_df["status"] == "EXPIRED").sum())
    t1_hits = int((sub_df["t1_status"] == "TP").sum())

    resolved_denom = tp_cnt + sl_cnt
    win_resolved = (tp_cnt / resolved_denom * 100) if resolved_denom > 0 else 0.0
    win_all_non = (tp_cnt / total) * 100
    t1_rate = (t1_hits / total) * 100

    net_usdt = pd.to_numeric(sub_df["pnl_usdt"], errors="coerce").fillna(0.0).sum()
    avg_pnl = pd.to_numeric(sub_df["pnl_pct"], errors="coerce").fillna(0.0).mean()
    avg_h = pd.to_numeric(sub_df["hit_hours"], errors="coerce").dropna().mean()

    r1_s = pd.to_numeric(sub_df["_r_t1"], errors="coerce").dropna() if "_r_t1" in sub_df.columns else pd.Series(dtype=float)
    r2_s = pd.to_numeric(sub_df["_r_t2"], errors="coerce").dropna() if "_r_t2" in sub_df.columns else pd.Series(dtype=float)
    avg_r1 = float(r1_s.mean()) if not r1_s.empty else None
    avg_r2 = float(r2_s.mean()) if not r2_s.empty else None
    dd_r1 = _max_drawdown_r(r1_s)
    dd_r2 = _max_drawdown_r(r2_s)

    return {
        "Trades": total,
        "TP": tp_cnt,
        "BE": be_cnt,
        "SL": sl_cnt,
        "Expired": exp_cnt,
        "T1 Hit %": f"{t1_rate:.1f}%",
        "Win % (TP vs SL)": f"{win_resolved:.1f}%",
        "Win % (Incl. Exp/BE)": f"{win_all_non:.1f}%",
        "Avg T1 R": f"{avg_r1:+.2f}R" if avg_r1 is not None else "—",
        "Avg T2 R": f"{avg_r2:+.2f}R" if avg_r2 is not None else "—",
        "Max DD (T1/T2 R)": f"{dd_r1:.2f}R / {dd_r2:.2f}R" if (dd_r1 is not None and dd_r2 is not None) else "—",
        "Net PnL ($)": f"${net_usdt:+.2f}",
        "Avg PnL %": f"{avg_pnl:+.2f}%",
        "Avg Hours": f"{avg_h:.1f}h" if pd.notnull(avg_h) else "—"
    }
def render_audit(closed_df):
    if closed_df is None or closed_df.empty:
        st.info("ابھی کوئی بند شدہ ٹریڈ موجود نہیں ہے جس کا آڈٹ کیا جا سکے۔")
        return

    df = _attach_computed_r(closed_df)

    versions = sorted([v for v in df["model_version"].astype(str).unique() if v.strip()], reverse=True)
    if not versions:
        versions = ["unknown"]

    f_col1, f_col2 = st.columns([2, 3])
    with f_col1:
        ver_choice = st.selectbox(
            "🧬 Model Version (الگ آڈٹ):",
            versions,
            index=0,
            key="audit_model_ver_filter"
        )
    with f_col2:
        tf_choice = st.radio(
            "📅 دورانیہ منتخب کریں:",
            ["1 دن (24h)", "7 دن (1W)", "30 دن (1M)", "All (مکمل)"],
            index=3,
            horizontal=True,
            key="audit_tf_filter"
        )

    df = df[df["model_version"].astype(str) == ver_choice].copy()
    from health_report import derive_rules_epoch, get_current_rules_hash
    cur_hash = get_current_rules_hash()
    df["rules_epoch"] = [derive_rules_epoch(x) for x in df["opened_at"]]
    epoch_choice = st.radio(
        "🧬 Rules Epoch (opened_at):",
        ["v3c (2026-12-22+)", "v3b (2026-12-20..21)", "v3a (Before 2026-12-20)", "All Epochs"],
        index=0,
        horizontal=True,
        key="audit_rules_epoch_filter"
    )
    if epoch_choice.startswith("v3c"):
        df = df[df["rules_epoch"] == "v3c"].copy()
    elif epoch_choice.startswith("v3b"):
        df = df[df["rules_epoch"] == "v3b"].copy()
    elif epoch_choice.startswith("v3a"):
        df = df[df["rules_epoch"] == "v3a"].copy()
    now = datetime.now(timezone.utc)
    cutoff_map = {
        "1 دن (24h)": now - timedelta(days=1),
        "7 دن (1W)": now - timedelta(days=7),
        "30 دن (1M)": now - timedelta(days=30),
        "All (مکمل)": None
    }
    cutoff = cutoff_map[tf_choice]

    if cutoff is not None:
        keep_idx = []
        for idx, r in df.iterrows():
            ts_str = r.get("closed_at") or r.get("opened_at")
            try:
                dt = datetime.fromisoformat(str(ts_str))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if dt >= cutoff:
                    keep_idx.append(idx)
            except Exception:
                pass
        df = df.loc[keep_idx].copy()

    if df.empty:
        st.warning(f"منتخب کردہ ورژن (`{ver_choice}`) اور دورانیے ({tf_choice}) میں کوئی بند ٹریڈ نہیں ملی۔")
        return

    strategy_df = df[~df["source"].astype(str).isin(["shadow", "CTRL", "feed", "feed_old", "feed_rest", "feed_old_rest"])].copy()

    st.markdown(f"##### 🏆 مجموعی خلاصہ — `{ver_choice}` (Excluding Shadow, CTRL & Feed Cohorts)")
    overall = _calc_group_stats(strategy_df)
    if overall:
        c1, c2, c3, c4, c5, c6 = st.columns(6)
        c1.metric("Total Closed", overall["Trades"], f"BE: {overall['BE']} | Exp: {overall['Expired']}")
        c2.metric("Win Rate (TP vs SL)", overall["Win % (TP vs SL)"], f"{overall['TP']} TP / {overall['TP'] + overall['SL']} resolved")
        c3.metric("Avg R (T1 / T2)", f"{overall['Avg T1 R']} / {overall['Avg T2 R']}", f"Max DD: {overall['Max DD (T1/T2 R)']}")
        c4.metric("T1 Hit Rate", overall["T1 Hit %"])
        c5.metric("Net Profit / Loss", overall["Net PnL ($)"], f"Avg {overall['Avg PnL %']}")
        c6.metric("Avg Duration", overall["Avg Hours"])
    else:
        st.info("اس دورانیے میں ابھی صرف Shadow / CTRL / Feed ٹریڈز بند ہوئی ہیں۔")

    if not strategy_df.empty:
        st.markdown("##### 📊 مجموعی نتائج اور کوائنز کا چارٹ (TP / SL / EXPIRED)")
        ch_col1, ch_col2 = st.columns([1.2, 2.3])

        with ch_col1:
            st.caption("مجموعی TP / SL / EXPIRED")
            overall_counts = pd.DataFrame({
                "TP": [int((strategy_df["status"] == "TP").sum())],
                "SL": [int((strategy_df["status"] == "SL").sum())],
                "EXPIRED": [int((strategy_df["status"] == "EXPIRED").sum())]
            }, index=["Total"])
            st.bar_chart(overall_counts[["TP", "SL", "EXPIRED"]], color=["#2e7d32", "#c62828", "#9e9e9e"], height=260)

        with ch_col2:
            st.caption("کوائنز کے لحاظ سے TP / SL / EXPIRED")
            coin_groups = []
            for sym, grp in strategy_df.groupby("symbol"):
                tp_c = int((grp["status"] == "TP").sum())
                be_c = int((grp["status"] == "BE").sum())
                sl_c = int((grp["status"] == "SL").sum())
                ex_c = int((grp["status"] == "EXPIRED").sum())
                pnl_s = pd.to_numeric(grp["pnl_usdt"], errors="coerce").fillna(0.0).sum()
                coin_groups.append({
                    "Coin": sym,
                    "Total": len(grp),
                    "TP": tp_c,
                    "BE": be_c,
                    "SL": sl_c,
                    "EXPIRED": ex_c,
                    "Net PnL ($)": round(pnl_s, 2)
                })
            coin_df = pd.DataFrame(coin_groups).sort_values(by=["Total", "TP"], ascending=False)
            st.bar_chart(coin_df.set_index("Coin")[["TP", "SL", "EXPIRED"]], color=["#2e7d32", "#c62828", "#9e9e9e"], height=260)

        with st.expander(f"🪙 کوائنز کے لحاظ سے مکمل جدول ({len(coin_df)} Coins)"):
            st.dataframe(coin_df, use_container_width=True, hide_index=True)

st.markdown(f"##### 📂 کیٹیگری اور کنٹرول موازنہ — Epoch {epoch_choice}| Hash{cur_hash}")
    src_col = df["source"].astype(str)

    categories = [
        ("🟢 Bullish Market Setups (Excl. Shadow/CTRL/Feed)", strategy_df[strategy_df["btc_state"].astype(str).str.upper() == "BULLISH"]),
        ("🔴 Bearish Market Setups (Excl. Shadow/CTRL/Feed)", strategy_df[strategy_df["btc_state"].astype(str).str.upper() == "BEARISH"]),
        ("📌 Actionable Scanner (Auto/Main)", df[src_col.isin(["auto", "main", "legacy"])]),
        ("🎯 Feed Top-N (Ranks 1–3)", df[src_col == "feed"]),
        ("📋 Feed Rest (Ranks 4–6)", df[src_col == "feed_rest"]),
        ("👥 Shadow (Score >= 2, Rejected)", df[src_col == "shadow"]),
        ("🎲 CTRL (10 Random Baseline)", df[src_col == "CTRL"]),
        ("⚡ Momentum MOM (1.0% / SL 1.5%)", df[src_col.isin(["MOM", "momentum"])]),
        ("⚡ Momentum MOM2 (1.2% / SL 1.0%)", df[src_col == "MOM2"]),
        ("⚡ Momentum MOM-F (Unconfirmed)", df[src_col == "MOM-F"]),
        ("🧭 BTC-Independent (RS)", df[src_col == "RS"]),
        ("🚀 Top Movers (TOP)", df[src_col == "TOP"]),
    ]

    cat_rows = []
    for label, sub in categories:
        stats = _calc_group_stats(sub)
        if stats:
            row = {"Category": label}
            row.update(stats)
            cat_rows.append(row)

    if cat_rows:
        st.dataframe(pd.DataFrame(cat_rows), use_container_width=True, hide_index=True)


st.markdown(f"##### 🎯 Feed A/B/C Arms — Epoch {epoch_choice}| Hash{cur_hash} (Fresh Gates+Order vs Fresh Order Only vs Old vs CTRL)")
    st.caption("feed_old vs feed_order = effect of ORDER only; feed_order vs feed = effect of GATES")
    feed_comp_groups = [
        ("🎯 Feed Top-N [fresh_v1: Gates + Order] (source='feed')", df[src_col == "feed"]),
        ("🧭 Feed Order Only [Old Gates + Fresh Order] (source='feed_order')", df[src_col == "feed_order"]),
        ("🕰️ Feed Old [Old Gates + Old Order] (source='feed_old')", df[src_col == "feed_old"]),
        ("📋 Feed Rest (source='feed_rest', Ranks 4–6)", df[src_col == "feed_rest"]),
        ("🎲 CTRL (10 Random Baseline)", df[src_col == "CTRL"]),
    ]
    flags_col = df["flags"].astype(str)
    for cat_key, cat_title in [
        ("momentum", "Momentum"),
        ("watchlist", "Watchlist"),
        ("rs", "RS"),
        ("top_movers", "Top Movers"),
    ]:
        feed_comp_groups.append(
            (f"  ↳ Feed (Gates+Order): {cat_title}", df[(src_col == "feed") & (flags_col.str.contains(f"feed_cat_{cat_key}", na=False))])
        )
        feed_comp_groups.append(
            (f"  ↳ Feed Order Only: {cat_title}", df[(src_col == "feed_order") & (flags_col.str.contains(f"feed_cat_{cat_key}", na=False))])
        )
        feed_comp_groups.append(
            (f"  ↳ Feed Old: {cat_title}", df[(src_col == "feed_old") & (flags_col.str.contains(f"feed_cat_{cat_key}", na=False))])
        )

    fc_rows = []
    for fc_label, fc_sub in feed_comp_groups:
        st_f = _calc_group_stats(fc_sub)
        if st_f:
            r_item = {"Cohort": fc_label}
            r_item.update(st_f)
            fc_rows.append(r_item)

    if fc_rows:
        st.dataframe(pd.DataFrame(fc_rows), use_container_width=True, hide_index=True)
    else:
        st.caption("ابھی تک Feed A/B/C بازوؤں کی بند ٹریڈز دستیاب نہیں۔")
    st.markdown("##### 🛡️ BTC Tier تقسیم (Actionable vs Shadow vs CTRL — with R-Multiples)")
    tier_col = df["btc_tier"].astype(str).str.upper().replace("", "UNKNOWN")
    tier_labels = [
        ("🟢 BULLISH", "BULLISH"),
        ("🟡 TIER1_MILD", "TIER1_MILD"),
        ("🟠 TIER2_SEVERE", "TIER2_SEVERE"),
        ("🔴 TIER3_CRASH", "TIER3_CRASH"),
        ("⚪ UNKNOWN (Legacy)", "UNKNOWN"),
    ]
    group_defs = [
        ("Actionable", ~src_col.isin(["shadow", "CTRL", "feed", "feed_old", "feed_rest", "feed_old_rest"])),
        ("Feed Top-N", src_col == "feed"),
        ("Shadow", src_col == "shadow"),
        ("CTRL", src_col == "CTRL"),
    ]
    tier_rows = []
    for t_disp, t_key in tier_labels:
        for g_name, g_mask in group_defs:
            sub_t = df[(tier_col == t_key) & g_mask]
            stats = _calc_group_stats(sub_t)
            if stats:
                row = {"BTC Tier": t_disp, "Group": g_name}
                row.update(stats)
                tier_rows.append(row)

    if tier_rows:
        st.dataframe(pd.DataFrame(tier_rows), use_container_width=True, hide_index=True)
    else:
        st.caption("ابھی تک کسی BTC Tier کی بند ٹریڈ دستیاب نہیں۔")

    with st.expander("📈 Optional What-If Equity Curve (R-Multiple Simulation)"):
        wc1, wc2 = st.columns([2, 2])
        whatif_grp = wc1.selectbox(
            "Select Cohort:",
            ["Actionable (Excl. Shadow/CTRL/Feed)", "Feed Top-N Only", "Shadow Only", "CTRL Only"],
            key="audit_whatif_cohort"
        )
        whatif_risk = wc2.slider("Risk per Trade (% of Equity):", 0.1, 2.0, 0.5, 0.1, key="audit_whatif_risk")
        if whatif_grp == "Feed Top-N Only":
            w_df = df[src_col == "feed"].copy()
        elif whatif_grp == "Shadow Only":
            w_df = df[src_col == "shadow"].copy()
        elif whatif_grp == "CTRL Only":
            w_df = df[src_col == "CTRL"].copy()
        else:
            w_df = strategy_df.copy()

        w_df["_sort_t"] = w_df["closed_at"].replace("", pd.NA).fillna(w_df["opened_at"])
        w_df = w_df.sort_values("_sort_t")
        w_df = w_df[w_df["_r_t1"].notnull() | w_df["_r_t2"].notnull()].copy()

        if w_df.empty:
            st.caption("منتخب گروپ میں What-If چارٹ کے لیے ابھی کافی R ڈیٹا موجود نہیں۔")
        else:
            eq_t1, eq_t2 = [1000.0], [1000.0]
            r_frac = whatif_risk / 100.0
            for _, wr in w_df.iterrows():
                r1_v = float(wr["_r_t1"]) if pd.notnull(wr["_r_t1"]) else 0.0
                r2_v = float(wr["_r_t2"]) if pd.notnull(wr["_r_t2"]) else 0.0
                eq_t1.append(round(eq_t1[-1] * max(0.0, 1.0 + r1_v * r_frac), 2))
                eq_t2.append(round(eq_t2[-1] * max(0.0, 1.0 + r2_v * r_frac), 2))

            curve_df = pd.DataFrame({
                "Trade #": list(range(len(eq_t1))),
                "T1 Equity ($)": eq_t1,
                "T2 Equity ($)": eq_t2,
            }).set_index("Trade #")
            st.line_chart(curve_df, color=["#2e7d32", "#1565c0"], height=260)
            st.caption(
                f"Starting `$1,000.00` at `{whatif_risk:.1f}%` risk/trade over `{len(w_df)}` closed trades ➔ "
                f"**End T1:** `${eq_t1[-1]:,.2f}` | **End T2:** `${eq_t2[-1]:,.2f}` — "
                f"assumes sequential trades; real drawdown can be larger because trades overlap."
            )

    tot_all = len(df)
    tp_all = int((df["status"] == "TP").sum())
    be_all = int((df["status"] == "BE").sum())
    sl_all = int((df["status"] == "SL").sum())
    exp_all = int((df["status"] == "EXPIRED").sum())
    non_exp = tot_all - exp_all

    tp_pct_all = (tp_all / tot_all * 100.0) if tot_all > 0 else 0.0
    sl_pct_all = (sl_all / tot_all * 100.0) if tot_all > 0 else 0.0
    be_pct_all = (be_all / tot_all * 100.0) if tot_all > 0 else 0.0
    exp_pct_all = (exp_all / tot_all * 100.0) if tot_all > 0 else 0.0

    tp_pct_non_exp = (tp_all / non_exp * 100.0) if non_exp > 0 else 0.0
    sl_pct_non_exp = (sl_all / non_exp * 100.0) if non_exp > 0 else 0.0
    be_pct_non_exp = (be_all / non_exp * 100.0) if non_exp > 0 else 0.0

    st.markdown(f"##### 📜 بند ٹریڈز کا خلاصہ اور تفصیلی ریکارڈ ({tot_all})")
    r_m1, r_m2, r_m3, r_m4 = st.columns(4)
    r_m1.metric(
        "کل بند ٹریڈز (Total)",
        f"{tot_all}",
        f"غیر ایکسپائرڈ: {non_exp} | ایکسپائرڈ: {exp_all} ({exp_pct_all:.1f}%)"
    )
    r_m2.metric(
        "ٹارگٹ ہٹ (TP)",
        f"{tp_all} ({tp_pct_all:.1f}%)",
        f"غیر ایکسپائرڈ میں: {tp_pct_non_exp:.1f}% ({tp_all}/{non_exp})"
    )
    r_m3.metric(
        "اسٹاپ لاس (SL)",
        f"{sl_all} ({sl_pct_all:.1f}%)",
        f"غیر ایکسپائرڈ میں: {sl_pct_non_exp:.1f}% ({sl_all}/{non_exp})"
    )
    r_m4.metric(
        "بریک ایون (BE)",
        f"{be_all} ({be_pct_all:.1f}%)",
        f"غیر ایکسپائرڈ میں: {be_pct_non_exp:.1f}% ({be_all}/{non_exp})"
    )

    with st.expander(f"📜 بند ٹریڈز کا تفصیلی ریکارڈ ({tot_all}) — TP: {tp_pct_all:.1f}% ({tp_pct_non_exp:.1f}% غیر ایکسپائرڈ) | SL: {sl_pct_all:.1f}% ({sl_pct_non_exp:.1f}% غیر ایکسپائرڈ)"):
        c_disp = pd.DataFrame(index=df.index)
        c_disp["symbol"] = df["symbol"]
        c_disp["source"] = df["source"]
        c_disp["eval"] = df["eval_version"].replace("", "—")
        c_disp["passed"] = df["passed_filters"].replace("", "—")
        c_disp["reason"] = df["filter_reason"].replace("", "—")
        c_disp["btc"] = df["btc_state"]
        c_disp["btc_tier"] = df["btc_tier"].replace("", "—")
        c_disp["status"] = df["status"]
        c_disp["t1_status"] = df["t1_status"]
        c_disp["t2_status"] = df["t2_status"]
        c_disp["T1_R"] = df["_r_t1"]
        c_disp["T2_R"] = df["_r_t2"]
        c_disp["pnl_%"] = pd.to_numeric(df["pnl_pct"], errors="coerce")
        c_disp["pnl_$"] = pd.to_numeric(df["pnl_usdt"], errors="coerce")
        c_disp["hit_h"] = pd.to_numeric(df["hit_hours"], errors="coerce")
        c_disp["closed_at"] = _local(df["closed_at"])

        sty = style_trades(
            c_disp,
            status_pnl=[("status", "pnl_%"), ("t1_status", "pnl_%"), ("t2_status", "pnl_%")],
            pnl_cols=["pnl_%", "pnl_$"],
            lead_col="symbol", lead_pnl="pnl_%"
        )
        sty = sty.format({
            "T1_R": lambda x: f"{x:+.2f}R" if pd.notnull(x) else "—",
            "T2_R": lambda x: f"{x:+.2f}R" if pd.notnull(x) else "—",
            "pnl_%": lambda x: f"{x:+.2f}%" if pd.notnull(x) else "—",
            "pnl_$": lambda x: f"${x:+.2f}" if pd.notnull(x) else "—",
            "hit_h": lambda x: f"{x:.2f}h" if pd.notnull(x) else "—",
        })
        st.dataframe(sty, use_container_width=True, hide_index=True)
