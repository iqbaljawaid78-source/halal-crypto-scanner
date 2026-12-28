import pandas as pd
import streamlit as st
from datetime import datetime, timezone, timedelta
from helpers import fmt_price
from paper_engine import _kline_req
import paper_store as ps

def _is_liquid_3h(symbol, exchange, h1_df=None):
    now = datetime.now(timezone.utc)
    if h1_df is not None and len(h1_df) >= 3:
        try:
            last_idx = h1_df.index[-1]
            if isinstance(last_idx, pd.Timestamp):
                last_dt = last_idx.tz_localize(timezone.utc) if last_idx.tzinfo is None else last_idx.tz_convert(timezone.utc)
                if (now - last_dt) > timedelta(hours=3):
                    return False
            elif "open_time" in h1_df.columns:
                raw_ts = float(h1_df["open_time"].iloc[-1])
                sec_ts = raw_ts / 1000.0 if raw_ts > 1e11 else raw_ts
                last_dt = datetime.fromtimestamp(sec_ts, tz=timezone.utc)
                if (now - last_dt) > timedelta(hours=3):
                    return False
        except Exception:
            pass
    try:
        _, code, c5 = _kline_req(symbol, exchange, "5m", None, 40)
        if code != 200 or len(c5) < 30:
            return False
        recent_5m = [c for c in c5 if (now - c["t"]) <= timedelta(hours=3)]
        if len(recent_5m) < 30:
            return False
        return True
    except Exception:
        return False

def render_rs_tab(results, main_signals=None, capital=100.0, fee_pct=0.20, override_used=False):
    st.subheader("🧭 BTC-Independent Strength")
    st.caption("وہ کوائن جو بٹ کوائن کے کمزور ہونے پر بھی مضبوط ہیں۔ یہ خریداری کا سگنل نہیں، صرف امیدواروں کی فہرست ہے۔")
    if not results:
        st.info("پہلے لائیو اسکینر والے ٹیب میں اسکین چلائیں۔")
        return

    sig_map = {s["symbol"]: s for s in (main_signals or [])}
    main_scores = {s["symbol"]: (s["score_n"], s["score_pts"]) for s in (main_signals or [])}

    c1, c2 = st.columns([3, 2])
    min_s = c1.slider("Min strength (x/5)", 0, 5, 4, key="rs_min")
    hide = c2.checkbox("Hide overheated / low-volume", value=True, key="rs_hide")

    rows = []
    filtered = []
    illiquid_coins = []

    for r in results:
        if r["score"] < min_s or (hide and r["flags"]):
            continue
        sig = sig_map.get(r["symbol"])
        exch = sig["exchange"] if sig else "Binance"
        h1_df = sig.get("h1_closed") if sig else None

        if not _is_liquid_3h(r["symbol"], exch, h1_df):
            illiquid_coins.append(r["symbol"])
            continue

        filtered.append(r)
        ms = main_scores.get(r["symbol"])
        flags_list = list(r["flags"])
        if sig and not sig.get("good_rr", True):
            flags_list.append("weak R/R")

        rows.append({
            "Coin": r["symbol"],
            "Strength": f"{r['score']}/5",
            "Confluence": f"{ms[0]}/5" if ms else "n/a",
            "Price": fmt_price(r["price"]),
            "24h": f"{r['ret24']:+.1f}%",
            "BTC 24h": f"{r['btc24']:+.1f}%",
            "RS 24h": f"{r['rs24']:+.1f}%",
            "RS 6h": f"{r['rs6']:+.1f}%",
            "Vol": f"{r['vol_ratio']:.1f}x",
            "RSI": f"{r['rsi']:.0f}",
            "Flags": " | ".join(flags_list),
        })

    if not rows:
        st.warning("اس شرط پر کوئی کوائن موجود نہیں۔")
    else:
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        rs_tradeable = [r["symbol"] for r in filtered if r["symbol"] in sig_map]
        if rs_tradeable:
            st.markdown("#### 🧪 Test RS Candidate in Practice Trading")
            st.info("نوٹ: ایک ہی وقت میں کھولے گئے متعدد ٹریڈز آپس میں جڑے ہوتے ہیں اور ایک کے گرنے سے باقی بھی گر سکتے ہیں۔ اس لیے ایک وقت میں زیادہ سے زیادہ دو کھلے ٹریڈز کی اجازت ہے۔")

            rc1, rc2 = st.columns([3, 1.5])
            pick_rs = rc1.selectbox("Select RS Candidate", rs_tradeable, key="rs_trade_pick")
            chosen_sig = sig_map[pick_rs]

            is_weak_rr = not chosen_sig.get("good_rr", True)
            is_low_vol = chosen_sig.get("vol_ratio", 1.0) < 1.0

            allow_risky = True
            if is_weak_rr or is_low_vol:
                st.markdown(f"**{pick_rs}**")
                st.warning("اس کوائن کے منافع کا تناسب کمزور یا والیم کم ہے۔")
                allow_risky = st.checkbox("میں خطرہ سمجھتا ہوں، پھر بھی ٹریڈ کھولیں", key="rs_confirm_weak")

            if rc2.button("▶ Start RS Practice Trade", key="rs_trade_btn", use_container_width=True, disabled=not allow_risky):
                df_trades = ps.load()
                open_rs_count = len(df_trades[(df_trades["source"] == "RS") & (df_trades["status"] == "OPEN")])
                if open_rs_count >= 2:
                    st.error("پہلے سے دو پریکٹس ٹریڈ کھلے ہیں۔ نیا کھولنے سے پہلے ان کے مکمل ہونے کا انتظار کریں۔")
                else:
                    btc_is_bearish = str(chosen_sig.get("btc_state", "")).upper() == "BEARISH"
                    ov_tag = "RS-mode" if btc_is_bearish else ("ON" if override_used else "OFF")

                    sig_copy = dict(chosen_sig)
                    sig_copy["override_tag"] = ov_tag

                    ok, msg = ps.add_trade(sig_copy, capital, fee_pct, override_used, source="RS")
                    (st.success if ok else st.warning)(msg)

    if illiquid_coins:
        st.caption("illiquid (پچھلے تین گھنٹوں میں نامکمل کینڈلز کی وجہ سے نکالے گئے کوائن):")
        st.write(", ".join(illiquid_coins))

    with st.expander("یہ سکور کیوں آیا ہے؟"):
        pick = st.selectbox("Coin", [r["symbol"] for r in results], key="rs_pick")
        r = next(x for x in results if x["symbol"] == pick)
        for name, ok in r["checks"].items():
            st.write(("✅ " if ok else "❌ ") + name)
