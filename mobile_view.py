import streamlit as st
from helpers import fmt_price
import paper_store as ps
from top_movers import fetch_24h_tickers, fetch_1h_health_and_rsi, _build_top_trade_sig
import movers_enrich

DISCLAIMER_TEXT = "سیکھنے اور پریکٹس کے لیے سادہ اسکرین۔ یہ سرمایہ کاری کا مشورہ نہیں اور کسی منافع کی ضمانت نہیں۔"

def _exch_url(symbol, exchange_name):
    s = symbol.strip().upper()
    if exchange_name == "KuCoin":
        return "https://www." + "kucoin" + f".com/trade/{s}-USDT"
    elif exchange_name == "MEXC":
        return "https://www." + "mexc" + f".com/exchange/{s}_USDT"
    return "https://www." + "binance" + f".com/en/trade/{s}_USDT?type=spot"

def _compact_row(key_id, badge_plain, title_md, buy_p, sl_p, t1_p, t2_p, sig_obj, source, capital, fee_pct, override_used, exch_name, locked=False):
    with st.container(border=True):
        c1, c2 = st.columns([3.2, 1.3])
        if locked:
            c1.markdown(f"{title_md}  \n🔒 *BTC Bearish — انٹری لاک*")
        else:
            t2_txt = f" | T2 `{fmt_price(t2_p)}`" if (t2_p and t2_p != t1_p) else ""
            c1.markdown(
                f"{title_md}  \n"
                f"Buy `{fmt_price(buy_p)}` | SL `{fmt_price(sl_p)}` | T1 `{fmt_price(t1_p)}`{t2_txt}"
            )
            with c2:
                b1, b2 = st.columns(2)
                b1.link_button("🌐", _exch_url(sig_obj["symbol"], exch_name), help=f"{exch_name} پر کھولیں", use_container_width=True)
                if b2.button("🧪", key=f"mob_pt_{key_id}", help="پریکٹس ٹریڈ لگائیں", use_container_width=True):
                    s_copy = dict(sig_obj)
                    s_copy["sl"] = sl_p
                    s_copy["t1"] = t1_p
                    s_copy["t2"] = t2_p if t2_p else t1_p
                    ok, msg = ps.add_trade(s_copy, capital, fee_pct, override_used=override_used, source=source)
                    st.toast(msg, icon="✅" if ok else "⚠️")

            with st.expander("📋 Copy Signal"):
                sym = sig_obj["symbol"]
                copy_lines = [
                    f"{badge_plain} — {sym}/USDT ({exch_name} - {source})",
                    f"Buy: {fmt_price(buy_p)}",
                    f"SL: {fmt_price(sl_p)}",
                    f"T1: {fmt_price(t1_p)}"
                ]
                if t2_p and t2_p != t1_p:
                    copy_lines.append(f"T2: {fmt_price(t2_p)}")
                st.code("\n".join(copy_lines), language="text")

