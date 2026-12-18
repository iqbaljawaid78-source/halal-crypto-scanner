import pandas as pd
import streamlit as st
from helpers import fmt_price
import paper_store as ps

def render_rs_tab(results, main_signals=None, capital=100.0, fee_pct=0.20, override_used=False):
    st.subheader("🧭 BTC-Independent Strength")
    st.caption("وہ کوائن جو BTC کمزور ہوتے ہوئے بھی مضبوط ہیں۔ یہ خود خریداری کا سگنل نہیں، امیدوار فہرست ہے۔")
    if not results:
        st.info("پہلے Live Market Scanner میں اسکین چلائیں۔")
        return

    sig_map = {s["symbol"]: s for s in (main_signals or [])}
    main_scores = {s["symbol"]: (s["score_n"], s["score_pts"]) for s in (main_signals or [])}

    c1, c2 = st.columns([3, 2])
    min_s = c1.slider("Min strength (x/5)", 0, 5, 4, key="rs_min")
    hide = c2.checkbox("Hide overheated / low-volume", value=True, key="rs_hide")

    rows = []
    filtered = []
    for r in results:
        if r["score"] < min_s or (hide and r["flags"]):
            continue
        filtered.append(r)
        ms = main_scores.get(r["symbol"])
        rows.append({
            "Coin": r["symbol"],
            "Strength": f"{r['score']}/5",
            "Confluence": "✅" if ms and ms[0] >= 3 else "",
            "Price": fmt_price(r["price"]),
            "24h": f"{r['ret24']:+.1f}%",
            "BTC 24h": f"{r['btc24']:+.1f}%",
            "RS 24h": f"{r['rs24']:+.1f}%",
            "RS 6h": f"{r['rs6']:+.1f}%",
            "Vol": f"{r['vol_ratio']:.1f}x",
            "RSI": f"{r['rsi']:.0f}",
            "Flags": " ".join(r["flags"]),
        })
    if not rows:
        st.warning("اس شرط پر کوئی کوائن نہیں۔")
    else:
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        rs_tradeable = [r["symbol"] for r in filtered if r["symbol"] in sig_map]
        if rs_tradeable:
            st.markdown("#### 🧪 Test RS Candidate in Practice Trading (`source='RS'`)")
            rc1, rc2 = st.columns([3, 1.5])
            pick_rs = rc1.selectbox("Select RS Candidate", rs_tradeable, key="rs_trade_pick")
            if rc2.button("▶ Start RS Practice Trade", key="rs_trade_btn", use_container_width=True):
                ok, msg = ps.add_trade(sig_map[pick_rs], capital, fee_pct, override_used, source="RS")
                (st.success if ok else st.warning)(msg)

    with st.expander("یہ سکور کیوں؟ (ہر کوائن کی شرطیں)"):
        pick = st.selectbox("Coin", [r["symbol"] for r in results], key="rs_pick")
        r = next(x for x in results if x["symbol"] == pick)
        for name, ok in r["checks"].items():
            st.write(("✅ " if ok else "❌ ") + name)
