import html
import streamlit as st
from helpers import fmt_price

def _pct(a, b):
    return (a / b - 1) * 100

def signal_text(s: dict) -> str:
    e = s["entry"]
    lines = [
        f"🟢 {s['symbol']}/USDT · Spot Buy ({s['exchange']})",
        f"Entry : {fmt_price(e)}",
        f"SL    : {fmt_price(s['sl'])} ({_pct(s['sl'], e):+.2f}%)",
        f"TP1   : {fmt_price(s['t1'])} ({_pct(s['t1'], e):+.2f}%)",
        f"TP2   : {fmt_price(s['t2'])} ({_pct(s['t2'], e):+.2f}%)",
        f"Score : {s['score_n']}/5 ({s['score_pts']}) · ~{s['est_hours']:.1f}h",
    ]
    if str(s.get("btc_state", "")).upper() == "BEARISH":
        lines.append("⚠️ BTC Bearish: high risk")
    return "\n".join(lines)

def _card_html(s: dict) -> str:
    e = s["entry"]
    def cell(label, val, sub, color):
        return (
            f"<div style='flex:1;min-width:110px'>"
            f"<div style='font-size:11px;opacity:.7'>{label}</div>"
            f"<div style='font-size:17px;font-weight:700'>{val}</div>"
            f"<div style='font-size:12px;color:{color}'>{sub}</div></div>"
        )
    sym = html.escape(str(s["symbol"]))
    warn_html = "<div style='color:#fca5a5;font-size:12px;margin-top:8px'>⚠️ BTC Bearish: high risk</div>" if str(s.get("btc_state", "")).upper() == "BEARISH" else ""
    return (
        "<div style='background:linear-gradient(135deg,#0f2027,#1b3a4b);"
        "border:1px solid #2c5364;border-radius:14px;padding:16px;color:#fff;margin-bottom:10px'>"
        f"<div style='font-size:15px;font-weight:700;margin-bottom:10px'>"
        f"{sym}/USDT &nbsp;·&nbsp; {s['score_n']}/5 ({s['score_pts']}) &nbsp;·&nbsp; ~{s['est_hours']:.1f}h</div>"
        "<div style='display:flex;gap:12px;flex-wrap:wrap'>"
        + cell("ENTRY", fmt_price(e), s["exchange"], "#9be")
        + cell("STOP LOSS", fmt_price(s["sl"]), f"{_pct(s['sl'], e):+.2f}%", "#ff8a8a")
        + cell("TP1", fmt_price(s["t1"]), f"{_pct(s['t1'], e):+.2f}%", "#7be0a0")
        + cell("TP2", fmt_price(s["t2"]), f"{_pct(s['t2'], e):+.2f}%", "#7be0a0")
        + "</div>" + warn_html + "</div>"
    )

def render_signal_view(signals: list):
    st.subheader("📋 Signals")
    if not signals:
        st.info("پہلے Live Market Scanner ٹیب میں اسکین چلائیں تاکہ یہاں سگنل کارڈز نظر آئیں۔")
        return
    min_n = st.slider("کم از کم اسکور (x/5)", 0, 5, 3, key="sig_min_n")
    shown = [s for s in signals if s["score_n"] >= min_n]
    if not shown:
        st.warning("اس اسکور پر کوئی سگنل موجود نہیں۔")
        return
    labels = {f"{s['symbol']} · {s['score_n']}/5 ({s['score_pts']})": s for s in shown}
    pick = st.selectbox("کوائن منتخب کریں", list(labels), key="sig_pick")
    s = labels[pick]
    st.markdown(_card_html(s), unsafe_allow_html=True)
    st.code(signal_text(s), language=None)
    with st.expander(f"تمام فلٹر شدہ سگنل ایک ساتھ کاپی کریں ({len(shown)})"):
        st.code("\n\n".join(signal_text(x) for x in shown), language=None)
