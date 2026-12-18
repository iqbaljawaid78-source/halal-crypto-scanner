import html
import time
import streamlit as st
from helpers import fmt_price

TIER = {5: ("#0fbf7a", "OPTIMAL"), 4: ("#3b82f6", "STRONG"), 3: ("#f5a524", "WATCH"),
        2: ("#ef6c3e", "WEAK"), 1: ("#9aa0a6", "CAUTION"), 0: ("#6b7280", "AVOID")}
TF = ["15m", "30m", "1h", "4h", "1d"]

def _pct(a, b):
    return (a / b - 1) * 100

def _rr(s):
    fee = float(s.get("fee_pct", 0.20))
    e = s["entry"]
    reward = _pct(s["t1"], e) - fee
    risk = abs(_pct(s["sl"], e)) + fee
    return reward / risk if risk else 0.0

def _age(s):
    ts = s.get("ts")
    if not ts:
        return ""
    m = int((time.time() - float(ts)) / 60)
    return f"⏱ {m} min ago" + (" ⚠️ stale" if m > 15 else "")

def signal_text(s, style="plain"):
    e = s["entry"]
    name = f"{s['symbol']}/USDT"
    if style == "bold":
        name = f"*{name}*"
    lines = [
        f"🟢 {name} · Spot Buy ({s['exchange']})",
        f"Entry : {fmt_price(e)}",
        f"SL    : {fmt_price(s['sl'])} ({_pct(s['sl'], e):+.2f}%)",
        f"TP1   : {fmt_price(s['t1'])} ({_pct(s['t1'], e):+.2f}%)",
        f"TP2   : {fmt_price(s['t2'])} ({_pct(s['t2'], e):+.2f}%)",
        f"Score : {s['score_n']}/5 · ~{s['est_hours']:.1f}h",
    ]
    if str(s.get("btc_state", "")).upper() == "BEARISH":
        lines.append("⚠️ BTC Bearish: high risk")
    return "\n".join(lines)

def _chip(txt, color="#9fb3c8"):
    return ("<span style='display:inline-block;padding:2px 8px;margin:2px 4px 2px 0;"
            "border-radius:10px;background:rgba(255,255,255,.08);font-size:11px;"
            f"color:{color}'>{txt}</span>")

def _tf_html(ok):
    out = ""
    for name, v in zip(TF, ok):
        c = "#2fd27a" if v else "#5a6472"
        out += ("<span style='display:inline-block;padding:1px 6px;margin-right:3px;"
                f"border-radius:6px;font-size:10px;border:1px solid {c};color:{c}'>{name}</span>")
    return out

def _ladder(s):
    sl, e, t1, t2 = s["sl"], s["entry"], s["t1"], s["t2"]
    span = (t2 - sl) or 1e-12

    def pos(x):
        return max(0.0, min(100.0, (x - sl) / span * 100))

    marks = [("SL", sl, "#ff6b6b"), ("Entry", e, "#e6edf3"),
             ("T1", t1, "#7be0a0"), ("T2", t2, "#2fd27a")]
    ticks, labels = "", ""
    for name, val, col in marks:
        p = pos(val)
        tr = "0" if p <= 5 else "-100%" if p >= 95 else "-50%"
        ticks += (f"<div style='position:absolute;left:{p:.1f}%;top:-3px;width:3px;"
                  f"height:12px;background:{col};border-radius:2px'></div>")
        labels += (f"<div style='position:absolute;left:{p:.1f}%;top:14px;"
                   f"transform:translateX({tr});font-size:10px;color:{col};"
                   f"white-space:nowrap'>{name}</div>")
    grad = f"linear-gradient(90deg,#ff6b6b 0%,#5a6472 {pos(e):.0f}%,#2fd27a 100%)"
    return ("<div style='position:relative;height:34px;margin:16px 4px 2px'>"
            f"<div style='position:absolute;top:0;left:0;right:0;height:6px;"
            f"border-radius:3px;background:{grad}'></div>" + ticks + labels + "</div>")

