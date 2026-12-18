import streamlit as st
from helpers import fmt_price

DOT = {5: "🟢", 4: "🔵", 3: "🟡", 2: "🟠", 1: "⚪", 0: "⚫"}
SQUARE = {"Entry": "🟦", "SL": "🟥", "TP1": "🟩", "TP2": "🟩"}

def _pct(a, b):
    return (a / b - 1) * 100

def _bold(txt):
    out = []
    for ch in txt:
        if "A" <= ch <= "Z":
            out.append(chr(0x1D5D4 + ord(ch) - 65))
        elif "a" <= ch <= "z":
            out.append(chr(0x1D5EE + ord(ch) - 97))
        elif "0" <= ch <= "9":
            out.append(chr(0x1D7EC + ord(ch) - 48))
        else:
            out.append(ch)
    return "".join(out)

def _rows(s):
    e = s["entry"]
    return [
        ("Entry", fmt_price(e), ""),
        ("SL", fmt_price(s["sl"]), f"({_pct(s['sl'], e):+.2f}%)"),
        ("TP1", fmt_price(s["t1"]), f"({_pct(s['t1'], e):+.2f}%)"),
        ("TP2", fmt_price(s["t2"]), f"({_pct(s['t2'], e):+.2f}%)"),
    ]

def signal_text(s, style="Clean", disclaimer=False):
    dot = DOT.get(int(s["score_n"]), "⚫")
    sym = f"{s['symbol']}/USDT"
    rows = _rows(s)

    if style == "Boxed":
        lines = [f"┏━ {dot} {sym} · {s['exchange']}"]
        lines += [f"┃ {n}  {p}  {c}".rstrip() for n, p, c in rows]
        lines.append("┗━━━━━━━━━━━━")
    elif style == "Pro":
        lines = [f"◆ {_bold(sym)} ◆  {s['exchange']}"]
        lines += [f"{SQUARE[n]} {_bold(n)}  {p}  {c}".rstrip() for n, p, c in rows]
    else:
        lines = [f"{dot} {sym} · {s['exchange']}", "━━━━━━━━━━━━"]
        lines += [f"▸ {n}  {p}  {c}".rstrip() for n, p, c in rows]

    if str(s.get("btc_state", "")).upper() == "BEARISH":
        lines.append("⚠️ BTC Bearish")
    if disclaimer:
        lines.append("📌 Not financial advice")
    return "\n".join(lines)

def render_signal_view(signals):
    st.subheader("📋 Signals")
    if not signals:
        st.info("پہلے لائیو اسکینر میں اسکین چلائیں۔")
        return
    c1, c2 = st.columns([3, 3])
    min_n = c1.slider("Min score (x/5)", 0, 5, 3, key="sig2_min")
    style = c2.selectbox("Style", ["Pro", "Clean", "Boxed"], key="sig2_style")
    disc = st.checkbox("Add 'not financial advice' line", key="sig2_disc")

    shown = sorted(
        [s for s in signals if s["score_n"] >= min_n],
        key=lambda s: -float(str(s["score_pts"]).replace(" pts", ""))
    )
    if not shown:
        st.warning("اس سکور پر کوئی سگنل موجود نہیں۔")
        return

    cols = st.columns(2)
    for i, s in enumerate(shown[:12]):
        with cols[i % 2]:
            st.code(signal_text(s, style, disc), language=None)
    with st.expander(f"Copy all ({len(shown)})"):
        st.code("\n\n".join(signal_text(x, style, disc) for x in shown), language=None)
