import streamlit as st
import pandas as pd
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

def _calc_group_stats(sub_df):
    total = len(sub_df)
    if total == 0:
        return None
    tp_cnt = int((sub_df["status"] == "TP").sum())
    sl_cnt = int((sub_df["status"] == "SL").sum())
    exp_cnt = int((sub_df["status"] == "EXPIRED").sum())
    t1_hits = int((sub_df["t1_status"] == "TP").sum())

    win_rate = (tp_cnt / total) * 100
    t1_rate = (t1_hits / total) * 100
    net_usdt = pd.to_numeric(sub_df["pnl_usdt"], errors="coerce").fillna(0.0).sum()
    avg_pnl = pd.to_numeric(sub_df["pnl_pct"], errors="coerce").fillna(0.0).mean()
    avg_h = pd.to_numeric(sub_df["hit_hours"], errors="coerce").dropna().mean()

    return {
        "Trades": total,
        "TP (Full)": tp_cnt,
        "T1 Hit": t1_hits,
        "SL": sl_cnt,
        "Expired": exp_cnt,
        "T1 Win %": f"{t1_rate:.1f}%",
        "Full Win %": f"{win_rate:.1f}%",
        "Net PnL ($)": f"${net_usdt:+.2f}",
        "Avg PnL %": f"{avg_pnl:+.2f}%",
        "Avg Hours": f"{avg_h:.1f}h" if pd.notnull(avg_h) else "—"
    }

def render_audit(closed_df):
    if closed_df is None or closed_df.empty:
        st.info("ابھی کوئی بند شدہ ٹریڈ موجود نہیں ہے جس کا آڈٹ کیا جا سکے۔")
        return

    df = closed_df.copy()

    # 1. ٹائم فریم فلٹر (1 دن، 7 دن، 30 دن، All)
    tf_choice = st.radio(
        "📅 آڈٹ کا دورانیہ منتخب کریں:",
        ["1 دن (24h)", "7 دن (1W)", "30 دن (1M)", "All (مکمل)"],
        index=3,
        horizontal=True,
        key="audit_tf_filter"
    )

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
        st.warning(f"منتخب کردہ دورانیے ({tf_choice}) میں کوئی بند ٹریڈ نہیں ملی۔")
        return

    # 2. مجموعی خلاصہ (Overall Summary)
    st.markdown("##### 🏆 مجموعی خلاصہ (Overall Summary)")
    overall = _calc_group_stats(df)
    if overall:
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Total Closed", overall["Trades"])
        c2.metric("T1 Hit Rate", overall["T1 Win %"], f"{overall['T1 Hit']} / {overall['Trades']}")
        c3.metric("Full TP Win Rate", overall["Full Win %"], f"{overall['TP (Full)']} TP | {overall['SL']} SL")
        c4.metric("Net Profit / Loss", overall["Net PnL ($)"], f"Avg {overall['Avg PnL %']}")
        c5.metric("Avg Duration", overall["Avg Hours"], f"Expired: {overall['Expired']}")

    # 3. مجموعی TP / SL / Expired چارٹ اور کوائنز کے لحاظ سے چارٹ
    st.markdown("##### 📊 مجموعی نتائج اور کوائنز کا چارٹ (TP / SL / Expired)")
    ch_col1, ch_col2 = st.columns([1.2, 2.3])

    with ch_col1:
        st.caption("مجموعی TP / SL / Expired تعداد")
        overall_counts = pd.DataFrame({
            "Trades": [
                int((df["status"] == "TP").sum()),
                int((df["status"] == "SL").sum()),
                int((df["status"] == "EXPIRED").sum())
            ]
        }, index=["TP", "SL", "EXPIRED"])
        st.bar_chart(overall_counts, height=260)

    with ch_col2:
        st.caption("کوائنز کے لحاظ سے TP / SL / Expired چارٹ")
        coin_groups = []
        for sym, grp in df.groupby("symbol"):
            tp_c = int((grp["status"] == "TP").sum())
            sl_c = int((grp["status"] == "SL").sum())
            ex_c = int((grp["status"] == "EXPIRED").sum())
            pnl_s = pd.to_numeric(grp["pnl_usdt"], errors="coerce").fillna(0.0).sum()
            coin_groups.append({
                "Coin": sym,
                "Total": len(grp),
                "TP": tp_c,
                "SL": sl_c,
                "EXPIRED": ex_c,
                "Net PnL ($)": round(pnl_s, 2)
            })
        coin_df = pd.DataFrame(coin_groups).sort_values(by=["Total", "TP"], ascending=False)
        st.bar_chart(coin_df.set_index("Coin")[["TP", "SL", "EXPIRED"]], height=260)

    with st.expander(f"🪙 کوائنز کے لحاظ سے مکمل جدول ({len(coin_df)} Coins)"):
        st.dataframe(coin_df, use_container_width=True, hide_index=True)

    # 4. کیٹیگری کے لحاظ سے الگ الگ آڈٹ
    st.markdown("##### 📂 کیٹیگری کے لحاظ سے کارکردگی (Category Breakdown)")

    src_col = df["source"].astype(str)
    btc_col = df["btc_state"].astype(str).str.upper()

    categories = [
        ("🟢 Bullish Market Setups", df[btc_col == "BULLISH"]),
        ("🔴 Bearish Market Setups", df[btc_col == "BEARISH"]),
        ("⚡ Momentum 1% Scalp", df[src_col.isin(["MOM", "momentum"])]),
        ("🧭 BTC-Independent (RS)", df[src_col == "RS"]),
        ("🚀 Top Movers (TOP)", df[src_col == "TOP"]),
        ("📌 Standard Scanner (Auto/Main)", df[src_col.isin(["auto", "main", "legacy"])]),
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

    # 5. بند ٹریڈز کی تفصیلی فہرست
    with st.expander(f"📜 بند ٹریڈز کا تفصیلی ریکارڈ ({len(df)})"):
        c_disp = pd.DataFrame(index=df.index)
        c_disp["symbol"] = df["symbol"]
        c_disp["source"] = df["source"]
        c_disp["btc"] = df["btc_state"]
        c_disp["status"] = df["status"]
        c_disp["t1_status"] = df["t1_status"]
        c_disp["t2_status"] = df["t2_status"]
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
            "pnl_%": lambda x: f"{x:+.2f}%" if pd.notnull(x) else "—",
            "pnl_$": lambda x: f"${x:+.2f}" if pd.notnull(x) else "—",
            "hit_h": lambda x: f"{x:.2f}h" if pd.notnull(x) else "—",
        })
        st.dataframe(sty, use_container_width=True, hide_index=True)