def card_html(s):
    color, label = TIER.get(int(s["score_n"]), TIER[0])
    e = s["entry"]
    rr = _rr(s)
    chips = _chip(f"~{s['est_hours']:.1f}h")
    chips += _chip(f"R/R {rr:.2f}", "#7be0a0" if rr >= 1 else "#ff8a8a")
    if s.get("vol_ratio") is not None:
        v = float(s["vol_ratio"])
        chips += _chip(f"Vol {v:.1f}x", "#7be0a0" if v >= 1 else "#ffb86b")
    age = _age(s)
    if age:
        chips += _chip(age)
    tf = _tf_html(s["tf_ok"]) if s.get("tf_ok") else ""
    warn = ""
    if str(s.get("btc_state", "")).upper() == "BEARISH":
        warn = "<div style='color:#ffb86b;font-size:11px;margin-top:6px'>⚠️ BTC Bearish: high risk</div>"
    sym = html.escape(str(s["symbol"]))

    def cell(l, v, sub, c):
        return ("<div style='flex:1;min-width:80px'>"
                f"<div style='font-size:10px;opacity:.65'>{l}</div>"
                f"<div style='font-size:15px;font-weight:700'>{v}</div>"
                f"<div style='font-size:11px;color:{c}'>{sub}</div></div>")

    return (
        f"<div style='background:linear-gradient(135deg,#0f2027,#1b3a4b);border-radius:14px;"
        f"border-left:5px solid {color};padding:14px;color:#fff;margin-bottom:6px'>"
        "<div style='display:flex;justify-content:space-between;align-items:center'>"
        f"<div style='font-size:15px;font-weight:700'>{sym}/USDT "
        f"<span style='background:{color};color:#fff;font-size:10px;padding:2px 8px;"
        f"border-radius:8px;margin-left:6px'>{label}</span></div>"
        f"<div style='font-size:12px;opacity:.8'>{s['score_n']}/5 · {s['score_pts']}</div></div>"
        f"<div style='margin:6px 0'>{chips}</div>"
        f"<div style='margin-bottom:4px'>{tf}</div>"
        f"{_ladder(s)}"
        "<div style='display:flex;gap:8px;margin-top:6px'>"
        + cell("ENTRY", fmt_price(e), s["exchange"], "#9be")
        + cell("SL", fmt_price(s["sl"]), f"{_pct(s['sl'], e):+.2f}%", "#ff8a8a")
        + cell("TP1", fmt_price(s["t1"]), f"{_pct(s['t1'], e):+.2f}%", "#7be0a0")
        + cell("TP2", fmt_price(s["t2"]), f"{_pct(s['t2'], e):+.2f}%", "#7be0a0")
        + f"</div>{warn}</div>"
    )

def render_signal_view(signals):
    st.subheader("📋 Signals")
    if not signals:
        st.info("پہلے Live Scanner میں اسکین چلائیں۔")
        return
    c1, c2, c3 = st.columns([3, 2, 3])
    min_n = c1.slider("Min score (x/5)", 0, 5, 3, key="sig_min_n")
    sort_by = c2.selectbox("Sort", ["Score", "R/R", "Est. time"], key="sig_sort")
    style = c3.radio("Copy format", ["Plain", "Bold (WhatsApp/Telegram)"],
                     horizontal=True, key="sig_style")
    mode = "bold" if style.startswith("Bold") else "plain"

    shown = [s for s in signals if s["score_n"] >= min_n]
    if not shown:
        st.warning("اس سکور پر کوئی سگنل نہیں۔")
        return
    keyf = {"Score": lambda s: -float(str(s["score_pts"]).replace(" pts", "")),
            "R/R": lambda s: -_rr(s),
            "Est. time": lambda s: float(s["est_hours"])}[sort_by]
    shown.sort(key=keyf)

    cols = st.columns(2)
    for i, s in enumerate(shown[:12]):
        with cols[i % 2]:
            st.markdown(card_html(s), unsafe_allow_html=True)
            with st.expander("📋 Copy"):
                st.code(signal_text(s, mode), language=None)
    with st.expander(f"Copy all ({len(shown)})"):
        st.code("\n\n".join(signal_text(x, mode) for x in shown), language=None)
