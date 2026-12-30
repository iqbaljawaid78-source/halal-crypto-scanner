import streamlit as st
import pandas as pd
import paper_store as ps
from plans_config import get_plan_rules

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
    if bucket == "momentum":
        setup_title = "⚡ Momentum Breakout Structure (مومنٹم بریک آؤٹ)"
        lesson = (
            "قیمت نے حالیہ مزاحمت (Resistance) کو تیز خریداری کے دباؤ کے ساتھ توڑا ہے۔ "
            "تعلیمی اصول: بریک آؤٹ کے فوراً بعد پوری رقم نہ لگائیں؛ سپورٹ برقرار رہنے کی تصدیق کریں۔"
        )
    elif bucket == "top_movers":
        setup_title = "🚀 High-Volume Trend Continuation (رجحان کا تسلسل)"
        lesson = (
            "یہ کوائن مارکیٹ کی مجموعی رفتار سے بہتر کارکردگی دکھا رہا ہے۔ "
            "تعلیمی اصول: تیز حرکت والے کوائنز میں اسٹاپ لاس کا فاصلہ نظم و ضبط سے برقرار رکھیں۔"
        )
    elif bucket == "rs":
        setup_title = "🧭 BTC-Independent Relative Strength (بی ٹی سی سے آزاد مضبوطی)"
        lesson = (
            "جب بٹ کوائن دباؤ میں ہو تب بھی یہ کوائن اپنی سپورٹ بچائے ہوئے ہے۔ "
            "تعلیمی اصول: مارکیٹ سنبھلتے ہی ایسے مضبوط کوائنز عموماً پہلے ردِعمل دیتے ہیں۔"
        )
    else:
        setup_title = "🎯 Optimal Multi-Timeframe Alignment (متوازن بریک آؤٹ زون)"
        lesson = (
            "مختصر اور درمیانی دورانیے کے چارٹس ایک ہی مثبت سمت میں ہم آہنگ ہیں۔ "
            "تعلیمی اصول: یہ سیٹ اپ صبر اور منظم رسک مینجمنٹ کی مشق کے لیے موزوں ہے۔"
        )

    be_rule = (
        f"🛡️ بریک ایون (Break-Even) مشق: ابتدائی رسک تقریباً {risk_pct:.2f}% ہے۔ "
        f"جب قیمت ہدف 1 (+{t1_gain:.2f}%) کے قریب پہنچے تو اپنا Stop-Loss اوپر لا کر انٹری قیمت (${entry_p:,.5f}) پر رکھنے کی مشق کریں۔"
    )
    return setup_title, lesson, be_rule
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

    ordered = buckets["optimal"] + buckets["momentum"] + buckets["top_movers"] + buckets["rs"]
    return ordered

def render_educational_signals_tab(plan_code, allowed_coins):
    rules = get_plan_rules(plan_code)
    quotas = rules.get("daily_quotas", {})
    st.subheader("📡 روزانہ تعلیمی سیٹ اپس (Educational Setups — No Internal Formulas)")
    st.caption(
        f"آپ کے پلان ({rules['label']}) کا روزانہ کوٹہ: "
        f"Optimal={quotas.get('optimal', 0)} | Momentum={quotas.get('momentum', 0)} | "
        f"Top Movers={quotas.get('top_movers', 0)} | BTC-Independent={quotas.get('rs', 0)}"
    )

    if not rules.get("has_rs"):
        st.info("💡 **BTC-Independent Relative Strength** سگنلز اور لامحدود روزانہ سیٹ اپس **Monthly Pro ($50)** اور **Yearly VIP ($500)** پلانز میں دستیاب ہیں۔")

    sigs = get_daily_plan_signals(plan_code, allowed_coins_set=set(allowed_coins))
    if not sigs:
        st.info("ابھی کوئی تازہ تعلیمی سیٹ اپ دستیاب نہیں ہے—تھوڑی دیر بعد دوبارہ چیک کریں۔")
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
        title, lesson, be_rule = _educational_touch_text(b, entry_p, sl_p, t1_p, t2_p)
        btc_t = str(s.get("btc_tier", "BULLISH")).strip().upper()
        regime_txt = "🟢 سازگار مارکیٹ ماحول" if btc_t == "BULLISH" else "🟡 محتاط مارکیٹ ماحول (کم پوزیشن سائز رکھیں)"

        with st.container(border=True):
            c1, c2 = st.columns([3, 1.5])
            c1.markdown(f"#### #{idx} · **{sym}/USDT** ({exch}) — {title}")
            c2.markdown(f"**{regime_txt}**")

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("📍 مجوزہ انٹری زون", f"${entry_p:,.5f}")
            m2.metric("🛑 اسٹاپ لاس زون", f"${sl_p:,.5f}")
            m3.metric("🎯 تعلیمی ہدف 1 (T1)", f"${t1_p:,.5f}")
            m4.metric("🏆 تعلیمی ہدف 2 (T2)", f"${t2_p:,.5f}")

            st.caption(f"**📖 تعلیمی تجزیہ:** {lesson}")
            st.caption(be_rule)
