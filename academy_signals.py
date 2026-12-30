import streamlit as st
import paper_store as ps
from plans_config import get_plan_rules

ACADEMY_CARD_CSS = """
<style>
.acad-card {
    background: linear-gradient(145deg, #111827 0%, #0b1120 100%);
    border: 1px solid rgba(212, 175, 55, 0.35);
    border-left: 4px solid #d4af37;
    border-radius: 12px;
    padding: 16px 20px;
    margin-bottom: 16px;
    box-shadow: 0 6px 18px rgba(0, 0, 0, 0.35);
}
.acad-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
    padding-bottom: 10px;
    margin-bottom: 12px;
}
.acad-coin {
    font-size: 1.15rem;
    font-weight: 700;
    color: #f8fafc;
}
.acad-badge {
    background: rgba(212, 175, 55, 0.16);
    color: #facc15;
    border: 1px solid rgba(212, 175, 55, 0.4);
    padding: 3px 10px;
    border-radius: 20px;
    font-size: 0.78rem;
    font-weight: 600;
}
.acad-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 10px;
    margin-bottom: 12px;
}
.acad-box {
    background: rgba(255, 255, 255, 0.03);
    border: 1px solid rgba(255, 255, 255, 0.07);
    border-radius: 8px;
    padding: 8px 12px;
}
.acad-lbl {
    font-size: 0.72rem;
    color: #94a3b8;
    text-transform: uppercase;
}
.acad-val {
    font-size: 0.98rem;
    font-weight: 700;
    color: #f1f5f9;
    margin-top: 2px;
}
.acad-lesson {
    background: rgba(16, 185, 129, 0.08);
    border-left: 3px solid #10b981;
    padding: 8px 12px;
    border-radius: 6px;
    font-size: 0.85rem;
    color: #e2e8f0;
    margin-bottom: 6px;
}
.acad-be {
    background: rgba(245, 158, 11, 0.08);
    border-left: 3px solid #f59e0b;
    padding: 8px 12px;
    border-radius: 6px;
    font-size: 0.83rem;
    color: #fde68a;
}
</style>
"""

def _classify_signal_bucket(row_dict):
    src = str(row_dict.get("source", "")).strip().upper()
    flg = str(row_dict.get("flags", "")).strip().lower()
    if "feed_cat_momentum" in flg or src in ("MOM", "MOM2", "MOM-F"):
        return "momentum"
    if "feed_cat_top_movers" in flg or src == "TOP":
        return "top_movers"
    if "feed_cat_rs" in flg or src == "RS":
        return "rs"
    return "optimal"
def _educational_touch_text(bucket, entry_p, sl_p, t1_p, t2_p):
    risk_pct = abs((entry_p - sl_p) / entry_p * 100.0) if entry_p > 0 else 1.5
    t1_gain = abs((t1_p - entry_p) / entry_p * 100.0) if entry_p > 0 else 1.4
    t2_gain = abs((t2_p - entry_p) / entry_p * 100.0) if entry_p > 0 else 2.0
    rr_ratio = round(t2_gain / risk_pct, 1) if risk_pct > 0 else 1.5

    if bucket == "momentum":
        setup_title = "⚡ Momentum Breakout Structure"
        lesson = (
            "Price has cleared a recent resistance zone with strong buying volume. "
            "Academy Principle: Wait for candle confirmation and practice disciplined position sizing rather than chasing."
        )
    elif bucket == "top_movers":
        setup_title = "🚀 High-Volume Trend Continuation"
        lesson = (
            "This asset is outperforming the broader market pace with sustained liquidity. "
            "Academy Principle: Fast-moving assets require strict stop-loss discipline to protect virtual capital."
        )
    elif bucket == "rs":
        setup_title = "🧭 BTC-Independent Relative Strength"
        lesson = (
            "Despite broader market pressure, this coin is holding its structural support cleanly. "
            "Academy Principle: Relative strength leaders often respond first when market sentiment stabilizes."
        )
    else:
        setup_title = "🎯 Optimal Multi-Timeframe Alignment"
        lesson = (
            "Short- and medium-term structures are aligned in the same constructive direction. "
            "Academy Principle: Ideal case study for practicing patient entries and balanced risk-to-reward."
        )

    be_rule = (
        f"🛡️ Break-Even & Risk Lesson (R:R ≈ 1 : {rr_ratio}): Initial risk is {risk_pct:.2f}% — "
        f"When price approaches Target 1 (+{t1_gain:.2f}%), practice moving your Stop-Loss up to your entry price (${entry_p:,.5f}) to lock in a risk-free position."
    )
    return setup_title, lesson, be_rule, rr_ratio

