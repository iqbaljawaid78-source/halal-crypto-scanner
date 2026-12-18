import pandas as pd
import streamlit as st
from trade_style import LEGEND, status_badge, style_trades

TZ = "Asia/Karachi"
GROUPS = {
    "Source": "source",
    "Model": "model_version",
    "BTC state": "btc_state",
    "Override": "override",
    "Volume": "vol_group",
    "Saturation": "sat_group"
}

def _col(df, name):
    return df[name] if name in df.columns else pd.Series([None] * len(df), index=df.index)

def _num(df, name):
    return pd.to_numeric(_col(df, name), errors="coerce")

def _hm(h):
    try:
        h = float(h)
    except (TypeError, ValueError):
        return "—"
    if pd.isna(h):
        return "—"
    m = int(round(h * 60))
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m}m"

def _local(series):
    t = pd.to_datetime(series, utc=True, errors="coerce")
    res = t.dt.tz_convert(TZ).dt.strftime("%d %b, %H:%M")
    return res.fillna("—")

def render_audit(all_closed):
    if all_closed.empty:
        st.caption("ابھی کوئی مکمل ٹریڈ نہیں۔")
        return

    df = all_closed.copy()
    if "opened_at" in df.columns:
        df = df.sort_values("opened_at", ascending=False)

    for c in ["t1_pnl_pct", "t2_pnl_pct", "t1_hit_h", "t2_hit_h", "est_hours", "vol_ratio"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    # تین رنگین کاؤنٹرز (جیت، ہار، ایکسپائر یا بغیر ڈیٹا)
    w_c = int((df["t1_status"] == "TP").sum())
    l_c = int((df["t1_status"] == "SL").sum())
    e_c = int(df["t1_status"].isin(["EXPIRED", "NO_DATA"]).sum())
    b1, b2, b3 = st.columns(3)
    b1.markdown(f"<div style='background:#d7f5e3;color:#0b6b3a;padding:10px;border-radius:8px;text-align:center;font-weight:700'>✅ Wins (T1): {w_c}</div>", unsafe_allow_html=True)
    b2.markdown(f"<div style='background:#fde0e0;color:#a11a1a;padding:10px;border-radius:8px;text-align:center;font-weight:700'>❌ Losses (SL): {l_c}</div>", unsafe_allow_html=True)
    b3.markdown(f"<div style='background:#eceff1;color:#455a64;padding:10px;border-radius:8px;text-align:center;font-weight:700'>⌛ Expired / No Data: {e_c}</div>", unsafe_allow_html=True)
    st.write("")

    # NO_DATA کو اعداد و شمار سے الگ رکھیں
    valid = df[df["status"].isin(["TP", "SL", "EXPIRED"])].copy()
    if valid.empty:
        st.caption("ابھی کوئی درست مکمل ٹریڈ موجود نہیں۔")
        return

    st.caption("نتیجہ پانچ منٹ کی کینڈلز سے نکلتا ہے۔ اگر ایک ہی کینڈل میں ہدف اور اسٹاپ دونوں چھو جائیں تو اسٹاپ لاس مانا جاتا ہے۔")
    st.caption("تمام اوقات پاکستان کے وقت کے مطابق ہیں۔")

    # چھوٹا جدول: پہلا اور دوسرا ہدف
    rows = []
    for tag in ("t1", "t2"):
        p = _num(valid, f"{tag}_pnl_pct")
        gain, loss = p[p > 0].sum(), abs(p[p <= 0].sum())
        pf = "—" if loss == 0 else f"{gain / loss:.2f}"
        rows.append({
            "Exit at": tag.upper(),
            "Win %": f"{round((p > 0).mean() * 100)}%",
            "Avg net %": f"{p.mean():+.2f}%",
            "Profit factor": pf
        })
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

    # وقت کا خلاصہ
    c1, c2, c3 = st.columns(3)
    c1.metric("مکمل ٹریڈز", len(valid))
    c2.metric("اوسط تخمینی وقت", _hm(_num(valid, "est_hours").mean()))
    c3.metric("اوسط اصل وقت", _hm(_num(valid, "t1_hit_h").mean()))

    if len(valid) < 30:
        st.warning("نمونہ ابھی چھوٹا ہے، نتیجہ اخذ نہ کریں۔ کم از کم تیس سے پچاس مکمل ٹریڈز چاہییں۔")

    # صرف 15 تازہ ٹریڈز، 5 کالم
    st.caption(LEGEND)
    est, hit = _num(df, "est_hours"), _num(df, "t1_hit_h")
    net_s = _num(df, "t1_pnl_pct").round(2)
    view = pd.DataFrame({
        "Coin": _col(df, "symbol"),
        "Result": [f"T1 {status_badge(a, p)} · T2 {status_badge(b, q)}"
                   for a, p, b, q in zip(_col(df, "t1_status"), _col(df, "t1_pnl_pct"),
                                         _col(df, "t2_status"), _col(df, "t2_pnl_pct"))],
        "Net % (T1)": net_s,
        "Time (est → actual)": [f"{_hm(e)} → {_hm(h)}" for e, h in zip(est, hit)],
        "Opened (PKT)": _local(_col(df, "opened_at")),
    }).head(15)

    sty_v = style_trades(view, pnl_cols=["Net % (T1)"], lead_col="Coin", lead_pnl="Net % (T1)")
    sty_v = sty_v.format({"Net % (T1)": lambda x: f"{x:+.2f}%" if pd.notnull(x) else "—"})
    st.dataframe(sty_v, hide_index=True, use_container_width=True)

    # تمام گروپس ایک ہی ایکسپینڈر میں
    valid["vol_group"] = _num(valid, "vol_ratio").apply(
        lambda x: "spike (>5x)" if pd.notnull(x) and x > 5.0 else ("normal" if pd.notnull(x) else "unknown")
    )
    valid["sat_group"] = _col(valid, "score_pts").apply(
        lambda x: "saturated (99.8)" if "99.8" in str(x) else "standard"
    )

    with st.expander("گروپ کے حساب سے نتائج"):
        opts = {k: v for k, v in GROUPS.items() if v in valid.columns}
        if opts and {"t1_pnl_pct", "t2_pnl_pct"} <= set(valid.columns):
            name = st.selectbox("Group by", list(opts), key="aud_group")
            out = valid.groupby(opts[name], dropna=False).agg(
                trades=("symbol", "count"),
                t1_win_pct=("t1_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                t1_avg_net=("t1_pnl_pct", "mean"),
                t2_win_pct=("t2_pnl_pct", lambda x: round((x > 0).mean() * 100)),
                t2_avg_net=("t2_pnl_pct", "mean")).round(2).reset_index()
            st.dataframe(out, hide_index=True, use_container_width=True)

    with st.expander("تمام کالم دیکھیں"):
        disp_all = all_closed.fillna("—").replace("", "—")
        st.dataframe(disp_all, hide_index=True, use_container_width=True)