def render_mobile_mode(signals, rs_results, halal_coins, exchange_name, btc_bullish, btc_status, capital, fee_pct, t1_net, t2_net, override_btc=False):
    st.caption(DISCLAIMER_TEXT)
    st.caption(f"📱 **Mobile Compact** | {btc_status} | کیپیٹل: `${capital:.0f}`")

    if not signals:
        st.info("اوپر **🔍 Scan** بٹن دبائیں۔")
        st.caption(DISCLAIMER_TEXT)
        return

    allow_entry = btc_bullish or override_btc

    main_picks = [
        s for s in signals
        if int(s.get("score", 0)) >= 3
        and not s.get("is_momentum")
        and float(s.get("vol_ratio", 0) or 0) >= 1.0
        and bool(s.get("good_rr"))
    ][:10]
    if main_picks:
        st.markdown(f"**🎯 Scanner Signals ({len(main_picks)})**")
        for s in main_picks:
            sc = int(s.get("score", 0))
            if sc >= 5:
                disc = "🟢 Optimal"
            elif sc == 4:
                disc = "🔵 Strong"
            else:
                disc = "🟡 Watch"
            _compact_row(
                f"main_{s['symbol']}",
                f"{disc} ({sc}/5)",
                f"{disc} **{s['symbol']}** `{sc}/5` (Vol {s['vol_ratio']}x)",
                s["entry"], s["sl"], s["tp1"], s["tp2"],
                s, "main", capital, fee_pct, (not btc_bullish), exchange_name,
                locked=(not allow_entry)
            )
    mom_conf = [s for s in signals if s.get("is_momentum")]
    if mom_conf:
        mom_conf.sort(key=lambda x: (
            float(x.get("rsi_15m", 99) or 99) > 70.0,
            abs(float(x.get("rsi_15m", 99) or 99) - 65.0),
            -float(x.get("vol_ratio", 0) or 0)
        ))
        st.markdown(f"**⚡ Momentum Scalp ({len(mom_conf[:8])})**")
        for s in mom_conf[:8]:
            _compact_row(
                f"mom_{s['symbol']}",
                f"🟠 ⚡ Momentum (RSI {s.get('rsi_15m', '—')})",
                f"🟠 ⚡ **{s['symbol']}** `RSI {s.get('rsi_15m', '—')}` · Vol `{s['vol_ratio']}x`",
                s["entry"], s.get("mom2_sl", s["sl"]), s["mom_t1"], s.get("mom2_t1", s["mom_t1"]),
                s, "MOM", capital, fee_pct, (not btc_bullish), exchange_name,
                locked=(not allow_entry)
            )

    mom_build = [
        s for s in signals
        if not s.get("is_momentum")
        and float(s.get("rsi_15m", 0) or 0) >= 58.0
        and float(s.get("vol_ratio", 0) or 0) >= 1.1
    ]
    mom_build.sort(key=lambda x: (-float(x.get("rsi_15m", 0) or 0), -float(x.get("vol_ratio", 0) or 0)))
    if mom_build:
        st.markdown(f"**⚡ Building Momentum (RSI ≥ 58) ({len(mom_build[:8])})** — *not a confirmed signal*")
        for s in mom_build[:8]:
            _compact_row(
                f"momf_{s['symbol']}",
                f"🟡 ⚡ Building Momentum (RSI {s.get('rsi_15m', '—')} - Unconfirmed)",
                f"🟡 ⚡ **{s['symbol']}** `RSI {s.get('rsi_15m', '—')}` · Vol `{s['vol_ratio']}x`",
                s["entry"], s["sl"], s["mom_t1"], s["mom_t1"],
                s, "MOM-F", capital, fee_pct, (not btc_bullish), exchange_name,
                locked=(not allow_entry)
            )

    sig_map = {s["symbol"]: s for s in signals}
    rs_picks = [r for r in (rs_results or []) if int(r.get("score", 0)) >= 3][:8]
    if rs_picks:
        st.markdown(f"**🧭 BTC-Independent Strength ({len(rs_picks)})**")
        for r in rs_picks:
            sym = r["symbol"]
            ms = sig_map.get(sym)
            if ms:
                _compact_row(
                    f"rs_{sym}",
                    f"🟣 🧭 RS Strength ({r['score']}/5)",
                    f"🟣 🧭 **{sym}** `RS {r['score']}/5` · 24h `{r['ret24']:+.1f}%`",
                    ms["entry"], ms["sl"], ms["tp1"], ms["tp2"],
                    ms, "RS", capital, fee_pct, (not btc_bullish), exchange_name,
                    locked=(not allow_entry)
                )

    all_tickers, _, _ = fetch_24h_tickers(exchange_name)
    if all_tickers:
        btc_chg = float(all_tickers.get("BTC", {}).get("chg24", 0.0))
        wl = set(c.strip().upper().replace("USDT", "") for c in halal_coins if c.strip())
        my_raw = [
            {"symbol": sym, "price": d["price"], "chg24": d["chg24"], "vol_usdt": d["vol_usdt"], "high24": d["high24"], "low24": d["low24"]}
            for sym, d in all_tickers.items()
            if sym in wl and d["price"] > 0 and d["vol_usdt"] >= 500_000 and d["chg24"] > 1.0
        ]
        if my_raw:
            enriched = movers_enrich.enrich(my_raw, btc_chg, min_vol=500_000)
            enriched.sort(key=lambda x: x["chg24"], reverse=True)
            clean_movers = []
            for item in enriched[:14]:
                flags_str = str(item.get("flags", ""))
                if any(f in flags_str for f in ("thin", "spike-fade", "extended")):
                    continue
                d_res, rsi1h, atr1h, adx1h = fetch_1h_health_and_rsi(item["symbol"], exchange_name)
                if d_res or (rsi1h is not None and rsi1h > 75):
                    continue
                item["rsi_1h"], item["atr1h"], item["adx_1h"] = rsi1h, atr1h, adx1h
                clean_movers.append(item)
                if len(clean_movers) >= 8:
                    break

            if clean_movers:
                st.markdown(f"**🚀 Top Movers ({len(clean_movers)})**")
                for item in clean_movers:
                    tsig = _build_top_trade_sig(item, exchange_name, fee_pct, t1_net, t2_net, (not btc_bullish))
                    _compact_row(
                        f"top_{item['symbol']}",
                        f"🔴 🚀 Top Mover ({item['chg24']:+.1f}%)",
                        f"🔴 🚀 **{item['symbol']}** `{item['chg24']:+.1f}%` · RSI(1h) `{item.get('rsi_1h', '—')}`",
                        tsig["entry"], tsig["sl"], tsig["t1"], tsig["t2"],
                        tsig, "TOP", capital, fee_pct, (not btc_bullish), exchange_name,
                        locked=False
                    )

    st.caption(DISCLAIMER_TEXT)