def get_daily_plan_signals(plan_code, allowed_coins_set=None):
    rules = get_plan_rules(plan_code)
    quotas = rules.get("daily_quotas", {"optimal": 1, "top_movers": 1, "momentum": 1, "rs": 0})
    df = ps.load()
    if df is None or df.empty:
        return []

    cand_df = df[df["source"].astype(str).isin(["feed", "auto", "MOM", "TOP", "RS"])].tail(120).iloc[::-1]
    buckets = {"optimal": [], "top_movers": [], "momentum": [], "rs": []}
    seen_syms = set()

    for _, r in cand_df.iterrows():
        sym = str(r.get("symbol", "")).strip().upper()
        if not sym or sym in seen_syms:
            continue
        if allowed_coins_set and sym not in allowed_coins_set:
            continue
        b = _classify_signal_bucket(r.to_dict())
        if len(buckets[b]) >= int(quotas.get(b, 0)):
            continue
        seen_syms.add(sym)
        buckets[b].append(r.to_dict())

    return buckets["optimal"] + buckets["momentum"] + buckets["top_movers"] + buckets["rs"]

def render_educational_signals_tab(plan_code, allowed_coins):
    st.markdown(ACADEMY_CARD_CSS, unsafe_allow_html=True)
    rules = get_plan_rules(plan_code)
    quotas = rules.get("daily_quotas", {})

    st.markdown("#### 📡 Daily Educational Case Studies")
    st.caption(
        f"Your Plan ({rules['label']}) Daily Quota: "
        f"Optimal={quotas.get('optimal', 0)} · Momentum={quotas.get('momentum', 0)} · "
        f"Top Movers={quotas.get('top_movers', 0)} · BTC-Independent={quotas.get('rs', 0)}"
    )

    if not rules.get("has_rs"):
        st.info("💡 **BTC-Independent Relative Strength** case studies and unlimited daily setups unlock in **Monthly Pro ($50)** and **Yearly VIP ($500)** plans.")

    sigs = get_daily_plan_signals(plan_code, allowed_coins_set=set(allowed_coins))
    if not sigs:
        st.info("No new educational case studies available right now — check back shortly.")
        return

    for idx, s in enumerate(sigs, start=1):
        sym = str(s.get("symbol", "")).strip().upper()
        exch = str(s.get("exchange", "Binance")).strip()
        try:
            entry_p = float(s.get("entry") or 0.0)
            sl_p = float(s.get("sl") or 0.0)
            t1_p = float(s.get("t1") or 0.0)
            t2_p = float(s.get("t2") or 0.0)
        except Exception:
            continue
        if entry_p <= 0:
            continue

        b = _classify_signal_bucket(s)
        title, lesson, be_rule, rr_ratio = _educational_touch_text(b, entry_p, sl_p, t1_p, t2_p)
        btc_t = str(s.get("btc_tier", "BULLISH")).strip().upper()
        regime_badge = "🟢 Constructive Market Regime" if btc_t == "BULLISH" else "🟡 Cautious Market Regime"

        card_html = f"""
        <div class="acad-card">
            <div class="acad-header">
                <div class="acad-coin">#{idx} · {sym}/USDT <span style="font-size:0.82rem;color:#94a3b8;">({exch} Spot)</span> — <span style="color:#facc15;font-size:0.95rem;">{title}</span></div>
                <div class="acad-badge">{regime_badge} · R:R 1:{rr_ratio}</div>
            </div>
            <div class="acad-grid">
                <div class="acad-box"><div class="acad-lbl">📍 Entry Practice Zone</div><div class="acad-val">${entry_p:,.5f}</div></div>
                <div class="acad-box"><div class="acad-lbl">🛑 Stop-Loss Zone</div><div class="acad-val" style="color:#f87171;">${sl_p:,.5f}</div></div>
                <div class="acad-box"><div class="acad-lbl">🎯 Target 1 (Break-Even)</div><div class="acad-val" style="color:#34d399;">${t1_p:,.5f}</div></div>
                <div class="acad-box"><div class="acad-lbl">🏆 Target 2 (Extended)</div><div class="acad-val" style="color:#fbbf24;">${t2_p:,.5f}</div></div>
            </div>
            <div class="acad-lesson"><strong>📖 Breakout & Structure Note:</strong> {lesson}</div>
            <div class="acad-be">{be_rule}</div>
        </div>
        """
        st.markdown(card_html, unsafe_allow_html=True)
