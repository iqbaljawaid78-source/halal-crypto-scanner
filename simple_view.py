import streamlit as st
from helpers import fmt_price
import paper_store as ps

def _exchange_trade_url(symbol, exchange_name):
    s = symbol.strip().upper()
    if exchange_name == "Binance":
        return "https://www." + "binance" + f".com/en/trade/{s}_USDT?type=spot"
    elif exchange_name == "KuCoin":
        return "https://www." + "kucoin" + f".com/trade/{s}-USDT"
    elif exchange_name == "MEXC":
        return "https://www." + "mexc" + f".com/exchange/{s}_USDT"
    return "https://www." + "binance" + f".com/en/trade/{s}_USDT?type=spot"

def render_simple_mode(signals, exchange_name, btc_safe, btc_status, capital, fee_pct, override_btc=False):
    st.markdown("### 🌱 آسان ٹریڈنگ ویو (Simple Lite Mode)")
    st.caption("نقصان ریکور کرنے اور چھوٹی محفوظ ٹریڈز لینے کے لیے سادہ اسکرین — صرف بہترین سیٹ اپس")

    # 1. مارکیٹ موسم گائیڈ
    if btc_safe:
        st.success(f"🟢 **مارکیٹ کا موسم اچھا ہے ({btc_status}):** آج محفوظ سیٹ اپس پر چھوٹی ٹریڈز لی جا سکتی ہیں۔")
    else:
        st.error(f"🔴 **مارکیٹ کمزور/بیئرش ہے ({btc_status}):** آج نئی ٹریڈز سے گریز کریں یا صرف انتہائی مضبوط سیٹ اپ دیکھیں۔")

    if not signals:
        st.info("لائیو سگنلز دیکھنے کے لیے اوپر **'Run High-Speed Watchlist Scan'** بٹن دبائیں۔")
        return

    # 2. سادہ فلٹر بٹن
    f_col1, f_col2 = st.columns([2, 2])
    only_runners = f_col1.checkbox("🚀 صرف >2% منافع والے مضبوط کوائنز دکھائیں", value=False, key="sv_runners")
    include_mom = f_col2.checkbox("⚡ 1% فوری اسکیلپ (Momentum) بھی دکھائیں", value=True, key="sv_mom")

    # صرف مائع (Liquid) اور محفوظ سیٹ اپس چنیں
    picks = []
    for s in signals:
        if float(s.get("vol_ratio", 0) or 0) < 1.0:
            continue
        is_runner = bool(s.get("is_bull_runner"))
        is_mom = bool(s.get("is_momentum"))
        is_strong = int(s.get("score", 0)) >= 4 and bool(s.get("good_rr"))

        if only_runners:
            if is_runner:
                picks.append(s)
        else:
            if is_strong or (include_mom and is_mom):
                picks.append(s)

    if not picks:
        st.warning("اس وقت فلٹر کے مطابق کوئی محفوظ ٹریڈ سیٹ اپ موجود نہیں ہے۔ مارکیٹ بہتر ہونے کا انتظار کریں۔")
        return

    st.markdown(f"#### 🎯 بہترین منتخب سیٹ اپس (ٹاپ {min(len(picks), 6)})")

    allow_trade = btc_safe or override_btc

    for s in picks[:6]:
        sym = s["symbol"]
        is_mom = bool(s.get("is_momentum")) and int(s.get("score", 0)) < 4
        t1_price = s["mom_t1"] if is_mom else s["tp1"]
        t1_net = 1.0 if is_mom else s["tp1_net"]
        t2_price = s["mom_t1"] if is_mom else s["tp2"]
        t2_net = 1.0 if is_mom else s["tp2_net"]

        badge = "⚡ 1% فوری اسکیلپ" if is_mom else ("🚀 >2% رنر" if s.get("is_bull_runner") else f"⭐ مضبوط ({s['score']}/5)")

        with st.container(border=True):
            h1, h2 = st.columns([3, 1.5])
            h1.markdown(f"#### {sym} — `{badge}`")
            h2.markdown(f"**اسکور:** `{s['score_pts']}` | **والیوم:** `{s['vol_ratio']}x`")

            if not allow_trade:
                st.warning("🔒 بٹ کوائن بیئرش ہونے کی وجہ سے انٹری قیمتیں لاک ہیں۔ (بائیں مینو یا اسکینر سے Override آن کریں)")
            else:
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("1️⃣ خریدیں (Buy)", fmt_price(s["entry"]), f"${capital:.0f} ({s['qty']:.2f} {sym})")
                m2.metric("2️⃣ نقصان روکیں (SL)", fmt_price(s["sl"]), f"-{s['sl_pct']:.2f}%", delta_color="inverse")
                m3.metric("3️⃣ پہلا منافع (T1)", fmt_price(t1_price), f"خالص +{t1_net:.2f}%")
                m4.metric("4️⃣ دوسرا منافع (T2)", fmt_price(t2_price), f"خالص +{t2_net:.2f}%")

                st.caption(f"⏱️ متوقع وقت: ~{s['est_h']} گھنٹے | مشورہ: {s['note']}")

                # ایکسچینج ڈائریکٹ لنک اور پریکٹس ٹریڈ بٹن
                b1, b2, b3 = st.columns([2, 2, 2.5])
                trade_url = _exchange_trade_url(sym, exchange_name)
                b1.link_button(f"🌐 {exchange_name} پر کھولیں", trade_url, use_container_width=True)

                if b2.button("🧪 پریکٹس ٹریڈ لگائیں", key=f"sv_pt_{sym}", use_container_width=True):
                    sig_copy = dict(s)
                    if is_mom:
                        sig_copy["t1"] = t1_price
                        sig_copy["t2"] = t2_price
                    src = "MOM" if is_mom else "main"
                    ok, msg = ps.add_trade(sig_copy, capital, fee_pct, override_used=(not btc_safe), source=src)
                    (st.success if ok else st.warning)(msg)

                with b3.expander("📋 OCO آرڈر قیمتیں کاپی کریں"):
                    st.code(
                        f"Pair: {sym}/USDT ({exchange_name})\n"
                        f"Buy: {fmt_price(s['entry'])}\n"
                        f"Take Profit (Limit): {fmt_price(t1_price)}\n"
                        f"Stop-Loss (Trigger/Limit): {fmt_price(s['sl'])}",
                        language="text"
                    )
